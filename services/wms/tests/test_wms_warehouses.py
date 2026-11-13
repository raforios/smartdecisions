'''
    The warehouses of a facility and the history of its plan.

    What they protect: warehouses are numbered and fit the ground without
    sharing floor; a removed one keeps its number; every change is a version
    with what it did and the warehouses as they were.
'''
import pytest

from core.exceptions import InvalidInputError, RegisterNotFoundError
from schemas.wms import LayoutAction, WmsError
from services import wms, wms_history, wms_warehouses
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


def test_warehouses_are_numbered_and_never_share_floor(db):
    '''A1, A2, A3 fit; one over A1 is refused; another client sees none.'''
    facility_id = _facility(db)
    for walls, name in ((A1, 'Producto terminado'), (A2, 'Materia prima'), (A3, 'Despacho')):
        wms_warehouses.create_warehouse(db, CLIENT, facility_id, warehouse_in(walls, name), MANAGER)
    listed = wms_warehouses.list_warehouses(db, CLIENT, facility_id).items
    # Seven decimals of a degree are about a centimetre: the surfaces come back to the square metre.
    assert [one.code for one in listed] == ['A1', 'A2', 'A3']
    assert [one.measures.area_m2 for one in listed] == pytest.approx([2352, 1080, 500], abs = 1)
    with pytest.raises(InvalidInputError) as over:
        wms_warehouses.create_warehouse(db, CLIENT, facility_id, warehouse_in(
            [(-10, -30), (-5, -30), (-5, -20), (-10, -20)]), MANAGER)
    assert over.value.detail == WmsError.WAREHOUSES_OVERLAP.value
    with pytest.raises(RegisterNotFoundError):
        wms_warehouses.list_warehouses(db, OTHER_CLIENT, facility_id)


def test_a_removed_warehouse_keeps_its_number(db):
    '''A2 removed: the next one is A3, and A2 is gone for its client and any other.'''
    facility_id = _facility(db)
    wms_warehouses.create_warehouse(db, CLIENT, facility_id, warehouse_in(A1), MANAGER)
    second = wms_warehouses.create_warehouse(db, CLIENT, facility_id, warehouse_in(A2), MANAGER)
    wms_warehouses.remove_warehouse(db, CLIENT, second.warehouse_id, MANAGER)
    third = wms_warehouses.create_warehouse(db, CLIENT, facility_id, warehouse_in(A2), MANAGER)
    assert third.code == 'A3'
    with pytest.raises(RegisterNotFoundError) as gone:
        wms_warehouses.update_warehouse(db, CLIENT, second.warehouse_id, warehouse_in(A2), MANAGER)
    assert gone.value.detail == WmsError.WAREHOUSE_NOT_FOUND.value


def test_every_change_is_a_version_of_the_plan(db):
    '''Created, renamed, reshaped, removed: four versions, the plan as it was in each.'''
    facility_id = _facility(db)
    first = wms_warehouses.create_warehouse(db, CLIENT, facility_id, warehouse_in(A1), MANAGER)
    renamed = warehouse_in(A1, 'Saldos')
    renamed.note = 'Cambio de uso'
    wms_warehouses.update_warehouse(db, CLIENT, first.warehouse_id, renamed, MANAGER)
    wms_warehouses.update_warehouse(db, CLIENT, first.warehouse_id, warehouse_in(
        [(-57, -37), (-11, -37), (-11, 5), (-57, 5)], 'Saldos'), MANAGER)
    wms_warehouses.remove_warehouse(db, CLIENT, first.warehouse_id, MANAGER)

    versions = wms_history.list_versions(db, CLIENT, facility_id).items
    assert [(one.number, one.changes[0].action) for one in versions] == [
        (4, LayoutAction.DELETE), (3, LayoutAction.RESHAPE), (2, LayoutAction.UPDATE),
        (1, LayoutAction.CREATE)]
    assert versions[2].note == 'Cambio de uso' and versions[2].created_by == MANAGER
    reshaped = [one.measures.area_m2 for one in versions[1].warehouses]
    assert reshaped == pytest.approx([46 * 42], abs = 1)
    assert [one.name for one in versions[3].warehouses] == ['Producto terminado']
    assert not versions[0].warehouses
