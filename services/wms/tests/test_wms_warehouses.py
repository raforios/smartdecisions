'''
    The warehouses of a facility and the history of its plan.

    What they protect: warehouses are numbered and fit the ground without
    sharing floor; each carries the client's code, unique in the facility and
    freed when it is removed (Rafael, 14-nov-2026); the plan has history only
    in use, each version with what it did and the warehouses as they were.
'''
import pytest

from core.exceptions import InvalidInputError, RegisterAlreadyExistsError, RegisterNotFoundError
from schemas.wms import LayoutAction, WarehouseStatus, WarehouseStatusIn, WmsError
from services import wms, wms_history, wms_status, wms_warehouses
from tests.layout_fixtures import (  # pylint: disable=unused-import
    A1,
    A2,
    A3,
    CLIENT,
    MANAGER,
    OTHER_CLIENT,
    _database,
    facility_in,
    warehouse_in
)


def _facility(db) -> int:
    return wms.create_facility(db, CLIENT, facility_in(), MANAGER).facility_id


def test_warehouses_carry_their_code_and_never_share_floor(db):
    '''The client's codes in capitals; a code taken or one over A1 refused; others see none.'''
    facility_id = _facility(db)
    for walls, name, code in ((A1, 'Producto terminado', 'X1'), (A2, 'Materia prima', ' gal '),
                              (A3, 'Despacho', 'Z')):
        wms_warehouses.create_warehouse(db, CLIENT, facility_id, warehouse_in(walls, name, code),
                                        MANAGER)
    listed = wms_warehouses.list_warehouses(db, CLIENT, facility_id).items
    # Seven decimals of a degree are about a centimetre: the surfaces come back to the square metre.
    assert [one.code for one in listed] == ['GAL', 'X1', 'Z']
    assert [one.measures.area_m2 for one in listed] == pytest.approx([1080, 2352, 500], abs = 1)
    with pytest.raises(RegisterAlreadyExistsError) as taken:
        wms_warehouses.create_warehouse(db, CLIENT, facility_id, warehouse_in(
            [(50, -40), (55, -40), (55, -35), (50, -35)], code = 'Z'), MANAGER)
    assert taken.value.detail == WmsError.WAREHOUSE_CODE_EXISTS.value
    with pytest.raises(InvalidInputError) as over:
        wms_warehouses.create_warehouse(db, CLIENT, facility_id, warehouse_in(
            [(-10, -30), (-5, -30), (-5, -20), (-10, -20)], code = 'Y'), MANAGER)
    assert over.value.detail == WmsError.WAREHOUSES_OVERLAP.value
    with pytest.raises(RegisterNotFoundError):
        wms_warehouses.list_warehouses(db, OTHER_CLIENT, facility_id)


def test_a_removed_warehouse_frees_its_code(db):
    '''A2 removed: a new one takes A2 again, and the removed one is gone for good.'''
    facility_id = _facility(db)
    wms_warehouses.create_warehouse(db, CLIENT, facility_id, warehouse_in(A1), MANAGER)
    second = wms_warehouses.create_warehouse(db, CLIENT, facility_id,
                                             warehouse_in(A2, code = 'A2'), MANAGER)
    wms_warehouses.remove_warehouse(db, CLIENT, second.warehouse_id, MANAGER)
    third = wms_warehouses.create_warehouse(db, CLIENT, facility_id,
                                            warehouse_in(A2, code = 'A2'), MANAGER)
    assert third.code == 'A2'
    with pytest.raises(RegisterNotFoundError) as gone:
        wms_warehouses.update_warehouse(db, CLIENT, second.warehouse_id,
                                        warehouse_in(A2, code = 'A2'), MANAGER)
    assert gone.value.detail == WmsError.WAREHOUSE_NOT_FOUND.value


def test_the_plan_has_history_only_in_use(db):
    '''Drawn while being built: no history. In use: its start and every change; its code stays.'''
    facility_id = _facility(db)
    first = wms_warehouses.create_warehouse(db, CLIENT, facility_id, warehouse_in(A1), MANAGER)
    second = wms_warehouses.create_warehouse(db, CLIENT, facility_id,
                                             warehouse_in(A2, 'Materia prima', 'A2'), MANAGER)
    wms_warehouses.update_warehouse(db, CLIENT, first.warehouse_id,
                                    warehouse_in(A1, code = 'B1'), MANAGER)
    assert not wms_history.list_versions(db, CLIENT, facility_id).items
    wms_status.set_status(db, CLIENT, second.warehouse_id,
                          WarehouseStatusIn(status = WarehouseStatus.IN_USE), MANAGER)
    renamed = warehouse_in(A1, 'Saldos', 'B1')
    renamed.note = 'Cambio de uso'
    wms_warehouses.update_warehouse(db, CLIENT, first.warehouse_id, renamed, MANAGER)
    wms_warehouses.update_warehouse(db, CLIENT, first.warehouse_id, warehouse_in(
        [(-57, -37), (-11, -37), (-11, 5), (-57, 5)], 'Saldos', 'B1'), MANAGER)
    wms_warehouses.remove_warehouse(db, CLIENT, first.warehouse_id, MANAGER)
    with pytest.raises(InvalidInputError) as locked:
        wms_warehouses.update_warehouse(db, CLIENT, second.warehouse_id,
                                        warehouse_in(A2, 'Materia prima', 'A9'), MANAGER)
    assert locked.value.detail == WmsError.CODE_LOCKED.value

    versions = wms_history.list_versions(db, CLIENT, facility_id).items
    assert [(one.number, [change.action for change in one.changes]) for one in versions] == [
        (4, [LayoutAction.DELETE]), (3, [LayoutAction.RESHAPE]), (2, [LayoutAction.UPDATE]),
        (1, [])]
    assert versions[2].note == 'Cambio de uso' and versions[2].created_by == MANAGER
    assert [one.code for one in versions[3].warehouses] == ['A2', 'B1']
    assert [one.measures.area_m2 for one in versions[1].warehouses] == pytest.approx(
        [1080, 46 * 42], abs = 1)
    assert [one.code for one in versions[0].warehouses] == ['A2']
