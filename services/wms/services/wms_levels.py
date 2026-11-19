'''
    The stock alarm of a warehouse for sale: each product that has moved
    through it, with what is available there (what it holds minus what
    orders set aside, which is already committed) against the range the
    catalog gives it. At or below the minimum is the alarm; within the
    warning margin above it, the warning; above the maximum, more than is
    needed.
'''
from collections import defaultdict

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from core.utils import load_parameters
from models.wms import Warehouse
from models.wms_inbound import Product
from models.wms_stock import Movement
from schemas.wms_stock import ProductLevel, StockLevel, StockLevelsOut
from services.wms import find_warehouse
from services.wms_outbound import open_reservations
from services.wms_stock import holdings, products_by_id, spots_of

PARAMETERS = load_parameters({'WMS_STOCK_WARNING_PCT': float})


def level_of(
    available: float,
    product: Product
) -> StockLevel | None:
    '''
        Where an available quantity stands against the product's range.

        Args:
            available (float): Units available.
            product (Product): The product, with its range.

        Returns:
            StockLevel | None: Its level; None without a range.
    '''
    low = None if product.stock_min_uni is None else float(product.stock_min_uni)
    high = None if product.stock_max_uni is None else float(product.stock_max_uni)
    if low is None and high is None:
        return None
    if low is not None and available <= low:
        return StockLevel.BELOW_MIN
    if low is not None and available <= low * (1 + PARAMETERS['WMS_STOCK_WARNING_PCT'] / 100):
        return StockLevel.NEAR_MIN
    if high is not None and available > high:
        return StockLevel.ABOVE_MAX
    return StockLevel.NORMAL


def for_sale(warehouse: Warehouse) -> bool:
    '''
        Whether a warehouse is matched to one of VENDER's that is for sale.

        Args:
            warehouse (Warehouse): The warehouse.
    '''
    return warehouse.vender_warehouse is not None and warehouse.vender_warehouse.sale


def _available(
    db: Session,
    level_ids: list[int]
) -> dict[int, float]:
    '''
        What is available of each product in some locations: what they hold
        minus what orders set aside, in units.

        Args:
            db (Session): The database session.
            level_ids (list[int]): The locations.
    '''
    available: dict[int, float] = defaultdict(float)
    for items in holdings(db, level_ids).values():
        for one in items:
            available[one.product_id] += one.quantity
    for (_, product_id, _), quantity in open_reservations(db, level_ids).items():
        available[product_id] -= quantity
    return available


def stock_levels(
    db: Session,
    client: str,
    warehouse_id: int
) -> StockLevelsOut:
    '''
        The level of each product that has moved through a warehouse for
        sale, the lowest first.

        Args:
            db (Session): The database session.
            client (str): The company the token names.
            warehouse_id (int): The warehouse.

        Returns:
            StockLevelsOut: Each product with its available stock and level.

        Raises:
            RegisterNotFoundError: WAREHOUSE_NOT_FOUND.
    '''
    warehouse = find_warehouse(db, client, warehouse_id)
    if not for_sale(warehouse):
        return StockLevelsOut(warehouse_id = warehouse.id, for_sale = False, items = [])
    level_ids = [spot.level.id for spot in spots_of(db, client, [warehouse])]
    moved = set(db.scalars(select(Movement.product_id).where(or_(
        Movement.to_level_id.in_(level_ids), Movement.from_level_id.in_(level_ids)))))
    available = _available(db, level_ids)
    items = [ProductLevel(sku = product.sku, name = product.name, supplier = product.supplier.name,
                          available = round(max(0.0, available[product.id]), 3),
                          stock_min_uni = None if product.stock_min_uni is None
                          else float(product.stock_min_uni),
                          stock_max_uni = None if product.stock_max_uni is None
                          else float(product.stock_max_uni),
                          level = level_of(max(0.0, available[product.id]), product))
             for product in products_by_id(db, moved).values()]
    order = list(StockLevel)
    items.sort(key = lambda one: (one.level is None,
                                  order.index(one.level) if one.level else 0, one.sku))
    return StockLevelsOut(warehouse_id = warehouse.id, for_sale = True, items = items)
