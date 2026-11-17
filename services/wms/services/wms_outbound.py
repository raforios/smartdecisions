'''
    Dispatch orders from VENDER and how the warehouse picks them.

    An order is accepted with the lines that can enter (Rafael, 13 and
    16-nov-2026): a line whose product is not in the catalog or whose
    presentation the product lacks is set aside with its reason. A product
    withdrawn from the catalog is still dispatched from what it left in
    stock. As soon as the order arrives,
    each line is set aside in the locations of its city that hold its
    product (its lot when VENDER names one), oldest expiry first and, at the
    same expiry, the location holding least, so it empties first; what is
    set aside no other order can count on. What cannot be set aside is an
    inventory break: the order carries it and VENDER reads it in the status.
    The warehouse picks product by product, like a shopping list; each pick
    is a movement out of the locations set aside.
'''
from collections import defaultdict

from sqlalchemy import select
from sqlalchemy.orm import Session

from core.exceptions import InvalidInputError, RegisterNotFoundError
from core.logger_config import custom_logger as logger
from core.utils import get_current_time_gmt
from models.wms_inbound import Lot, Product
from models.wms_outbound import OutboundLine, OutboundOrder, Reservation
from models.wms_stock import Movement
from schemas.wms_inbound import InboundError, LineRejected
from schemas.wms_outbound import (
    INVENTORY_BREAK,
    OutboundAccepted,
    OutboundError,
    OutboundIn,
    OutboundLineIn,
    OutboundLineStatus,
    OutboundStatus,
    OutboundStatusOut,
    PickIn
)
from schemas.wms_stock import MovementKind
from services.wms_inbound import check_request, still_rejected
from services.wms_stock import Spot, city_warehouses, code_order, holdings, spots_of

# Quantities come with three decimals: below this, nothing is left.
_EPSILON = 1e-6


def still_reserved(reservation: Reservation) -> float:
    '''
        What is still set aside: the reservation minus its picks, in base units.

        Args:
            reservation (Reservation): The reservation.
    '''
    picked = sum(float(one.quantity) for one in reservation.picks)
    return round(float(reservation.quantity) - picked, 3)


def factor_of(line: OutboundLine) -> float:
    '''
        How many base units one of the line's presentation holds; 1 when the
        product or presentation is unknown (nothing of it can be set aside).

        Args:
            line (OutboundLine): The line.
    '''
    return float(line.unit.factor) if line.unit else 1.0


def line_figures(line: OutboundLine) -> tuple[float, float, float]:
    '''
        What a line asked, what was picked and what fell short, in its
        presentation.

        Args:
            line (OutboundLine): The line.

        Returns:
            tuple[float, float, float]: Asked, picked, short.
    '''
    factor = factor_of(line)
    reserved = sum(float(one.quantity) for one in line.reservations) / factor
    picked = sum(float(pick.quantity) for one in line.reservations for pick in one.picks) / factor
    return (float(line.quantity), round(picked, 3),
            round(max(0.0, float(line.quantity) - reserved), 3))


def open_reservations(
    db: Session,
    level_ids: list[int]
) -> dict[tuple, float]:
    '''
        What is still set aside per location, product and lot, in base units.

        Args:
            db (Session): The database session.
            level_ids (list[int]): The locations.
    '''
    rows = db.execute(select(Reservation, OutboundLine.product_id).join(OutboundLine)
                      .where(Reservation.level_id.in_(level_ids))).all()
    taken: dict[tuple, float] = defaultdict(float)
    for reservation, product_id in rows:
        taken[(reservation.level_id, product_id, reservation.lot_id)] += still_reserved(reservation)
    return taken


def _candidates(
    db: Session,
    line: OutboundLine,
    spots: list[Spot]
) -> list[tuple[Spot, int | None, float]]:
    '''
        Where the line's product is free to set aside, oldest expiry first
        and, at the same expiry, the location holding least.

        Args:
            db (Session): The database session.
            line (OutboundLine): The line.
            spots (list[Spot]): The city's locations.

        Returns:
            list[tuple[Spot, int | None, float]]: Location, lot and free base units.
    '''
    by_level = {spot.level.id: spot for spot in spots}
    held = holdings(db, list(by_level))
    taken = open_reservations(db, list(by_level))
    lots = {lot.id: lot for lot in db.scalars(select(Lot).where(Lot.product_id == line.product_id))}
    wanted = next((lot.id for lot in lots.values() if lot.lot_code == line.lot_code), None)
    free = []
    for level_id, items in held.items():
        for one in items:
            if one.product_id != line.product_id or (line.lot_code and one.lot_id != wanted):
                continue
            available = one.quantity - taken[(level_id, one.product_id, one.lot_id)]
            if available > _EPSILON:
                free.append((by_level[level_id], one.lot_id, available))

    def order(candidate: tuple) -> tuple:
        lot = lots.get(candidate[1])
        expiry = lot.expiry_date if lot and lot.expiry_date else None
        return (expiry is None, expiry or '', candidate[2], code_order(candidate[0].code))

    return sorted(free, key = order)


