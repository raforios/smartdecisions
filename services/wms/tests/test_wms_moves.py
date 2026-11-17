'''
    Moving products between locations, and the kárdex.

    What they protect: part of a location moves to another within what fits
    there; nothing set aside for an order moves; two locations exchange what
    they hold through the pivot area in three recorded steps; the kárdex
    shows every movement of the warehouse.
'''
import pytest

from core.exceptions import InvalidInputError
from schemas.wms_stock import MoveError, MoveIn, MovementKind, StockError, SwapIn
from services import wms_moves, wms_outbound, wms_stock
from services.wms_stock import spots_of
from tests.layout_fixtures import CLIENT, MANAGER, _database  # pylint: disable=unused-import
from tests.test_wms_inbound import VENDER
from tests.test_wms_outbound import _stock, order

SKU = 'NUT-GALL-40'


def _held(
    db,
    warehouse_id: int
) -> dict[str, list]:
    return {one.code: [(item.lot, item.quantity) for item in one.items]
            for one in wms_stock.warehouse_stock(db, CLIENT, warehouse_id).locations}


def test_part_of_a_location_moves_within_what_fits(db):
    '''9 of L-1 from R1 N1 to R3 N2, on the kárdex as a relocation.'''
    warehouse_id, elements = _stock(db)
    rack1, rack3 = elements[0].locations, elements[1].locations
    moved = wms_moves.move(db, CLIENT, MoveIn(from_label = rack1[0].label_id,
                                              to_label = rack3[1].label_id, sku = SKU, lot = 'L-1',
                                              quantity = 9), MANAGER).items[0]
    assert (moved.kind, moved.from_code, moved.to_code) == (MovementKind.RELOCATE, 'A1P1R1N1',
                                                            'A1P1R3N2')
    held = _held(db, warehouse_id)
    assert held['A1P1R1N1'] == [('L-1', 40)] and held['A1P1R3N2'] == [('L-1', 9)]
    assert wms_moves.list_movements(db, CLIENT, warehouse_id).items[0].movement_id == \
        moved.movement_id


def test_a_move_is_refused_when_it_cannot_be_done(db):
    '''Same place, more than is there, what an order set aside, a full level.'''
    _, elements = _stock(db)
    rack1, rack3 = elements[0].locations, elements[1].locations
    wms_outbound.receive_outbound(db, CLIENT, order('PD-1', 20), 'PD-1', VENDER)
    cases = [
        (MoveIn(from_label = rack1[0].label_id, to_label = rack1[0].label_id, sku = SKU,
                lot = 'L-1', quantity = 1), MoveError.SAME_LOCATION),
        (MoveIn(from_label = rack1[0].label_id, to_label = rack3[1].label_id, sku = SKU,
                lot = 'L-1', quantity = 50), MoveError.STOCK_NOT_HERE),
        (MoveIn(from_label = rack3[0].label_id, to_label = rack3[1].label_id, sku = SKU,
                lot = 'L-2', quantity = 1), MoveError.STOCK_RESERVED),
        (MoveIn(from_label = rack1[1].label_id, to_label = rack1[0].label_id, sku = SKU,
                lot = 'L-1', quantity = 1), StockError.EXCEEDS_CAPACITY)]
    for moved, error in cases:
        with pytest.raises(InvalidInputError) as refused:
            wms_moves.move(db, CLIENT, moved, MANAGER)
        assert refused.value.detail == error.value


def test_two_locations_swap_through_the_pivot_in_three_steps(db):
    '''R1 N2 (49 of L-1) and R3 N1 (20 of L-2) exchange; the pivot ends empty.'''
    warehouse_id, elements = _stock(db)
    first, second = elements[0].locations[1], elements[1].locations[0]
    made = wms_moves.swap(db, CLIENT, SwapIn(first_label = first.label_id,
                                             second_label = second.label_id), MANAGER).items
    assert [(one.from_code, one.to_code, one.quantity) for one in made] == [
        ('A1P1R1N2', 'A1X1', 49), ('A1P1R3N1', 'A1P1R1N2', 20), ('A1X1', 'A1P1R3N1', 49)]
    held = _held(db, warehouse_id)
    assert held['A1P1R1N2'] == [('L-2', 20)] and held['A1P1R3N1'] == [('L-1', 49)]
    assert 'A1X1' not in held
    with pytest.raises(InvalidInputError) as no_pivot:
        wms_moves.swap(db, CLIENT, SwapIn(first_label = first.label_id,
                                          second_label = second.label_id,
                                          pivot_label = elements[0].locations[2].label_id), MANAGER)
    assert no_pivot.value.detail == MoveError.PIVOT_REQUIRED.value
    # The pivot as one of the two: the goods would only go back and forth.
    warehouse = wms_moves.find_spot(db, CLIENT, first.label_id)[0]
    pivot = next(one for one in spots_of(db, CLIENT, [warehouse]) if one.is_pivot)
    with pytest.raises(InvalidInputError) as itself:
        wms_moves.swap(db, CLIENT, SwapIn(first_label = pivot.level.label_id,
                                          second_label = second.label_id), MANAGER)
    assert itself.value.detail == MoveError.PIVOT_IN_SWAP.value
