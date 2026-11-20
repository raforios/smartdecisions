'''
    The stock alarm of a warehouse for sale.

    What they protect: a product's available stock (what the warehouse
    holds minus what orders set aside) is at or below its minimum, within
    the warning margin above it, inside its range or above its maximum;
    without a range it has no level; a warehouse not for sale has no alarm.
'''
from schemas.wms_stock import StockLevel
from services import wms_catalog, wms_levels, wms_outbound, wms_vender
from tests.layout_fixtures import CLIENT, _database  # pylint: disable=unused-import
from tests.test_wms_inbound import GALL, OMO, SALT, VENDER, catalog, vender_warehouses
from tests.test_wms_outbound import _stock, order


def _ranged(
    db,
    low: float,
    high: float
) -> None:
    '''The chicken feed with that range; the others without one.'''
    wms_catalog.receive_catalog(db, CLIENT, catalog(
        {**GALL, 'stockMinUni': low, 'stockMaxUni': high}, SALT, OMO), VENDER)


def _level(
    db,
    warehouse_id: int
) -> tuple:
    '''The chicken feed's available stock and level.'''
    item = wms_levels.stock_levels(db, CLIENT, warehouse_id).items[0]
    return item.sku, item.available, item.level


def test_each_level_against_the_range(db):
    '''118 sacks: near a minimum of 100, normal under 200, above a maximum of 100.'''
    warehouse_id, _ = _stock(db)
    assert _level(db, warehouse_id) == ('NUT-GALL-40', 118, None)
    _ranged(db, 100, 200)
    assert _level(db, warehouse_id)[2] is StockLevel.NEAR_MIN
    _ranged(db, 50, 200)
    assert _level(db, warehouse_id)[2] is StockLevel.NORMAL
    _ranged(db, 50, 100)
    assert _level(db, warehouse_id)[2] is StockLevel.ABOVE_MAX


def test_what_an_order_takes_out_is_no_longer_available(db):
    '''An order takes 60 out: 58 left, below a minimum of 100.'''
    warehouse_id, _ = _stock(db)
    _ranged(db, 100, 200)
    wms_outbound.receive_outbound(db, CLIENT, order('PD-1', 60), 'PD-1', VENDER)
    assert _level(db, warehouse_id) == ('NUT-GALL-40', 58, StockLevel.BELOW_MIN)


def test_a_warehouse_not_for_sale_has_no_alarm(db):
    '''VENDER marks warehouse 1 as not for sale: no levels.'''
    warehouse_id, _ = _stock(db)
    _ranged(db, 100, 200)
    wms_vender.receive_vender_warehouses(db, CLIENT, vender_warehouses(
        {'Id': 1, 'code': '1', 'description': 'Almacen Central', 'sale': False}), VENDER)
    levels = wms_levels.stock_levels(db, CLIENT, warehouse_id)
    assert (levels.for_sale, levels.items) == (False, [])
