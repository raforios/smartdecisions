'''
    Building and using a warehouse.

    What they protect: saving a layout again never touches the locations
    that have history; a warehouse or facility being built is deleted at
    once with everything inside; once a warehouse is in use it is not
    deleted, nor are its locations that hold stock or have history; it goes
    back to being built only empty, its movements archived and still in its
    kárdex. Deleting it then takes the receipts and orders that ran there.
'''
import pytest
from sqlalchemy import select

from core.exceptions import InvalidInputError, RegisterNotFoundError
from models.wms_inbound import InboundRequest
from models.wms_outbound import OutboundOrder
from models.wms_stock import Movement
from schemas.wms import WarehouseStatus, WarehouseStatusIn, WmsError
from schemas.wms_layout import LayoutError, LevelIn
from schemas.wms_stock import MovementKind
from services import wms, wms_layout, wms_moves, wms_outbound, wms_status, wms_stock
from services import wms_warehouses
from tests.layout_fixtures import (  # pylint: disable=unused-import
    CLIENT,
    MANAGER,
    _database,
    put_in_use
)
from tests.test_wms_inbound import VENDER
from tests.test_wms_outbound import _stock, order
from tests.test_wms_placement import _current, _warehouse


def _in_use(
    db,
    warehouse_id: int
) -> None:
    put_in_use(db, warehouse_id)


def test_saving_again_keeps_the_locations_with_history(db):
    '''Stock placed and the layout saved again, a level taller: the labels and the stock stay.'''
    warehouse_id, elements = _stock(db)
    _in_use(db, warehouse_id)
    layout = _current(db, warehouse_id)
    layout.elements[0].levels[0] = LevelIn(height_m = 1.6, capacity_weight_kg = 2000)
    saved = wms_layout.save_layout(db, CLIENT, warehouse_id, layout, MANAGER)
    assert [one.label_id for one in saved.elements[0].locations] == \
        [one.label_id for one in elements[0].locations]
    assert saved.elements[0].locations[0].height_m == 1.6
    assert len(wms_stock.warehouse_stock(db, CLIENT, warehouse_id).locations) == 3


def test_in_use_an_element_with_stock_stays(db):
    '''In use, removing the rack that holds sacks is refused.'''
    warehouse_id, _ = _stock(db)
    _in_use(db, warehouse_id)
    layout = _current(db, warehouse_id)
    layout.elements = layout.elements[1:]
    with pytest.raises(InvalidInputError) as kept:
        wms_layout.save_layout(db, CLIENT, warehouse_id, layout, MANAGER)
    assert kept.value.detail == LayoutError.ELEMENT_HOLDS_STOCK.value


def test_a_warehouse_in_use_is_not_deleted_and_goes_back_only_empty(db):
    '''In use: not deleted, not back holding stock; emptied, back with its kárdex archived.'''
    warehouse_id, _ = _stock(db)
    _in_use(db, warehouse_id)
    building = WarehouseStatusIn(status = WarehouseStatus.BUILDING)
    for action, error in [
            (lambda: wms_warehouses.remove_warehouse(db, CLIENT, warehouse_id, MANAGER),
             WmsError.WAREHOUSE_IN_USE),
            (lambda: wms_status.set_status(db, CLIENT, warehouse_id, building, MANAGER),
             WmsError.WAREHOUSE_NOT_EMPTY)]:
        with pytest.raises(InvalidInputError) as refused:
            action()
        assert refused.value.detail == error.value
    level_ids = [spot.level.id for spot in wms_stock.spots_of(
        db, CLIENT, [wms.find_warehouse(db, CLIENT, warehouse_id)])]
    db.add_all([Movement(client = CLIENT, kind = MovementKind.PICK, product_id = held.product_id,
                         lot_id = held.lot_id, from_level_id = level_id, quantity = held.quantity,
                         created_by = MANAGER)
                for level_id, items in wms_stock.holdings(db, level_ids).items() for held in items])
    db.flush()
    before = wms_moves.list_movements(db, CLIENT, warehouse_id).items
    assert wms_status.set_status(db, CLIENT, warehouse_id, building, MANAGER).status is \
        WarehouseStatus.BUILDING
    after = wms_moves.list_movements(db, CLIENT, warehouse_id).items
    assert sorted((one.kind, one.from_code, one.to_code, one.quantity) for one in after) == \
        sorted((one.kind, one.from_code, one.to_code, one.quantity) for one in before)
    assert not db.scalar(select(Movement.id).where(Movement.to_level_id.in_(level_ids)))
    wms_warehouses.remove_warehouse(db, CLIENT, warehouse_id, MANAGER)


def test_a_facility_being_built_is_deleted_at_once(db):
    '''Its warehouse with racks: all gone in one call.'''
    warehouse_id, _ = _warehouse(db, in_use = False)
    facility_id = wms.find_warehouse(db, CLIENT, warehouse_id).facility_id
    wms.delete_facility(db, CLIENT, facility_id, MANAGER)
    with pytest.raises(RegisterNotFoundError):
        wms.get_facility(db, CLIENT, facility_id)


def test_a_facility_with_a_warehouse_in_use_is_not_deleted(db):
    '''One warehouse in use keeps the whole facility.'''
    warehouse_id, _ = _stock(db)
    _in_use(db, warehouse_id)
    facility_id = wms.find_warehouse(db, CLIENT, warehouse_id).facility_id
    with pytest.raises(InvalidInputError) as kept:
        wms.delete_facility(db, CLIENT, facility_id, MANAGER)
    assert kept.value.detail == WmsError.FACILITY_IN_USE.value


def test_the_receipts_and_orders_that_ran_go_with_a_warehouse_back_to_being_built(db):
    '''The two receipts and an order of all 118 sacks: emptied, back to being built, gone.'''
    warehouse_id, _ = _stock(db)
    wms_outbound.receive_outbound(db, CLIENT, order('PD-1', 118), 'PD-1', VENDER)
    wms_status.set_status(db, CLIENT, warehouse_id,
                          WarehouseStatusIn(status = WarehouseStatus.BUILDING), MANAGER)
    wms_warehouses.remove_warehouse(db, CLIENT, warehouse_id, MANAGER)
    assert not db.scalars(select(InboundRequest)).all()
    assert not db.scalars(select(OutboundOrder)).all()
