'''
    Placing what was received.

    What they protect: a level takes what its floor, height, free volume and
    weight limit allow; dropping a line proposes the rest on the same rack
    first, then the nearest, never the pivot area; placing beyond what is
    pending or what fits is refused; each placement counts in the receipt,
    which completes when every line is placed; the warehouse's stock comes
    from the movements.
'''
import pytest

from core.exceptions import InvalidInputError, RegisterNotFoundError
from schemas.wms_inbound import InboundStatus
from schemas.wms_layout import AisleIn, ElementIn, LayoutIn, LevelIn
from schemas.wms_stock import Allocation, PlacementIn, StockError
from services import wms, wms_inbound, wms_inbound_records, wms_layout, wms_layout_records
from services import wms_placement, wms_stock
from services import wms_warehouses
from tests.layout_fixtures import (  # pylint: disable=unused-import
    A1,
    CLIENT,
    MANAGER,
    _database,
    facility_in,
    warehouse_in
)
from tests.test_wms_inbound import VENDER, load_catalog, receipt

LEVEL = LevelIn(height_m = 1.5, capacity_weight_kg = 2000)


def _warehouse(db) -> tuple[int, list]:
    '''A1 with an aisle, two racks of three levels beside it, the pivot area, and the catalog.'''
    facility_id = wms.create_facility(db, CLIENT, facility_in(), MANAGER).facility_id
    load_catalog(db)
    warehouse_id = wms_warehouses.create_warehouse(db, CLIENT, facility_id, warehouse_in(A1),
                                                   MANAGER).warehouse_id
    types = {one.code: one.element_type_id
             for one in wms_layout_records.list_element_types(db, CLIENT).items}

    def rack(
        number: int,
        x: float
    ) -> ElementIn:
        return ElementIn(element_type_id = types['RACK'], aisle_key = 'a', number = number,
                         pos_x_m = x, pos_y_m = 8.8, width_m = 6, length_m = 1.2,
                         levels = [LEVEL, LEVEL, LEVEL])

    layout = wms_layout.save_layout(db, CLIENT, warehouse_id, LayoutIn(
        aisles = [AisleIn(key = 'a', number = 1, pos_x_m = 2, pos_y_m = 10, width_m = 40,
                          length_m = 3.5, bay_m = 6)],
        elements = [rack(1, 2), rack(3, 20), ElementIn(
            element_type_id = types['PIVOT'], number = 1, pos_x_m = 40, pos_y_m = 30, width_m = 8,
            length_m = 6, levels = [LevelIn(height_m = 3)])]), MANAGER)
    return warehouse_id, layout.elements


def _receipt(
    db,
    quantity: float = 320,
    key: str = 'NI-000123'
) -> int:
    return int(wms_inbound.receive_inbound(db, CLIENT, receipt(key, quantity), key,
                                           VENDER).request_id)


def test_a_drop_proposes_the_same_rack_first_and_never_the_pivot(db):
    '''49 sacks per level (the weight limit): 294 on the two racks, 26 without room.'''
    _, elements = _warehouse(db)
    request_id = _receipt(db)
    first, second = elements[0].locations, elements[1].locations
    proposal = wms_placement.propose(db, CLIENT, (request_id, 1), first[0].label_id)

    chosen = proposal.chosen
    assert (chosen.code, chosen.fits, proposal.fits_all) == ('A1P1R1N1', 49, False)
    assert [one.label_id for one in proposal.proposal] == [
        *(one.label_id for one in first), *(one.label_id for one in second)]
    assert [one.quantity for one in proposal.proposal] == [49] * 6
    assert (proposal.pending, proposal.unplaced) == (320, 26)


def test_placing_counts_in_the_receipt_and_in_the_stock(db):
    '''49 on R1 N1: the receipt is in progress, the location holds 49 sacks.'''
    warehouse_id, elements = _warehouse(db)
    request_id = _receipt(db)
    level = elements[0].locations[0].label_id
    placed = wms_placement.place(db, CLIENT, request_id, PlacementIn(
        line_number = 1, allocations = [Allocation(label_id = level, quantity = 49)]), MANAGER)

    assert placed.status is InboundStatus.IN_PROGRESS and placed.lines[0].quantity_done == 49
    stock = wms_stock.warehouse_stock(db, CLIENT, warehouse_id).locations
    assert [(one.code, one.items[0].quantity, one.items[0].lot) for one in stock] == [
        ('A1P1R1N1', 49, 'L-2611-07')]
    again = wms_placement.propose(db, CLIENT, (request_id, 1), None)
    assert again.pending == 271 and again.proposal[0].label_id != level


