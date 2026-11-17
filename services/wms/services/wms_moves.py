'''
    Moving products between locations, and the kárdex that records it.

    A move takes part of what a location holds to another one, within what
    fits there. Two locations exchange what they hold straight from one to
    the other (Rafael, 17-nov-2026: the pivot area was too bureaucratic);
    each way is a movement. Made with a facility's vehicle, a move or a swap
    also says how many trips it takes. What is set aside for an order does
    not move: the order counts on finding it there.
'''
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from core.exceptions import InvalidInputError, RegisterNotFoundError
from core.logger_config import custom_logger as logger
from models.wms import Facility, Warehouse
from models.wms_inbound import Lot, Product
from models.wms_layout import Element, ElementLevel
from models.wms_stock import ArchivedMovement, Movement
from schemas.wms_stock import (
    MoveError,
    MoveIn,
    MovementKind,
    MovementOut,
    MovementsResponse,
    MovesDone,
    StockError,
    SwapIn
)
from services.wms import find_warehouse
from services.wms_outbound import open_reservations
from services.wms_stock import Holding, Spot, base_unit, fits, holdings, products_by_id, spots_of
from services.wms_vehicles import trips, vehicle_for

# Quantities come with three decimals: below this, nothing is left.
_EPSILON = 1e-6


def find_spot(
    db: Session,
    client: str,
    label_id: str
) -> tuple[Warehouse, Spot]:
    '''
        A location of the client's active warehouses, by its label.

        Args:
            db (Session): The database session.
            client (str): The company the token names.
            label_id (str): The location's label.

        Returns:
            tuple[Warehouse, Spot]: Its warehouse and the location.

        Raises:
            RegisterNotFoundError: LOCATION_NOT_FOUND, also for another client's.
    '''
    warehouse = db.scalar(select(Warehouse).join(Facility).join(Element).join(ElementLevel).where(
        ElementLevel.label_id == label_id, Facility.client == client,
        Warehouse.is_active.is_(True)))
    spot = None
    if warehouse is not None:
        spot = next((one for one in spots_of(db, client, [warehouse])
                     if one.level.label_id == label_id), None)
    if spot is None:
        raise RegisterNotFoundError(detail = StockError.LOCATION_NOT_FOUND.value)
    return warehouse, spot


def _relocate(
    db: Session,
    route: tuple[Spot, Spot],
    item: Holding,
    author: tuple[str, str],
    there: list[Holding] | None = None
) -> Movement:
    '''
        Moves a quantity of a product and lot from one location to another,
        if it fits there.

        Args:
            db (Session): The database session.
            route (tuple[Spot, Spot]): From and to.
            item (Holding): The product, lot and quantity, in base units.
            author (tuple[str, str]): The client and who moves it.
            there (list[Holding] | None): What the destination will hold
                besides; by default what it holds now.

        Raises:
            InvalidInputError: EXCEEDS_CAPACITY.
    '''
    origin, destination = route
    if there is None:
        there = holdings(db, [destination.level.id]).get(destination.level.id, [])
    products = products_by_id(db, {item.product_id} | {one.product_id for one in there})
    room = fits(destination, base_unit(products[item.product_id]), there, products)
    if item.quantity > room + _EPSILON:
        raise InvalidInputError(detail = StockError.EXCEEDS_CAPACITY.value)
    movement = Movement(client = author[0], kind = MovementKind.RELOCATE,
                        product_id = item.product_id, lot_id = item.lot_id,
                        from_level_id = origin.level.id, to_level_id = destination.level.id,
                        quantity = round(item.quantity, 3), created_by = author[1])
    db.add(movement)
    db.flush()
    return movement


def _free_items(
    db: Session,
    spot: Spot
) -> list[Holding]:
    '''
        Everything a location holds, refused when part of it is set aside.

        Args:
            db (Session): The database session.
            spot (Spot): The location.

        Raises:
            InvalidInputError: STOCK_RESERVED.
    '''
    if any(quantity > _EPSILON for quantity in open_reservations(db, [spot.level.id]).values()):
        raise InvalidInputError(detail = MoveError.STOCK_RESERVED.value)
    return holdings(db, [spot.level.id]).get(spot.level.id, [])


def move(
    db: Session,
    client: str,
    data: MoveIn,
    user: str
) -> MovesDone:
    '''
        Moves part of what a location holds to another one.

        Args:
            db (Session): The database session.
            client (str): The company the token names.
            data (MoveIn): From, to, the product, its lot and how much.
            user (str): Who moves it.

        Returns:
            MovesDone: The movement made, and the trips with a vehicle.

        Raises:
            InvalidInputError: SAME_LOCATION, STOCK_NOT_HERE, STOCK_RESERVED or
                EXCEEDS_CAPACITY.
            RegisterNotFoundError: PRODUCT_NOT_FOUND, LOCATION_NOT_FOUND or
                VEHICLE_NOT_FOUND.
    '''
    if data.from_label == data.to_label:
        raise InvalidInputError(detail = MoveError.SAME_LOCATION.value)
    product = db.scalar(select(Product).where(Product.client == client, Product.sku == data.sku))
    if product is None:
        raise RegisterNotFoundError(detail = MoveError.PRODUCT_NOT_FOUND.value)
    lot_id = (db.scalar(select(Lot.id).where(Lot.product_id == product.id,
                                             Lot.lot_code == data.lot)) if data.lot else None)
    warehouse, origin = find_spot(db, client, data.from_label)
    _, destination = find_spot(db, client, data.to_label)
    vehicle = vehicle_for(db, client, data.vehicle_id, warehouse)
    held = next((one for one in holdings(db, [origin.level.id]).get(origin.level.id, [])
                 if one.product_id == product.id and one.lot_id == lot_id), None)
    if held is None or held.quantity + _EPSILON < data.quantity:
        raise InvalidInputError(detail = MoveError.STOCK_NOT_HERE.value)
    reserved = open_reservations(db, [origin.level.id]).get(
        (origin.level.id, product.id, lot_id), 0)
    if held.quantity - reserved + _EPSILON < data.quantity:
        raise InvalidInputError(detail = MoveError.STOCK_RESERVED.value)
    item = Holding(product.id, lot_id, data.quantity)
    movement = _relocate(db, (origin, destination), item, (client, user))
    message = (f'{user} moved {data.quantity} of {data.sku} '
               f'from {origin.code} to {destination.code}.')
    logger.info(message)
    return MovesDone(items = [movement_out(db, movement, {origin.level.id: origin.code,
                                                          destination.level.id: destination.code})],
                     trips = trips(db, vehicle, [[item]]))