def _set_aside(
    db: Session,
    line: OutboundLine,
    spots: list[Spot]
) -> float:
    '''
        Sets the line aside where its product is free; returns what fell short.

        Args:
            db (Session): The database session.
            line (OutboundLine): The line, with its product and presentation.
            spots (list[Spot]): The city's locations.

        Returns:
            float: What could not be set aside, in base units.
    '''
    remaining = float(line.quantity) * factor_of(line)
    for spot, lot_id, available in _candidates(db, line, spots):
        if remaining <= _EPSILON:
            break
        take = round(min(available, remaining), 3)
        line.reservations.append(Reservation(level_id = spot.level.id, lot_id = lot_id,
                                             quantity = take))
        remaining = round(remaining - take, 3)
    db.flush()
    return max(0.0, remaining)


def _line_reason(
    product: Product | None,
    item: OutboundLineIn
) -> InboundError | None:
    '''
        Why a line of an order cannot enter, if it cannot.

        Args:
            product (Product | None): Its product, when the catalog has it.
            item (OutboundLineIn): The line received.
    '''
    if product is None:
        return InboundError.PRODUCT_NOT_IN_CATALOG
    if item.unit not in {unit.unit for unit in product.units}:
        return InboundError.UNKNOWN_UNIT
    return None


def _sort_lines(
    db: Session,
    client: str,
    data: OutboundIn
) -> tuple[list[OutboundLine], list[LineRejected]]:
    '''
        The lines of an order that enter, with their product and
        presentation, and those set aside with their reason.

        Args:
            db (Session): The database session.
            client (str): The company the token names.
            data (OutboundIn): The order.
    '''
    products = {row.sku: row for row in db.scalars(select(Product).where(
        Product.client == client, Product.sku.in_({item.sku for item in data.lines})))}
    entering, rejected = [], []
    for number, item in enumerate(data.lines, start = 1):
        product = products.get(item.sku)
        reason = _line_reason(product, item)
        if reason is not None:
            rejected.append(LineRejected(line_number = number, sku = item.sku, reason = reason))
            continue
        entering.append(OutboundLine(
            line_number = number, sku = item.sku, unit_name = item.unit, lot_code = item.lot,
            quantity = item.quantity, product = product,
            unit = next(one for one in product.units if one.unit == item.unit)))
    return entering, rejected


def receive_outbound(
    db: Session,
    client: str,
    data: OutboundIn,
    idempotency_key: str | None,
    user: str
) -> OutboundAccepted:
    '''
        Accepts a dispatch order and sets each line aside at once.

        Args:
            db (Session): The database session.
            client (str): The company the token names.
            data (OutboundIn): The order.
            idempotency_key (str | None): The `Idempotency-Key` header.
            user (str): VENDER's technical user.

        Returns:
            OutboundAccepted: The order's id, its status, its lines and those
                set aside; REJECTED with no id when none entered.
    '''
    digest, sent = check_request(db, (client, OutboundOrder), data, idempotency_key)
    entering, rejected = _sort_lines(db, client, data)
    if sent is not None:
        return OutboundAccepted(order_id = str(sent.id), status = sent.status,
                                lines_received = len(sent.lines),
                                lines_rejected = still_rejected(sent, rejected))
    if not entering:
        return OutboundAccepted(order_id = None, status = OutboundStatus.REJECTED,
                                lines_received = 0, lines_rejected = rejected)
    order = OutboundOrder(
        client = client, city = data.city.strip(), order_number = data.order_number,
        document_date = data.document_date, delivery_date = data.delivery_date,
        customer_code = data.customer.code if data.customer else None,
        customer_name = data.customer.name if data.customer else None,
        route_code = data.route_code, truck_code = data.truck_code,
        idempotency_key = idempotency_key, request_hash = digest, received_by = user)
    db.add(order)
    spots = spots_of(db, client, city_warehouses(db, client, data.city))
    shortfall = 0.0
    for line in entering:
        order.lines.append(line)
        db.flush()
        shortfall += _set_aside(db, line, spots)
    if shortfall > _EPSILON:
        error_msg = (f'Inventory break on order {data.order_number} ({order.id}) of {client}: '
                     f'{shortfall} base unit(s) could not be set aside.')
        logger.warning(error_msg)
    message = (f'{user} sent order {data.order_number} ({order.id}) for {client} in '
               f'{data.city}; {len(rejected)} line(s) set aside.')
    logger.info(message)
    return OutboundAccepted(order_id = str(order.id), status = order.status,
                            lines_received = len(order.lines), lines_rejected = rejected)


