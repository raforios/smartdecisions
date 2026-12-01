'''
    What each location holds and how much more fits in it.

    A location's stock is what the movements brought in minus what they took
    out, per product and lot, in units. How many more units of a product fit
    is the smallest of three: how many the level's floor and height take
    when empty (turned either way on the floor), how many the free volume
    takes, and how many the free weight takes when the level has a limit.
'''
import math
from collections import defaultdict
from dataclasses import dataclass

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from models.wms import Warehouse
from models.wms_inbound import Lot, Product
from models.wms_layout import Element, ElementLevel
from models.wms_stock import Movement
from schemas.wms_stock import LocationStock, StockItem, WarehouseStockOut
from services.wms import find_warehouse
from services.wms_coding import coding_of
from services.wms_expiry import expiry_light, expiry_ranges, today
from services.wms_layout_records import client_types, codes_of

CM_PER_M = 100


@dataclass(frozen = True)
class Spot:
    '''
        A location with what is needed to say how much fits in it.
    '''
    level: ElementLevel
    element: Element
    code: str


@dataclass(frozen = True)
class Presentation:
    '''
        The outer measures of one unit of a product.
    '''
    length_cm: float
    width_cm: float
    height_cm: float
    weight_kg: float


@dataclass(frozen = True)
class Holding:
    '''
        A product and lot in a location, in its base unit.
    '''
    product_id: int
    lot_id: int | None
    quantity: float


def spots_of(
    db: Session,
    client: str,
    warehouses: list[Warehouse]
) -> list[Spot]:
    '''
        Every location of the warehouses, with its code.

        Args:
            db (Session): The database session.
            client (str): The company the token names.
            warehouses (list[Warehouse]): The warehouses.

        Returns:
            list[Spot]: One per level of each element.
    '''
    types = client_types(db, client)
    coding = coding_of(db, client)
    spots = []
    for warehouse in warehouses:
        codes = codes_of(warehouse, types)
        elements = db.scalars(select(Element).where(Element.warehouse_id == warehouse.id)).all()
        for element in elements:
            kind = types[element.element_type_id]
            code = codes[element.id]
            spots.extend(Spot(level = level, element = element,
                              code = coding.location(code, kind.has_levels, level.level))
                         for level in element.levels)
    return spots


def holdings(
    db: Session,
    level_ids: list[int]
) -> dict[int, list[Holding]]:
    '''
        What each location holds: in minus out, per product and lot.

        Args:
            db (Session): The database session.
            level_ids (list[int]): The locations.

        Returns:
            dict[int, list[Holding]]: Per location, what it holds (nothing left out).
    '''
    totals: dict[tuple, float] = defaultdict(float)
    for column, sign in ((Movement.to_level_id, 1), (Movement.from_level_id, -1)):
        rows = db.execute(select(column, Movement.product_id, Movement.lot_id,
                                 func.sum(Movement.quantity))
                          .where(column.in_(level_ids))
                          .group_by(column, Movement.product_id, Movement.lot_id)).all()
        for level_id, product_id, lot_id, quantity in rows:
            totals[(level_id, product_id, lot_id)] += sign * float(quantity)
    held: dict[int, list[Holding]] = defaultdict(list)
    for (level_id, product_id, lot_id), quantity in totals.items():
        if quantity > 0:
            held[level_id].append(Holding(product_id, lot_id, quantity))
    return held


def unit_of(product: Product) -> Presentation:
    '''
        One unit of the product, the one its stock is kept in.

        Args:
            product (Product): The product.
    '''
    return Presentation(length_cm = float(product.length_cm_uni),
                        width_cm = float(product.width_cm_uni),
                        height_cm = float(product.height_cm_uni),
                        weight_kg = float(product.weight_kg_uni))


def _volume_cm3(unit: Presentation) -> float:
    '''
        The outer volume of a unit.

        Args:
            unit (Presentation): The unit.
    '''
    return unit.length_cm * unit.width_cm * unit.height_cm


def _capacity_cm3(spot: Spot) -> float:
    '''
        The volume of a level: its element's floor times its own height.

        Args:
            spot (Spot): The location.
    '''
    return (float(spot.element.width_m) * float(spot.element.length_m)
            * float(spot.level.height_m) * CM_PER_M ** 3)


def _used_cm3(
    held: list[Holding],
    products: dict[int, Product]
) -> float:
    '''
        The volume what a location holds takes, in base units.

        Args:
            held (list[Holding]): What it holds.
            products (dict[int, Product]): The products it holds, by id.
    '''
    return sum(one.quantity * _volume_cm3(unit_of(products[one.product_id])) for one in held)


