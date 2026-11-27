'''
    A proposed layout for a warehouse being built.

    What they protect: parallel aisles with rows back to back between them
    fill the warehouse, and the proposal saves as it comes; the floor in
    front of a loading door stays free and the aisle nearest to it is the
    first; what is left beside the last aisle becomes floor zones when
    asked; a warehouse with a layout is proposed one as if empty, and saving
    it replaces what was there; one in use, or where nothing fits, gets none.
'''
import pytest

from core.exceptions import InvalidInputError
from schemas.wms import WmsError
from schemas.wms_layout import LayoutDraftIn, LayoutError, LayoutIn, OpeningKind
from services import wms_geometry, wms_layout, wms_layout_generator, wms_layout_records
from services import wms_openings
from tests.layout_fixtures import (  # pylint: disable=unused-import
    CLIENT,
    MANAGER,
    _database,
    put_in_use
)
from tests.test_wms_openings import AISLES, _warehouse, door_at


def _types(db) -> dict[str, int]:
    return {one.code: one.element_type_id
            for one in wms_layout_records.list_element_types(db, CLIENT).items}


def _draft(
    db,
    **changes
) -> LayoutDraftIn:
    '''Racks of 2.7 × 1.1 m with three levels, aisles of 3 m, a metre free along the walls.'''
    return LayoutDraftIn(**{'element_type_id': _types(db)['RACK'], 'element_width_m': 2.7,
                            'element_depth_m': 1.1, 'levels': 3, 'level_height_m': 1.5,
                            'capacity_pallets': 2, 'aisle_width_m': 3, 'wall_margin_m': 1,
                            'staging_depth_m': 6, **changes})


def test_parallel_aisles_with_rows_back_to_back_fill_the_warehouse(db):
    '''A1, 56 × 42 m: seven aisles of twenty racks a side, along its longest wall; it saves.'''
    warehouse_id, _ = _warehouse(db)
    proposal = wms_layout_generator.propose_layout(db, CLIENT, warehouse_id, _draft(db))

    assert (len(proposal.aisles), len(proposal.elements)) == (7, 280)
    assert all(aisle.width_m > aisle.length_m for aisle in proposal.aisles)
    assert [aisle.number for aisle in proposal.aisles] == list(range(1, 8))
    saved = wms_layout.save_layout(db, CLIENT, warehouse_id, proposal, MANAGER)
    assert len(saved.elements) == 280
    assert all(len(element.locations) == 3 for element in saved.elements)


def test_the_floor_in_front_of_a_loading_door_stays_free(db):
    '''A loading door on the far wall: nothing stands in front of it, its aisle is the first.'''
    warehouse_id, outline = _warehouse(db)
    door = door_at(outline, 25, far = True)
    wms_layout.save_layout(db, CLIENT, warehouse_id, LayoutIn(openings = [door]), MANAGER)
    proposal = wms_layout_generator.propose_layout(db, CLIENT, warehouse_id, _draft(db))

    zone = wms_geometry.rectangle((23, 42 - 6), (4, 6))
    assert not any(wms_geometry.overlap(wms_geometry.rectangle(
        (one.pos_x_m, one.pos_y_m), (one.width_m, one.length_m)), zone)
        for one in proposal.elements)
    assert len(proposal.elements) < 280
    first = next(aisle for aisle in proposal.aisles if aisle.number == 1)
    assert first.pos_y_m == max(aisle.pos_y_m for aisle in proposal.aisles)
    assert [one.kind for one in proposal.openings] == [OpeningKind.LOADING_DOOR]
    saved = wms_layout.save_layout(db, CLIENT, warehouse_id, proposal, MANAGER)
    assert len(saved.openings) == 1
    assert wms_openings.to_door((0, 0), []) == 0


def test_what_is_left_becomes_floor_zones_when_asked(db):
    '''Aisles of 2 m, rows 1.5 m deep, 1.25 m along the walls: the leftover is floor zones.'''
    warehouse_id, _ = _warehouse(db)
    draft = _draft(db, aisle_width_m = 2, element_depth_m = 1.5, wall_margin_m = 1.25,
                   floor_zones = True)
    proposal = wms_layout_generator.propose_layout(db, CLIENT, warehouse_id, draft)

    floor = _types(db)['FLOOR']
    zones = [one for one in proposal.elements if one.element_type_id == floor]
    assert zones and all(len(one.levels) == 1 for one in zones)
    without = wms_layout_generator.propose_layout(db, CLIENT, warehouse_id,
                                                  draft.model_copy(update = {'floor_zones': False}))
    assert not any(one.element_type_id == floor for one in without.elements)
    wms_layout.save_layout(db, CLIENT, warehouse_id, proposal, MANAGER)


def test_a_warehouse_with_a_layout_is_proposed_one_as_if_empty(db):
    '''An aisle drawn by hand: the proposal leaves it out, and saving it replaces it.'''
    warehouse_id, _ = _warehouse(db)
    wms_layout.save_layout(db, CLIENT, warehouse_id, LayoutIn(aisles = AISLES[:1]), MANAGER)
    proposal = wms_layout_generator.propose_layout(db, CLIENT, warehouse_id, _draft(db))
    saved = wms_layout.save_layout(db, CLIENT, warehouse_id, proposal, MANAGER)

    assert (len(saved.aisles), len(saved.elements)) == (7, 280)
    assert AISLES[0].pos_y_m not in {aisle.pos_y_m for aisle in saved.aisles}


def test_no_proposal_for_a_warehouse_in_use_or_too_small(db):
    '''Nothing fits; in use.'''
    warehouse_id, _ = _warehouse(db)
    with pytest.raises(InvalidInputError) as refused:
        wms_layout_generator.propose_layout(db, CLIENT, warehouse_id, _draft(
            db, element_depth_m = 20, aisle_width_m = 30))
    assert refused.value.detail == LayoutError.NOTHING_FITS.value
    put_in_use(db, warehouse_id)
    with pytest.raises(InvalidInputError) as in_use:
        wms_layout_generator.propose_layout(db, CLIENT, warehouse_id, _draft(db))
    assert in_use.value.detail == WmsError.WAREHOUSE_IN_USE.value