def find_order(
    db: Session,
    client: str,
    order_id: int
) -> OutboundOrder:
    '''
        One of the client's orders.

        Args:
            db (Session): The database session.
            client (str): The company the token names.
            order_id (int): The order.

        Raises:
            RegisterNotFoundError: ORDER_NOT_FOUND, also for another client's.
    '''
    order = db.scalar(select(OutboundOrder).where(OutboundOrder.id == order_id,
                                                  OutboundOrder.client == client))
    if order is None:
        raise RegisterNotFoundError(detail = OutboundError.ORDER_NOT_FOUND.value)
    return order


def has_break(order: OutboundOrder) -> bool:
    '''
        Whether a line of the order fell short: an inventory break.

        Args:
            order (OutboundOrder): The order.
    '''
    return any(line_figures(line)[2] > _EPSILON for line in order.lines)


def order_status(
    db: Session,
    client: str,
    order_id: int
) -> OutboundStatusOut:
    '''
        Where an order stands, as VENDER reads it.

        Args:
            db (Session): The database session.
            client (str): The company the token names.
            order_id (int): The order.

        Returns:
            OutboundStatusOut: Its status, the reason when it fell short, its lines.
    '''
    order = find_order(db, client, order_id)
    lines = []
    for line in order.lines:
        asked, picked, short = line_figures(line)
        lines.append(OutboundLineStatus(sku = line.sku, lot = line.lot_code, unit = line.unit_name,
                                        quantity = asked, quantity_done = picked, shortage = short))
    return OutboundStatusOut(order_id = str(order.id), order_number = order.order_number,
                             status = order.status,
                             reason = INVENTORY_BREAK if has_break(order) else None,
                             completed_at = order.completed_at, lines = lines)


def pick(
    db: Session,
    client: str,
    order_id: int,
    data: PickIn,
    user: str
) -> OutboundStatusOut:
    '''
        Records a product of the order as taken out of the locations set
        aside for it, oldest expiry first.

        Args:
            db (Session): The database session.
            client (str): The company the token names.
            order_id (int): The order.
            data (PickIn): The line and, if less than all, how much.
            user (str): Who picks it.

        Returns:
            OutboundStatusOut: The order, completed (or short) once every line
                is picked.

        Raises:
            InvalidInputError: ORDER_CLOSED or PICK_EXCEEDS_RESERVED.
            RegisterNotFoundError: ORDER_LINE_NOT_FOUND.
    '''
    order = find_order(db, client, order_id)
    if order.status in (OutboundStatus.COMPLETED, OutboundStatus.SHORT):
        raise InvalidInputError(detail = OutboundError.ORDER_CLOSED.value)
    line = next((one for one in order.lines if one.line_number == data.line_number), None)
    if line is None:
        raise RegisterNotFoundError(detail = OutboundError.ORDER_LINE_NOT_FOUND.value)
    open_base = sum(still_reserved(one) for one in line.reservations)
    wanted = open_base if data.quantity is None else round(data.quantity * factor_of(line), 3)
    if wanted > open_base + _EPSILON:
        raise InvalidInputError(detail = OutboundError.PICK_EXCEEDS_RESERVED.value)
    for reservation in line.reservations:
        take = round(min(still_reserved(reservation), wanted), 3)
        if take <= _EPSILON:
            continue
        db.add(Movement(client = client, kind = MovementKind.PICK, product_id = line.product_id,
                        lot_id = reservation.lot_id, from_level_id = reservation.level_id,
                        quantity = take, reservation_id = reservation.id, created_by = user))
        wanted = round(wanted - take, 3)
    db.flush()
    db.expire(order)
    done = all(sum(still_reserved(one) for one in item.reservations) <= _EPSILON
               for item in order.lines)
    if done:
        order.status = OutboundStatus.SHORT if has_break(order) else OutboundStatus.COMPLETED
        order.completed_at = get_current_time_gmt()
    else:
        order.status = OutboundStatus.IN_PROGRESS
    db.flush()
    message = f'{user} picked line {line.line_number} of order {order.id}: {order.status.value}.'
    logger.info(message)
    return order_status(db, client, order.id)
