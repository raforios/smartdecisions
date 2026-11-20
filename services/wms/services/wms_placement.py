'''
    Placing what was received, by itself: a receipt is placed as soon as the
    warehouse of the layout matched to VENDER's warehouse is in use, and
    until then it waits for it. Each line goes first where the same product
    and lot already are, then where the same product is, then to the free
    location nearest to it (for a product not yet stored, an empty location
    before one another product fills, then by code), as much as fits in
    each. What finds no room waits until the warehouse adds locations, and
    the receipt stays in progress. Each placement is a movement, and what is
    placed is taken out for the open orders waiting for it. A warehouse put
    in use, or given more room, runs what waits for it in one go, the oldest
    first: receipts, then orders.
'''
import math

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from core.exceptions import InvalidInputError
from core.logger_config import custom_logger as logger
from core.utils import get_current_time_gmt
from models.wms import Warehouse
from models.wms_inbound import InboundLine, InboundRequest
from models.wms_outbound import OutboundOrder
from models.wms_stock import Movement
from schemas.wms import WarehouseStatus, WmsError
from schemas.wms_inbound import InboundAccepted, InboundIn, InboundStatus
from schemas.wms_outbound import OutboundStatus
from schemas.wms_stock import MovementKind, WaitingRun
from services.wms import code_order, find_warehouse
from services.wms_inbound import find_request, placed_of, receive_inbound, units_of
from services.wms_outbound import fill_pending, line_figures, run_order
from services.wms_stock import Spot, fits, holdings, products_by_id, spots_of, unit_of
from services.wms_vender import ready_warehouse

# Below this a line is placed whole: quantities come with three decimals.
_EPSILON = 1e-6
# Where a receipt still has something to place.
_OPEN = (InboundStatus.RECEIVED, InboundStatus.IN_PROGRESS)


def _pending(line: InboundLine) -> float:
    '''
        What is still to place of a line, in units.

        Args:
            line (InboundLine): The line.
    '''
    return round(units_of(line) - placed_of(line), 3)


def _centre(spot: Spot) -> tuple[float, float]:
    '''
        The middle of a location's element on its warehouse's plan.

        Args:
            spot (Spot): The location.
    '''
    element = spot.element
    return (float(element.pos_x_m) + float(element.width_m) / 2,
            float(element.pos_y_m) + float(element.length_m) / 2)


def _holders_first(
    spots: list[Spot],
    held: dict,
    line: InboundLine
) -> list[Spot]:
    '''
        The locations that already hold the product first (its lot first),
        then the rest by how near they are to it; at the same distance (and
        always for a product not yet stored) the empty ones before those
        another product fills, then by code.

        Args:
            spots (list[Spot]): Every location.
            held (dict): What each location holds.
            line (InboundLine): The line.
    '''
    holders = [_centre(spot) for spot in spots
               if any(one.product_id == line.product_id for one in held.get(spot.level.id, []))]

    def rank(spot: Spot) -> tuple:
        items = held.get(spot.level.id, [])
        same_lot = any(one.product_id == line.product_id and one.lot_id == line.lot_id
                       for one in items)
        same_product = any(one.product_id == line.product_id for one in items)
        beside = min((math.dist(_centre(spot), where) for where in holders), default = 0)
        # Without the product nearby, an empty location before one another product fills.
        taken_by_others = bool(items) and not same_product
        return (not same_lot, not same_product, beside, taken_by_others, code_order(spot.code))

    return sorted(spots, key = rank)


def _place_line(
    db: Session,
    line: InboundLine,
    spots: list[Spot],
    author: tuple[str, str]
) -> float:
    '''
        Places what is pending of a line, location by location in the
        order of `_holders_first`, as much as fits in each.

        Args:
            db (Session): The database session.
            line (InboundLine): The line, with its product.
            spots (list[Spot]): The warehouse's locations.
            author (tuple[str, str]): The company the token names and who runs it.

        Returns:
            float: What was placed, in units.
    '''
    client, user = author
    pending = _pending(line)
    held = holdings(db, [spot.level.id for spot in spots])
    products = products_by_id(db, {line.product_id} | {
        one.product_id for items in held.values() for one in items})
    for spot in _holders_first(spots, held, line):
        if pending <= _EPSILON:
            break
        take = min(fits(spot, unit_of(line.product), held.get(spot.level.id, []), products),
                   pending)
        if take <= _EPSILON:
            continue
        db.add(Movement(client = client, kind = MovementKind.PUTAWAY, product_id = line.product_id,
                        lot_id = line.lot_id, to_level_id = spot.level.id,
                        quantity = round(take, 3), inbound_line_id = line.id,
                        created_by = user))
        pending = round(pending - take, 3)
    db.flush()
    placed = round(_pending(line) - pending, 3)
    db.expire(line)
    return placed


