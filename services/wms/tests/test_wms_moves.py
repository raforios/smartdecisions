'''
    Moving products between locations, and the kárdex.

    What they protect: part of a location moves to another within what fits
    there; nothing set aside for an order moves; two locations exchange what
    they hold straight, each way recorded; a facility's vehicle says how many
    trips a move takes; the kárdex shows every movement of the warehouse.
'''
import pytest

from core.exceptions import InvalidInputError, RegisterNotFoundError
from models.wms import Facility
from schemas.wms_stock import MoveError, MoveIn, MovementKind, StockError, SwapIn, VehicleIn
from services import wms, wms_moves, wms_outbound, wms_stock, wms_vehicles
from tests.layout_fixtures import (  # pylint: disable=unused-import
    CLIENT,
    MANAGER,
    OTHER_CLIENT,
    _database,
    facility_in
)
from tests.test_wms_inbound import VENDER
from tests.test_wms_outbound import _stock, order

SKU = 'NUT-GALL-40'


def _held(
    db,
    warehouse_id: int
) -> dict[str, list]:
    return {one.code: [(item.lot, item.quantity) for item in one.items]
            for one in wms_stock.warehouse_stock(db, CLIENT, warehouse_id).locations}


def _facility(
    db,
    warehouse_id: int
) -> Facility:
    return wms.find_facility(db, CLIENT, wms.find_warehouse(db, CLIENT, warehouse_id).facility_id)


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


def test_two_locations_swap_straight_and_a_vehicle_says_the_trips(db):
    '''R1 N2 (49 of L-1) and R3 N1 (20 of L-2) exchange; 1 t carries them in 2 + 1 trips.'''
    warehouse_id, elements = _stock(db)
    first, second = elements[0].locations[1], elements[1].locations[0]
    vehicle = wms_vehicles.create_vehicle(db, _facility(db, warehouse_id),
                                          VehicleIn(name = 'Montacargas 1', capacity_kg = 1000),
                                          MANAGER)
    done = wms_moves.swap(db, CLIENT, SwapIn(first_label = first.label_id,
                                             second_label = second.label_id,
                                             vehicle_id = vehicle.vehicle_id), MANAGER)
    assert [(one.from_code, one.to_code, one.quantity) for one in done.items] == [
        ('A1P1R1N2', 'A1P1R3N1', 49), ('A1P1R3N1', 'A1P1R1N2', 20)]
    # 49 sacks of 40.2 kg are 1969.8 kg: two trips; 20 are 804 kg: one.
    assert done.trips == 3
    held = _held(db, warehouse_id)
    assert held['A1P1R1N2'] == [('L-2', 20)] and held['A1P1R3N1'] == [('L-1', 49)]
    by_hand = wms_moves.move(db, CLIENT, MoveIn(from_label = second.label_id,
                                                to_label = first.label_id, sku = SKU, lot = 'L-1',
                                                quantity = 9), MANAGER)
    assert by_hand.trips is None


def test_a_facility_keeps_its_vehicles(db):
    '''Added, changed, listed by name, taken out; another facility's is not found.'''
    warehouse_id, elements = _stock(db)
    facility = _facility(db, warehouse_id)
    added = wms_vehicles.create_vehicle(db, facility, VehicleIn(name = 'Zorra', capacity_kg = 3000),
                                        MANAGER)
    changed = wms_vehicles.update_vehicle(db, CLIENT, added.vehicle_id,
                                          VehicleIn(name = 'Montacargas', capacity_kg = 2500),
                                          MANAGER)
    assert (changed.name, changed.capacity_kg) == ('Montacargas', 2500)
    assert [one.name for one in wms_vehicles.list_vehicles(db, facility).items] == ['Montacargas']
    other = wms.find_facility(db, CLIENT, wms.create_facility(db, CLIENT, facility_in('PLANTA-02'),
                                                              MANAGER).facility_id)
    foreign = wms_vehicles.create_vehicle(db, other, VehicleIn(name = 'Otro', capacity_kg = 1000),
                                          MANAGER)
    with pytest.raises(RegisterNotFoundError) as elsewhere:
        wms_moves.move(db, CLIENT, MoveIn(from_label = elements[0].locations[0].label_id,
                                          to_label = elements[1].locations[1].label_id, sku = SKU,
                                          lot = 'L-1', quantity = 1,
                                          vehicle_id = foreign.vehicle_id), MANAGER)
    assert elsewhere.value.detail == MoveError.VEHICLE_NOT_FOUND.value
    wms_vehicles.remove_vehicle(db, CLIENT, added.vehicle_id, MANAGER)
    assert not wms_vehicles.list_vehicles(db, facility).items
    with pytest.raises(RegisterNotFoundError):
        wms_vehicles.find_vehicle(db, OTHER_CLIENT, foreign.vehicle_id)
