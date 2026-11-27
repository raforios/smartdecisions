'''
    The doors and windows on a warehouse's walls, and the aisles' priority.

    What they protect: doors and windows are saved on their wall with their
    measures, a window with its sill and a door without; one off its wall
    or stepping on another is refused, and so are walls reshaped so that one
    no longer fits; the aisle nearest to a loading door comes first (a door
    for people does not count); in use, adding one is a version.
'''
import pytest
from pydantic import ValidationError

from core.exceptions import InvalidInputError
from schemas.wms_layout import AisleIn, ItemAction, LayoutError, LayoutIn, LayoutItem
from schemas.wms_layout import OpeningIn, OpeningKind, PlanPoint
from services import wms, wms_layout, wms_layout_history, wms_openings, wms_warehouses
from tests.layout_fixtures import (  # pylint: disable=unused-import
    A1,
    CLIENT,
    MANAGER,
    _database,
    facility_in,
    put_in_use,
    warehouse_in
)

# A1 is 56 × 42 m: two aisles across it, one near the wall at y = 0 and
# one near the wall at y = 42.
AISLES = [AisleIn(key = 'north', number = 1, pos_x_m = 2, pos_y_m = 4, width_m = 48,
                  length_m = 3.5, bay_m = 6),
          AisleIn(key = 'south', number = 2, pos_x_m = 2, pos_y_m = 34, width_m = 48,
                  length_m = 3.5, bay_m = 6)]


def door_at(
    outline: list[PlanPoint],
    x: float,
    kind: OpeningKind = OpeningKind.LOADING_DOOR,
    far: bool = False
) -> OpeningIn:
    '''
        A door 4 m wide whose middle is at x on the wall at y = 0 of the
        plan (at the far wall, y = length, when far), whichever way it runs.
    '''
    edge = max(point.y for point in outline) if far else 0
    count = len(outline)
    for index, start in enumerate(outline):
        end = outline[(index + 1) % count]
        if abs(start.y - edge) < 0.1 and abs(end.y - edge) < 0.1:
            offset = abs(x - start.x) - 2
            return OpeningIn(kind = kind, wall = index + 1, offset_m = offset, width_m = 4,
                             height_m = 4.5)
    raise AssertionError('no wall along the plan\'s x axis')


def _warehouse(db) -> tuple[int, list[PlanPoint]]:
    facility_id = wms.create_facility(db, CLIENT, facility_in(), MANAGER).facility_id
    warehouse_id = wms_warehouses.create_warehouse(db, CLIENT, facility_id, warehouse_in(A1),
                                                   MANAGER).warehouse_id
    return warehouse_id, wms_layout.get_layout(db, CLIENT, warehouse_id).plan.outline


def test_doors_and_windows_are_saved_on_their_walls(db):
    '''A loading door, a door for people and a window; a window needs its sill.'''
    warehouse_id, outline = _warehouse(db)
    window = OpeningIn(kind = OpeningKind.WINDOW, name = 'Ventana', wall = 1, offset_m = 30,
                       width_m = 2, height_m = 1.2, sill_m = 2.5)
    saved = wms_layout.save_layout(db, CLIENT, warehouse_id, LayoutIn(openings = [
        door_at(outline, 10), door_at(outline, 40, OpeningKind.STAFF_DOOR, far = True),
        window]), MANAGER)

    assert sorted(one.kind for one in saved.openings) == sorted(OpeningKind)
    assert next(one for one in saved.openings if one.kind is OpeningKind.WINDOW).sill_m == 2.5
    with pytest.raises(ValidationError):
        OpeningIn(kind = OpeningKind.WINDOW, wall = 1, offset_m = 0, width_m = 2, height_m = 1)
    with pytest.raises(ValidationError):
        OpeningIn(kind = OpeningKind.STAFF_DOOR, wall = 1, offset_m = 0, width_m = 1,
                  height_m = 2, sill_m = 1)


def test_doors_off_their_wall_or_on_each_other_are_refused(db):
    '''Past the wall's end, on a wall that does not exist, two on one spot.'''
    warehouse_id, outline = _warehouse(db)
    door = door_at(outline, 10)
    cases = [
        (door.model_copy(update = {'offset_m': 55}), LayoutError.OPENING_OFF_WALL),
        (door.model_copy(update = {'wall': 9}), LayoutError.OPENING_OFF_WALL),
        (door.model_copy(update = {'offset_m': door.offset_m + 3}), LayoutError.OPENINGS_OVERLAP),
    ]
    for other, error in cases:
        with pytest.raises(InvalidInputError) as refused:
            wms_layout.save_layout(db, CLIENT, warehouse_id, LayoutIn(openings = [door, other]),
                                   MANAGER)
        assert refused.value.detail == error.value


def test_the_walls_keep_their_doors(db):
    '''Walls shortened past a door: refused.'''
    warehouse_id, outline = _warehouse(db)
    wms_layout.save_layout(db, CLIENT, warehouse_id, LayoutIn(openings = [
        door_at(outline, 50)]), MANAGER)
    with pytest.raises(InvalidInputError) as left_out:
        wms_warehouses.update_warehouse(db, CLIENT, warehouse_id, warehouse_in(
            [(-57, -37), (-30, -37), (-30, 5), (-57, 5)]), MANAGER)
    assert left_out.value.detail == LayoutError.OPENING_OFF_WALL.value


def test_the_aisle_nearest_to_a_loading_door_comes_first(db):
    '''No loading door: no priority; one at the far wall: aisle 2 first; a door for people does
    not count.'''
    warehouse_id, outline = _warehouse(db)
    alone = wms_layout.save_layout(db, CLIENT, warehouse_id, LayoutIn(aisles = AISLES, openings = [
        door_at(outline, 25, OpeningKind.STAFF_DOOR)]), MANAGER)
    assert [one.priority for one in alone.aisles] == [None, None]

    saved = wms_layout.save_layout(db, CLIENT, warehouse_id, LayoutIn(aisles = AISLES, openings = [
        door_at(outline, 25, OpeningKind.STAFF_DOOR), door_at(outline, 25, far = True)]), MANAGER)
    assert {one.number: one.priority for one in saved.aisles} == {1: 2, 2: 1}
    assert wms_openings.to_door((0, 0), []) == 0


def test_a_door_added_in_use_is_a_version(db):
    '''In use, a loading door added: a version with the door.'''
    warehouse_id, outline = _warehouse(db)
    put_in_use(db, warehouse_id)
    wms_layout.save_layout(db, CLIENT, warehouse_id, LayoutIn(openings = [
        door_at(outline, 10)], note = 'Puerta de carga'), MANAGER)

    version = wms_layout_history.list_layout_versions(db, CLIENT, warehouse_id).items[0]
    assert [(one.entity, one.action) for one in version.changes] == [
        (LayoutItem.OPENING, ItemAction.CREATE)]
    assert [one.kind for one in version.openings] == [OpeningKind.LOADING_DOOR]
