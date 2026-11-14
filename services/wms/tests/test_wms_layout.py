'''
    The inside of a warehouse.

    What they protect: the client starts with the common kinds of element
    and adds its own; a layout fits the walls without elements sharing floor
    and without repeated codes; each level is a location with its code and a
    label that survives a move; every save that changes something is a
    version; the warehouse cannot lose its layout by reshaping or removal.
'''
import pytest

from core.exceptions import InvalidInputError, RegisterAlreadyExistsError
from schemas.wms_layout import AisleIn, ElementIn, ElementTypeIn, ItemAction, LayoutError
from schemas.wms import WarehouseStatus, WarehouseStatusIn
from schemas.wms_layout import LayoutIn, LevelIn
from services import wms, wms_layout, wms_layout_history, wms_layout_records, wms_status
from services import wms_warehouses
from tests.layout_fixtures import (  # pylint: disable=unused-import
    A1,
    CLIENT,
    MANAGER,
    _database,
    facility_in,
    warehouse_in
)

# A1 is 56 × 42 m: an aisle across it and racks on both sides.
AISLE = AisleIn(key = 'new-1', number = 1, name = 'Galletas', pos_x_m = 2, pos_y_m = 10,
                width_m = 48, length_m = 3.5, bay_m = 6)


def _warehouse(db) -> int:
    facility_id = wms.create_facility(db, CLIENT, facility_in(), MANAGER).facility_id
    return wms_warehouses.create_warehouse(db, CLIENT, facility_id, warehouse_in(A1),
                                           MANAGER).warehouse_id


def _in_use(
    db,
    warehouse_id: int
) -> None:
    '''Puts the warehouse in use: from then on its layout has history.'''
    wms_status.set_status(db, CLIENT, warehouse_id,
                          WarehouseStatusIn(status = WarehouseStatus.IN_USE), MANAGER)


def _types(db) -> dict[str, int]:
    return {one.code: one.element_type_id
            for one in wms_layout_records.list_element_types(db, CLIENT).items}


def _rack(
    types: dict[str, int],
    number: int,
    corner: tuple[float, float],
    element_id: int | None = None
) -> ElementIn:
    '''A rack of 6 × 1.2 m with three levels, beside the aisle.'''
    return ElementIn(element_id = element_id, element_type_id = types['RACK'], aisle_key = 'new-1',
                     number = number, pos_x_m = corner[0], pos_y_m = corner[1], width_m = 6,
                     length_m = 1.2, levels = [LevelIn(height_m = 1.8, capacity_pallets = 2),
                                               LevelIn(height_m = 1.6), LevelIn(height_m = 1.5)])


def _layout(*elements: ElementIn) -> LayoutIn:
    return LayoutIn(aisles = [AISLE], elements = list(elements))


def test_a_client_starts_with_the_common_kinds_and_adds_its_own(db):
    '''Rack, shelf, pallet, floor and the pivot area; a repeated letter is refused.'''
    assert set(_types(db)) == {'RACK', 'SHELF', 'PALLET', 'FLOOR', 'PIVOT'}
    added = wms_layout_records.create_element_type(db, CLIENT, ElementTypeIn(
        code = 'CANTILEVER', name = 'Cantilever', code_letter = 'C', has_levels = True,
        color = '#336699'))
    assert added.code_letter == 'C'
    with pytest.raises(RegisterAlreadyExistsError) as taken:
        wms_layout_records.create_element_type(db, CLIENT, ElementTypeIn(
            code = 'OTHER', name = 'Otro', code_letter = 'R', has_levels = False,
            color = '#336699'))
    assert taken.value.detail == LayoutError.ELEMENT_TYPE_EXISTS.value


def test_each_level_is_a_location_with_its_code(db):
    '''Two racks and the pivot area: codes, levels, heights and labels.'''
    warehouse_id = _warehouse(db)
    types = _types(db)
    pivot = ElementIn(element_type_id = types['PIVOT'], number = 1, pos_x_m = 40, pos_y_m = 30,
                      width_m = 8, length_m = 6, levels = [LevelIn(height_m = 3)])
    saved = wms_layout.save_layout(db, CLIENT, warehouse_id, _layout(
        _rack(types, 1, (2, 8.8)), _rack(types, 2, (2, 13.5)), pivot), MANAGER)

    assert (saved.plan.width_m, saved.plan.length_m) == pytest.approx((56, 42), abs = 0.05)
    assert [one.code for one in saved.elements] == ['A1P1R1', 'A1P1R2', 'A1X1']
    rack = saved.elements[0]
    assert [one.code for one in rack.locations] == ['A1P1R1N1', 'A1P1R1N2', 'A1P1R1N3']
    assert rack.height_m == pytest.approx(4.9)
    assert len({one.label_id for one in rack.locations}) == 3
    assert [one.code for one in saved.elements[2].locations] == ['A1X1']