def put_away(
    db: Session,
    request: InboundRequest,
    warehouse: Warehouse,
    user: str
) -> float:
    '''
        Places a receipt in the warehouse it runs in, line by line, and
        takes out what the open orders waited for of its products.

        Args:
            db (Session): The database session.
            request (InboundRequest): The receipt, still open.
            warehouse (Warehouse): The warehouse in use matched to VENDER's.
            user (str): Who runs it.

        Returns:
            float: What was placed, in units.
    '''
    request.warehouse = warehouse
    spots = spots_of(db, request.client, [warehouse])
    placed = sum(_place_line(db, line, spots, (request.client, user))
                 for line in request.lines if _pending(line) > _EPSILON)
    done = all(_pending(line) <= _EPSILON for line in request.lines)
    request.status = InboundStatus.COMPLETED if done else InboundStatus.IN_PROGRESS
    request.completed_at = get_current_time_gmt() if done else None
    db.flush()
    fill_pending(db, warehouse, [line.product_id for line in request.lines], user)
    message = (f'Receipt {request.id} of {request.client} placed in warehouse {warehouse.code}: '
               f'{round(placed, 3)} unit(s), {request.status.value}.')
    logger.info(message)
    return placed


def receive_receipt(
    db: Session,
    client: str,
    data: InboundIn,
    idempotency_key: str | None,
    user: str
) -> InboundAccepted:
    '''
        Accepts a receipt from VENDER and places it at once when its
        warehouse is in use.

        Args:
            db (Session): The database session.
            client (str): The company the token names.
            data (InboundIn): The receipt.
            idempotency_key (str | None): The `Idempotency-Key` header, optional.
            user (str): VENDER's technical user.

        Returns:
            InboundAccepted: As `receive_inbound`, with the status once placed.
    '''
    accepted = receive_inbound(db, client, data, idempotency_key, user)
    if accepted.request_id is None:
        return accepted
    request = find_request(db, client, int(accepted.request_id))
    warehouse = ready_warehouse(db, request.vender_warehouse)
    if (request.status in _OPEN and warehouse is not None
            and request.warehouse_id in (None, warehouse.id)):
        put_away(db, request, warehouse, user)
    return accepted.model_copy(update = {'status': request.status})


def run_waiting(
    db: Session,
    client: str,
    warehouse_id: int,
    user: str
) -> WaitingRun:
    '''
        Runs what waits for a warehouse in use: its receipts still open,
        then the orders that waited for it, the oldest first, and closes
        the orders left with nothing to wait for.

        Args:
            db (Session): The database session.
            client (str): The company the token names.
            warehouse_id (int): The warehouse.
            user (str): Who runs it.

        Returns:
            WaitingRun: How many receipts and orders ran, and the receipts
                still waiting for room.

        Raises:
            RegisterNotFoundError: WAREHOUSE_NOT_FOUND.
            InvalidInputError: WAREHOUSE_NOT_IN_USE.
    '''
    warehouse = find_warehouse(db, client, warehouse_id)
    if warehouse.status is not WarehouseStatus.IN_USE or warehouse.vender_warehouse_id is None:
        raise InvalidInputError(detail = WmsError.WAREHOUSE_NOT_IN_USE.value)
    receipts = db.scalars(select(InboundRequest).where(
        InboundRequest.client == client,
        InboundRequest.vender_warehouse_id == warehouse.vender_warehouse_id,
        InboundRequest.status.in_(_OPEN),
        or_(InboundRequest.warehouse_id.is_(None), InboundRequest.warehouse_id == warehouse.id))
        .order_by(InboundRequest.received_at, InboundRequest.id)).all()
    placed = sum(put_away(db, request, warehouse, user) > _EPSILON for request in receipts)
    orders = db.scalars(select(OutboundOrder).where(
        OutboundOrder.client == client,
        OutboundOrder.vender_warehouse_id == warehouse.vender_warehouse_id,
        OutboundOrder.status == OutboundStatus.RECEIVED)
        .order_by(OutboundOrder.received_at, OutboundOrder.id)).all()
    for order in orders:
        run_order(db, order, warehouse, user)
    taken = sum(any(line_figures(line)[1] > _EPSILON for line in order.lines) for order in orders)
    taken += fill_pending(db, warehouse, None, user)
    waiting_room = sum(request.status is InboundStatus.IN_PROGRESS for request in receipts)
    message = (f'{user} ran what waited for warehouse {warehouse.code}: {placed} receipt(s), '
               f'{taken} order(s), {waiting_room} waiting for room.')
    logger.info(message)
    return WaitingRun(warehouse_id = warehouse.id, receipts = placed, orders = taken,
                      waiting_room = waiting_room)