def _exchange(
    db: Session,
    ends: tuple[Spot, Spot],
    loads: tuple[list[Holding], list[Holding]],
    author: tuple[str, str]
) -> list[Movement]:
    '''
        Records what each of two locations holds going to the other.

        Args:
            db (Session): The database session.
            ends (tuple[Spot, Spot]): The two locations.
            loads (tuple[list[Holding], list[Holding]]): What each holds.
            author (tuple[str, str]): The client and who moves it.

        Raises:
            InvalidInputError: EXCEEDS_CAPACITY.
    '''
    first, second = ends
    made = []
    # Each side is measured as if the other's goods had already left it.
    for route, load in (((first, second), loads[0]), ((second, first), loads[1])):
        arrived = []
        for item in load:
            made.append(_relocate(db, route, item, author, arrived))
            arrived.append(item)
    return made


def swap(
    db: Session,
    client: str,
    data: SwapIn,
    user: str
) -> MovesDone:
    '''
        Exchanges what two locations hold, straight from one to the other;
        each has to fit where the other's was, or nothing moves.

        Args:
            db (Session): The database session.
            client (str): The company the token names.
            data (SwapIn): The two locations and, if chosen, the vehicle.
            user (str): Who moves it.

        Returns:
            MovesDone: Every movement made, and the trips with a vehicle.

        Raises:
            InvalidInputError: SAME_LOCATION, STOCK_RESERVED or EXCEEDS_CAPACITY.
            RegisterNotFoundError: LOCATION_NOT_FOUND or VEHICLE_NOT_FOUND.
    '''
    if data.first_label == data.second_label:
        raise InvalidInputError(detail = MoveError.SAME_LOCATION.value)
    warehouse, first = find_spot(db, client, data.first_label)
    _, second = find_spot(db, client, data.second_label)
    vehicle = vehicle_for(db, client, data.vehicle_id, warehouse)
    down = _free_items(db, first)
    up = _free_items(db, second)
    made = _exchange(db, (first, second), (down, up), (client, user))
    message = f'{user} swapped {first.code} and {second.code}: {len(made)} movement(s).'
    logger.info(message)
    codes = {spot.level.id: spot.code for spot in (first, second)}
    return MovesDone(items = [movement_out(db, one, codes) for one in made],
                     trips = trips(db, vehicle, [down, up]))


def movement_out(
    db: Session,
    movement: Movement,
    codes: dict[int, str]
) -> MovementOut:
    '''
        A movement as the API answers it.

        Args:
            db (Session): The database session.
            movement (Movement): The movement.
            codes (dict[int, str]): Per location id, its code.
    '''
    db.refresh(movement)
    return MovementOut(
        movement_id = movement.id, kind = movement.kind, sku = movement.product.sku,
        lot = movement.lot.lot_code if movement.lot else None, quantity = float(movement.quantity),
        base_unit = movement.product.base_unit,
        from_code = codes.get(movement.from_level_id) if movement.from_level_id else None,
        to_code = codes.get(movement.to_level_id) if movement.to_level_id else None,
        created_by = movement.created_by or '', created_at = movement.created_at)


def list_movements(
    db: Session,
    client: str,
    warehouse_id: int
) -> MovementsResponse:
    '''
        The kárdex of a warehouse: every movement into, out of or within it,
        archived ones included (from before it last went back to being
        built), the latest first.

        Args:
            db (Session): The database session.
            client (str): The company the token names.
            warehouse_id (int): The warehouse.

        Returns:
            MovementsResponse: Each movement with its codes.
    '''
    warehouse = find_warehouse(db, client, warehouse_id)
    codes = {spot.level.id: spot.code for spot in spots_of(db, client, [warehouse])}
    rows = db.scalars(select(Movement).where(
        Movement.client == client,
        or_(Movement.from_level_id.in_(codes), Movement.to_level_id.in_(codes))
    ).order_by(Movement.id.desc())).all()
    archived = db.scalars(select(ArchivedMovement).where(
        ArchivedMovement.warehouse_id == warehouse.id).order_by(ArchivedMovement.id.desc())).all()
    return MovementsResponse(items = [movement_out(db, row, codes) for row in rows]
                             + [_archived_out(row) for row in archived])


def _archived_out(row: ArchivedMovement) -> MovementOut:
    '''
        An archived movement as the API answers it, with the codes it kept.

        Args:
            row (ArchivedMovement): The archived movement.
    '''
    return MovementOut(
        movement_id = row.id, kind = row.kind, sku = row.product.sku,
        lot = row.lot.lot_code if row.lot else None, quantity = float(row.quantity),
        base_unit = row.product.base_unit, from_code = row.from_code, to_code = row.to_code,
        created_by = row.created_by or '', created_at = row.moved_at)