def test_placing_beyond_what_fits_or_is_pending_is_refused(db):
    '''One more sack on a full level, more than is pending, a location of nowhere.'''
    _, elements = _warehouse(db)
    request_id = _receipt(db)
    level = elements[0].locations[0].label_id
    wms_placement.place(db, CLIENT, request_id, PlacementIn(
        line_number = 1, allocations = [Allocation(label_id = level, quantity = 49)]), MANAGER)
    cases = [(level, 1, InvalidInputError, StockError.EXCEEDS_CAPACITY),
             (elements[1].locations[0].label_id, 300, InvalidInputError,
              StockError.EXCEEDS_PENDING),
             ('no-such-label', 1, RegisterNotFoundError, StockError.LOCATION_NOT_FOUND)]
    for label, quantity, error, code in cases:
        with pytest.raises(error) as refused:
            wms_placement.place(db, CLIENT, request_id, PlacementIn(
                line_number = 1, allocations = [Allocation(label_id = label, quantity = quantity)]),
                MANAGER)
        assert refused.value.detail == code.value


def test_a_receipt_placed_whole_is_completed_and_closed(db):
    '''Ten sacks placed: COMPLETED, and nothing more is placed on it.'''
    _, elements = _warehouse(db)
    request_id = _receipt(db, 10, 'NI-000200')
    level = elements[1].locations[2].label_id
    done = wms_placement.place(db, CLIENT, request_id, PlacementIn(
        line_number = 1, allocations = [Allocation(label_id = level, quantity = 10)]), MANAGER)
    assert done.status is InboundStatus.COMPLETED and done.completed_at is not None
    with pytest.raises(InvalidInputError) as closed:
        wms_placement.place(db, CLIENT, request_id, PlacementIn(
            line_number = 1, allocations = [Allocation(label_id = level, quantity = 1)]), MANAGER)
    assert closed.value.detail == StockError.REQUEST_CLOSED.value


def test_a_product_already_stored_is_proposed_beside_itself(db):
    '''49 on R3 N1 (full): the next proposal is R3 N2, not R1 N1 that comes first by code.'''
    _, elements = _warehouse(db)
    request_id = _receipt(db)
    wms_placement.place(db, CLIENT, request_id, PlacementIn(line_number = 1, allocations = [
        Allocation(label_id = elements[1].locations[0].label_id, quantity = 49)]), MANAGER)
    proposal = wms_placement.propose(db, CLIENT, (request_id, 1), None)
    assert proposal.proposal[0].label_id == elements[1].locations[1].label_id


def test_codes_are_ordered_as_people_read_them():
    '''A1P1R2 before A1P1R10, N2 before N10.'''
    codes = ['A1P1R10N1', 'A1P1R2N10', 'A1P1R2N2', 'A1X1']
    assert sorted(codes, key = wms_stock.code_order) == [
        'A1P1R2N2', 'A1P1R2N10', 'A1P1R10N1', 'A1X1']


def test_the_receipt_detail_says_where_each_part_went(db):
    '''49 on R1 N1 and 20 on R3 N1: the warehouse's list shows both, by code.'''
    _, elements = _warehouse(db)
    request_id = _receipt(db)
    wms_placement.place(db, CLIENT, request_id, PlacementIn(line_number = 1, allocations = [
        Allocation(label_id = elements[0].locations[0].label_id, quantity = 49),
        Allocation(label_id = elements[1].locations[0].label_id, quantity = 20)]), MANAGER)
    line = wms_inbound_records.list_inbound(db, CLIENT, 'Cochabamba').items[0].lines[0]
    assert (line.description, line.quantity_done) == (
        'Alimento balanceado gallinas ponedoras 40 kg', 69)
    assert [(one.code, one.quantity) for one in line.placements] == [('A1P1R1N1', 49),
                                                                    ('A1P1R3N1', 20)]


def test_a_new_product_is_proposed_in_empty_locations_first(db):
    '''R1 holds sacks: a product never stored goes first to an empty level, not beside the sacks.'''
    _, elements = _warehouse(db)
    sacks = _receipt(db)
    rack1 = elements[0].locations
    wms_placement.place(db, CLIENT, sacks, PlacementIn(line_number = 1, allocations = [
        Allocation(label_id = rack1[0].label_id, quantity = 40)]), MANAGER)
    other = receipt('NI-777', 10)
    other.lines[0].sku = 'SAL-MIN-25'
    request_id = int(wms_inbound.receive_inbound(db, CLIENT, other, 'NI-777', VENDER).request_id)
    proposal = wms_placement.propose(db, CLIENT, (request_id, 1), None)
    assert proposal.proposal[0].label_id == rack1[1].label_id
