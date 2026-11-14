'''
    How each client codes its locations (Rafael, 14-nov-2026).

    What they protect: the warehouse code the client writes, its prefixes,
    its letters and its separator make every code, with sequential numbers;
    once one of its warehouses is in use its labels are printed, so neither
    the coding nor a letter changes.
'''
import pytest

from core.exceptions import InvalidInputError, RegisterAlreadyExistsError
from schemas.wms import WmsError
from schemas.wms_layout import CodingIn, ElementTypeChangeIn, LayoutError
from services import wms, wms_coding, wms_layout, wms_layout_records, wms_warehouses
from tests.layout_fixtures import (  # pylint: disable=unused-import
    A1,
    CLIENT,
    MANAGER,
    _database,
    facility_in,
    warehouse_in
)
from tests.test_wms_layout import _in_use, _layout, _rack, _types

CODING = CodingIn(aisle_prefix = 'C', level_prefix = 'NV', separator = '-')


def _galletas(db) -> int:
    facility_id = wms.create_facility(db, CLIENT, facility_in(), MANAGER).facility_id
    return wms_warehouses.create_warehouse(db, CLIENT, facility_id,
                                           warehouse_in(A1, code = 'GAL'), MANAGER).warehouse_id


def test_the_clients_coding_makes_every_code(db):
    '''GAL, aisles C, racks RK, levels NV and a dash: GAL-C1-RK2-NV3.'''
    warehouse_id = _galletas(db)
    types = _types(db)
    wms_coding.set_coding(db, CLIENT, CODING, MANAGER)
    wms_layout_records.change_element_type(db, CLIENT, types['RACK'], ElementTypeChangeIn(
        name = 'Rack selectivo', code_letter = 'RK', color = '#2f6fb5'))
    saved = wms_layout.save_layout(db, CLIENT, warehouse_id, _layout(
        _rack(types, 1, (2, 8.8)), _rack(types, 2, (8, 8.8))), MANAGER)
    assert [one.code for one in saved.elements] == ['GAL-C1-RK1', 'GAL-C1-RK2']
    assert [one.code for one in saved.elements[1].locations] == \
        ['GAL-C1-RK2-NV1', 'GAL-C1-RK2-NV2', 'GAL-C1-RK2-NV3']


def test_the_coding_is_locked_once_a_warehouse_is_in_use(db):
    '''In use: no new coding, no new letter; a name still changes; a taken letter never.'''
    warehouse_id = _galletas(db)
    types = _types(db)
    with pytest.raises(RegisterAlreadyExistsError) as taken:
        wms_layout_records.change_element_type(db, CLIENT, types['RACK'], ElementTypeChangeIn(
            name = 'Rack', code_letter = 'E', color = '#2f6fb5'))
    assert taken.value.detail == LayoutError.ELEMENT_TYPE_EXISTS.value
    _in_use(db, warehouse_id)
    assert wms_coding.get_coding(db, CLIENT).locked
    for action in (
            lambda: wms_coding.set_coding(db, CLIENT, CODING, MANAGER),
            lambda: wms_layout_records.change_element_type(
                db, CLIENT, types['RACK'], ElementTypeChangeIn(
                    name = 'Rack', code_letter = 'RK', color = '#2f6fb5'))):
        with pytest.raises(InvalidInputError) as locked:
            action()
        assert locked.value.detail == WmsError.CODE_LOCKED.value
    renamed = wms_layout_records.change_element_type(db, CLIENT, types['RACK'], ElementTypeChangeIn(
        name = 'Rack selectivo', code_letter = 'R', color = '#123456'))
    assert (renamed.name, renamed.code_letter) == ('Rack selectivo', 'R')