def _empty_fit(
    spot: Spot,
    unit: Presentation
) -> int:
    '''
        How many units an empty level takes: on its floor turned either way,
        times how many layers its height takes.

        Args:
            spot (Spot): The location.
            unit (Presentation): The unit.
    '''
    width = float(spot.element.width_m) * CM_PER_M
    depth = float(spot.element.length_m) * CM_PER_M
    height = float(spot.level.height_m) * CM_PER_M
    length, breadth = unit.length_cm, unit.width_cm
    floor = max(math.floor(width / length) * math.floor(depth / breadth),
                math.floor(width / breadth) * math.floor(depth / length))
    return floor * math.floor(height / unit.height_cm)


def fits(
    spot: Spot,
    unit: Presentation,
    held: list[Holding],
    products: dict[int, Product]
) -> int:
    '''
        How many more units of a product fit in a location.

        Args:
            spot (Spot): The location.
            unit (Presentation): One unit of the product to place.
            held (list[Holding]): What the location already holds.
            products (dict[int, Product]): The products it holds, by id.

        Returns:
            int: How many units, never below zero.
    '''
    free_cm3 = _capacity_cm3(spot) - _used_cm3(held, products)
    room = [_empty_fit(spot, unit), math.floor(free_cm3 / _volume_cm3(unit))]
    if spot.level.capacity_weight_kg is not None:
        used_kg = sum(one.quantity * unit_of(products[one.product_id]).weight_kg
                      for one in held)
        room.append(math.floor((float(spot.level.capacity_weight_kg) - used_kg)
                               / unit.weight_kg))
    return max(0, min(room))


def used_volume_pct(
    spot: Spot,
    held: list[Holding],
    products: dict[int, Product]
) -> float:
    '''
        How full a location is by volume, in percent.

        Args:
            spot (Spot): The location.
            held (list[Holding]): What it holds.
            products (dict[int, Product]): The products it holds, by id.
    '''
    return round(min(100.0, 100 * _used_cm3(held, products) / _capacity_cm3(spot)), 1)


def products_by_id(
    db: Session,
    product_ids: set[int]
) -> dict[int, Product]:
    '''
        Products by id.

        Args:
            db (Session): The database session.
            product_ids (set[int]): The products.
    '''
    if not product_ids:
        return {}
    return {row.id: row for row in db.scalars(select(Product).where(Product.id.in_(product_ids)))}


def warehouse_stock(
    db: Session,
    client: str,
    warehouse_id: int
) -> WarehouseStockOut:
    '''
        The locations of a warehouse that hold something, with what they hold
        and how near it is to expiring.

        Args:
            db (Session): The database session.
            client (str): The company the token names.
            warehouse_id (int): The warehouse.

        Returns:
            WarehouseStockOut: Per location, its products and lots and its
                expiry light.
    '''
    warehouse = find_warehouse(db, client, warehouse_id)
    spots = spots_of(db, client, [warehouse])
    held = holdings(db, [spot.level.id for spot in spots])
    products = products_by_id(db, {one.product_id for items in held.values() for one in items})
    lots = {lot.id: lot for product in products.values() for lot in _lots_of(db, product)}
    ranges, day = expiry_ranges(db, client), today()
    locations = []
    for spot in spots:
        if not held.get(spot.level.id):
            continue
        items = [StockItem(sku = products[one.product_id].sku,
                           name = products[one.product_id].name,
                           supplier = products[one.product_id].supplier.name,
                           lot = lots[one.lot_id].lot_code if one.lot_id else None,
                           expiry_date = lots[one.lot_id].expiry_date if one.lot_id else None,
                           quantity = one.quantity)
                 for one in held[spot.level.id]]
        locations.append(LocationStock(
            label_id = spot.level.label_id, code = spot.code, element_id = spot.element.id,
            level = spot.level.level,
            used_volume_pct = used_volume_pct(spot, held[spot.level.id], products),
            expiry_light = expiry_light([one.expiry_date for one in items], ranges, day),
            items = items))
    return WarehouseStockOut(warehouse_id = warehouse.id, expiry_ranges = ranges,
                             locations = locations)


def _lots_of(
    db: Session,
    product: Product
) -> list:
    '''
        A product's lots.

        Args:
            db (Session): The database session.
            product (Product): The product.
    '''
    return list(db.scalars(select(Lot).where(Lot.product_id == product.id)).all())