def test_a_layout_that_does_not_fit_is_refused(db):
    '''Out of the walls, two racks on one spot, a repeated code, levels on the floor.'''
    warehouse_id = _warehouse(db)
    types = _types(db)
    cases = [
        (_layout(_rack(types, 1, (52, 8.8))), LayoutError.LAYOUT_OUTSIDE_WAREHOUSE),
        (_layout(_rack(types, 1, (2, 8.8)), _rack(types, 3, (5, 8.8))),
         LayoutError.ELEMENTS_OVERLAP),
        (_layout(_rack(types, 1, (2, 11))), LayoutError.ELEMENTS_OVERLAP),
        (_layout(_rack(types, 1, (2, 8.8)), _rack(types, 1, (20, 8.8))),
         LayoutError.LOCATION_CODE_REPEATED),
        (_layout(ElementIn(element_type_id = types['FLOOR'], number = 1, pos_x_m = 2,
                                  pos_y_m = 30, width_m = 6, length_m = 4,
                                  levels = [LevelIn(height_m = 1), LevelIn(height_m = 1)])),
         LayoutError.LEVELS_WITHOUT_TYPE_LEVELS),
        (LayoutIn(aisles = [AISLE, AISLE.model_copy(update = {'key': 'new-2'})]),
         LayoutError.AISLE_NUMBER_REPEATED),
    ]
    for layout, error in cases:
        with pytest.raises(InvalidInputError) as refused:
            wms_layout.save_layout(db, CLIENT, warehouse_id, layout, MANAGER)
        assert refused.value.detail == error.value


def test_a_moved_rack_keeps_its_labels_and_every_save_is_a_version(db):
    '''Built without history; in use, its start; R1 to bay 5 keeps its labels; R2 removed.'''
    warehouse_id = _warehouse(db)
    types = _types(db)
    first = wms_layout.save_layout(db, CLIENT, warehouse_id, _layout(
        _rack(types, 1, (2, 8.8)), _rack(types, 2, (2, 13.5))), MANAGER)
    assert not wms_layout_history.list_layout_versions(db, CLIENT, warehouse_id).items
    _in_use(db, warehouse_id)
    rack = first.elements[0]
    aisle_key = str(first.aisles[0].aisle_id)
    moved = _rack(types, 5, (14, 8.8), rack.element_id)
    moved.aisle_key = aisle_key
    second = wms_layout.save_layout(db, CLIENT, warehouse_id, LayoutIn(
        aisles = [AISLE.model_copy(update = {'key': aisle_key})], elements = [moved],
        note = 'Reordenamiento'), MANAGER)
    wms_layout.save_layout(db, CLIENT, warehouse_id, LayoutIn(
        aisles = [AISLE.model_copy(update = {'key': aisle_key})], elements = [moved]), MANAGER)

    assert [one.code for one in second.elements] == ['A1P1R5']
    assert [one.label_id for one in second.elements[0].locations] == \
        [one.label_id for one in rack.locations]
    versions = wms_layout_history.list_layout_versions(db, CLIENT, warehouse_id).items
    assert [one.number for one in versions] == [2, 1]
    assert versions[0].note == 'Reordenamiento'
    assert {(one.action, one.old_code, one.new_code) for one in versions[0].changes} == {
        (ItemAction.RECODE, 'A1P1R1', 'A1P1R5'), (ItemAction.DELETE, 'A1P1R2', None)}
    assert [one.code for one in versions[1].elements] == ['A1P1R1', 'A1P1R2']


def test_the_walls_keep_the_layout_inside(db):
    '''Walls shrunk over a rack: refused.'''
    warehouse_id = _warehouse(db)
    types = _types(db)
    wms_layout.save_layout(db, CLIENT, warehouse_id, _layout(_rack(types, 1, (2, 8.8))),
                           MANAGER)
    with pytest.raises(InvalidInputError) as left_out:
        wms_warehouses.update_warehouse(db, CLIENT, warehouse_id, warehouse_in(
            [(-50, -37), (-1, -37), (-1, 5), (-50, 5)]), MANAGER)
    assert left_out.value.detail == LayoutError.LAYOUT_OUTSIDE_WAREHOUSE.value


def test_elements_turn_to_any_angle_within_the_walls(db):
    '''A turned rack fits in the middle, leaves the walls at the edge, and two in an X overlap.'''
    warehouse_id = _warehouse(db)
    types = _types(db)

    def turned(
        number: int,
        corner: tuple[float, float],
        angle: float
    ) -> ElementIn:
        return ElementIn(element_type_id = types['PALLET'], number = number, pos_x_m = corner[0],
                         pos_y_m = corner[1], width_m = 6, length_m = 1.2, rotation_deg = angle,
                         levels = [LevelIn(height_m = 1.5)])

    saved = wms_layout.save_layout(db, CLIENT, warehouse_id, LayoutIn(
        elements = [turned(1, (20, 30), 33.5)]), MANAGER)
    assert saved.elements[0].rotation_deg == pytest.approx(33.5)
    for layout, error in [
            (LayoutIn(elements = [turned(1, (0.5, 0.2), 45)]),
             LayoutError.LAYOUT_OUTSIDE_WAREHOUSE),
            (LayoutIn(elements = [turned(1, (20, 30), 45), turned(2, (20, 30), -45)]),
             LayoutError.ELEMENTS_OVERLAP)]:
        with pytest.raises(InvalidInputError) as refused:
            wms_layout.save_layout(db, CLIENT, warehouse_id, layout, MANAGER)
        assert refused.value.detail == error.value
    element_id = saved.elements[0].element_id
    turned_again = turned(1, (20, 30), 60)
    turned_again.element_id = element_id
    _in_use(db, warehouse_id)
    wms_layout.save_layout(db, CLIENT, warehouse_id, LayoutIn(elements = [turned_again]), MANAGER)
    latest = wms_layout_history.list_layout_versions(db, CLIENT, warehouse_id).items[0]
    assert [(one.action, one.new_code) for one in latest.changes] == [(ItemAction.MOVE, 'A1T1')]
