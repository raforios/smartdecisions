'''
    Dispatch orders from VENDER and how the warehouse picks them.

    An order is of one supplier out of one warehouse, never one whose VENDER
    warehouse is not for sale: that one, like one for no warehouse or no
    supplier, is refused whole, an answer with its reason and never an HTTP
    error. It is accepted with the lines that can enter:
    a line whose product is not in the catalog or is another supplier's, that
    brings no quantity, or whose expiry is not its lot's is set aside with
    its reason. A product withdrawn from the catalog is still dispatched from
    what it left in stock. As soon as the order arrives, each line is set
    aside in the warehouse's locations: the lot VENDER names first and, when
    it is short, the others, with no inventory break while there is stock to
    serve and VENDER told which other lot; oldest expiry first and, at the
    same expiry, the location holding least, so it empties first; what is set
    aside no other order can count on. What cannot be set aside yet waits:
    an order may arrive while its stock is still being received, so whatever
    is placed in the warehouse later is set aside for the open orders waiting
    for it, the oldest first, and so is whatever the warehouse picks. An order
    is an inventory break only once it closes short, and VENDER reads it in
    the status.
    The warehouse picks product by product, like a shopping list; each pick
    is a movement out of the locations set aside or, when the warehouse
    takes it elsewhere, out of another location that holds it free, where
    it is set aside instead.
'''
from collections import defaultdict

from sqlalchemy import select
from sqlalchemy.orm import Session

from core.exceptions import InvalidInputError, RegisterNotFoundError
from core.logger_config import custom_logger as logger
from core.utils import get_current_time_gmt
from models.wms import Warehouse
from models.wms_inbound import InboundLine, InboundRequest, Lot, Supplier
from models.wms_outbound import OutboundLine, OutboundOrder, Reservation
from models.wms_stock import Movement
from schemas.wms_inbound import InboundError, InboundStatus, LineRejected
from schemas.wms_outbound import (
    INVENTORY_BREAK,
    OutboundAccepted,
    OutboundError,
    OutboundIn,
    OutboundLineStatus,
    OutboundStatus,
    OutboundStatusOut,
    LotPart,
    PickIn
)
from schemas.wms_stock import MovementKind
from services.wms import code_order
from services.wms_inbound import (
    check_document,
    clean_key,
    line_reason,
    placed_of,
    products_of,
    still_rejected,
    units_of,
    warehouse_code_of
)
from services.wms_stock import Spot, holdings, spots_of

# Quantities come with three decimals: below this, nothing is left.
_EPSILON = 1e-6


def still_reserved(reservation: Reservation) -> float:
    '''
        What is still set aside: the reservation minus its picks, in units.

        Args:
            reservation (Reservation): The reservation.
    '''
    picked = sum(float(one.quantity) for one in reservation.picks)
    return round(float(reservation.quantity) - picked, 3)


def line_figures(line: OutboundLine) -> tuple[float, float, float]:
    '''
        What a line asked, what was picked and what fell short, in units.

        Args:
            line (OutboundLine): The line.

        Returns:
            tuple[float, float, float]: Asked, picked, short.
    '''
    asked = units_of(line)
    reserved = sum(float(one.quantity) for one in line.reservations)
    picked = sum(float(pick.quantity) for one in line.reservations for pick in one.picks)
    return asked, round(picked, 3), round(max(0.0, asked - reserved), 3)


def other_lots(line: OutboundLine) -> list[LotPart]:
    '''
        What was set aside for a line of lots other than the one it asked for.

        Args:
            line (OutboundLine): The line.
    '''
    if not line.lot_code:
        return []
    parts: dict[int | None, LotPart] = {}
    for one in line.reservations:
        if one.lot is not None and one.lot.lot_code == line.lot_code:
            continue
        part = parts.setdefault(one.lot_id, LotPart(
            lot = one.lot.lot_code if one.lot else None,
            expiry_date = one.lot.expiry_date if one.lot else None, quantity = 0))
        part.quantity = round(part.quantity + float(one.quantity), 3)
    return list(parts.values())


def open_reservations(
    db: Session,
    level_ids: list[int]
) -> dict[tuple, float]:
    '''
        What is still set aside per location, product and lot, in units.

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
        Where the line's product is free to set aside: the lot it asks for
        first, then oldest expiry first and, at the same expiry, the location
        holding least.

        Args:
            db (Session): The database session.
            line (OutboundLine): The line.
            spots (list[Spot]): The warehouse's locations.

        Returns:
            list[tuple[Spot, int | None, float]]: Location, lot and free units.
    '''
    by_level = {spot.level.id: spot for spot in spots}
    held = holdings(db, list(by_level))
    taken = open_reservations(db, list(by_level))
    lots = {lot.id: lot for lot in db.scalars(select(Lot).where(Lot.product_id == line.product_id))}
    wanted = next((lot.id for lot in lots.values() if lot.lot_code == line.lot_code), None)
    free = []
    for level_id, items in held.items():
        for one in items:
            if one.product_id != line.product_id:
                continue
            available = one.quantity - taken[(level_id, one.product_id, one.lot_id)]
            if available > _EPSILON:
                free.append((by_level[level_id], one.lot_id, available))

    def order(candidate: tuple) -> tuple:
        lot = lots.get(candidate[1])
        expiry = lot.expiry_date if lot and lot.expiry_date else None
        other = bool(line.lot_code) and candidate[1] != wanted
        return (other, expiry is None, expiry or '', candidate[2], code_order(candidate[0].code))

    return sorted(free, key = order)


def _set_aside(
    db: Session,
    line: OutboundLine,
    spots: list[Spot]
) -> float:
    '''
        Sets aside what the line still waits for where its product is free;
        returns what is left waiting.

        Args:
            db (Session): The database session.
            line (OutboundLine): The line, with its product.
            spots (list[Spot]): The warehouse's locations.

        Returns:
            float: What is left waiting, in units.
    '''
    remaining = round(units_of(line) - sum(float(one.quantity) for one in line.reservations), 3)
    for spot, lot_id, available in _candidates(db, line, spots):
        if remaining <= _EPSILON:
            break
        take = round(min(available, remaining), 3)
        line.reservations.append(Reservation(level_id = spot.level.id, lot_id = lot_id,
                                             quantity = take))
        remaining = round(remaining - take, 3)
    db.flush()
    return max(0.0, remaining)


def _sort_lines(
    db: Session,
    client: str,
    data: OutboundIn,
    supplier: Supplier
) -> tuple[list[OutboundLine], list[LineRejected]]:
    '''
        The lines of an order that enter, with their product, and those set
        aside with their reason.

        Args:
            db (Session): The database session.
            client (str): The company the token names.
            data (OutboundIn): The order.
            supplier (Supplier): Its supplier.
    '''
    products = products_of(db, client, data)
    entering, rejected = [], []
    for number, item in enumerate(data.items, start = 1):
        product = products.get(item.sku)
        reason = line_reason(db, product, supplier, item)
        if reason is not None:
            rejected.append(LineRejected(line_number = number, code = item.sku, reason = reason))
            continue
        entering.append(OutboundLine(line_number = number, product = product,
                                     lot_code = item.lot, units = item.units,
                                     packages = item.packages))
    return entering, rejected


def _not_for_sale(
    warehouse: Warehouse,
    client: str
) -> InboundError | None:
    '''
        Why an order cannot come out of a warehouse VENDER keeps not for sale
        (prizes, exchanges, expired…): its stock only moves inside the WMS.

        Args:
            warehouse (Warehouse): The warehouse, matched to VENDER's.
            client (str): The company the token names.

        Returns:
            InboundError | None: WAREHOUSE_NOT_FOR_SALE, or None when it is for sale.
    '''
    if warehouse.vender_warehouse.sale:
        return None
    error_msg = f'Order of {client} out of warehouse {warehouse.code} refused: it is not for sale.'
    logger.warning(error_msg)
    return InboundError.WAREHOUSE_NOT_FOR_SALE


def _set_aside_all(
    db: Session,
    order: OutboundOrder,
    entering: list[OutboundLine],
    spots: list[Spot]
) -> None:
    '''
        Adds the lines to the order and sets each aside; what is not in stock
        yet waits for it, logged.

        Args:
            db (Session): The database session.
            order (OutboundOrder): The order, just recorded.
            entering (list[OutboundLine]): Its lines.
            spots (list[Spot]): The warehouse's locations.
    '''
    shortfall = 0.0
    for line in entering:
        order.lines.append(line)
        db.flush()
        shortfall += _set_aside(db, line, spots)
    if shortfall > _EPSILON:
        message = (f'Order {order.id} of {order.client} waits for {shortfall} unit(s) '
                   'not in stock yet.')
        logger.info(message)


def fill_pending(
    db: Session,
    client: str,
    warehouse: Warehouse,
    product_ids: list[int]
) -> None:
    '''
        Sets aside what the open orders of a warehouse still wait for of
        some products, the oldest order first.

        Args:
            db (Session): The database session.
            client (str): The company the token names.
            warehouse (Warehouse): The warehouse the stock is in.
            product_ids (list[int]): The products whose stock it has now.
    '''
    lines = db.scalars(
        select(OutboundLine).join(OutboundOrder)
        .where(OutboundOrder.client == client, OutboundOrder.warehouse_id == warehouse.id,
               OutboundOrder.status.in_((OutboundStatus.RECEIVED, OutboundStatus.IN_PROGRESS)),
               OutboundLine.product_id.in_(product_ids))
        .order_by(OutboundOrder.received_at, OutboundOrder.id, OutboundLine.line_number)).all()
    waiting = [line for line in lines if line_figures(line)[2] > _EPSILON]
    if not waiting:
        return
    spots = spots_of(db, client, [warehouse])
    for line in waiting:
        _set_aside(db, line, spots)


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
            idempotency_key (str | None): The `Idempotency-Key` header, optional.
            user (str): VENDER's technical user.

        Returns:
            OutboundAccepted: The order's id, its status, its lines and those
                set aside; REJECTED with no id when none entered, or with the
                reason when it was refused whole.
    '''
    check = check_document(db, (client, OutboundOrder), data, idempotency_key)
    refused = check.refused or _not_for_sale(check.warehouse, client)
    if refused is not None:
        return OutboundAccepted(order_id = None, status = OutboundStatus.REJECTED,
                                lines_received = 0, lines_rejected = [], reason = refused)
    warehouse, supplier, sent = check.warehouse, check.supplier, check.sent
    entering, rejected = _sort_lines(db, client, data, supplier)
    if sent is not None:
        return OutboundAccepted(order_id = str(sent.id), status = sent.status,
                                lines_received = len(sent.lines),
                                lines_rejected = still_rejected(sent, rejected))
    if not entering:
        return OutboundAccepted(order_id = None, status = OutboundStatus.REJECTED,
                                lines_received = 0, lines_rejected = rejected)
    order = OutboundOrder(
        client = client, warehouse_id = warehouse.id, supplier_id = supplier.id,
        document_date = data.document_date, description = data.description,
        delivery_date = data.delivery_date,
        customer_code = data.customer.code if data.customer else None,
        customer_name = data.customer.name if data.customer else None,
        route_code = data.route_code, truck_code = data.truck_code,
        idempotency_key = clean_key(idempotency_key), request_hash = check.digest,
        received_by = user)
    db.add(order)
    _set_aside_all(db, order, entering, spots_of(db, client, [warehouse]))
    message = (f'{user} sent order {order.id} of {supplier.code} from warehouse '
               f'{warehouse.code} for {client}; {len(rejected)} line(s) set aside.')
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


def _on_the_way(
    db: Session,
    order: OutboundOrder
) -> set[int]:
    '''
        The order's products an open receipt of its warehouse still has to
        place: the order waits for them instead of closing short.

        Args:
            db (Session): The database session.
            order (OutboundOrder): The order.
    '''
    lines = db.scalars(
        select(InboundLine).join(InboundRequest)
        .where(InboundRequest.client == order.client,
               InboundRequest.warehouse_id == order.warehouse_id,
               InboundRequest.status.in_((InboundStatus.RECEIVED, InboundStatus.IN_PROGRESS)),
               InboundLine.product_id.in_([line.product_id for line in order.lines]))).all()
    return {line.product_id for line in lines if units_of(line) - placed_of(line) > _EPSILON}


def has_break(order: OutboundOrder) -> bool:
    '''
        Whether the order closed short: an inventory break.

        Args:
            order (OutboundOrder): The order.
    '''
    return order.status == OutboundStatus.SHORT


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
        lines.append(OutboundLineStatus(
            sku = line.product.sku, name = line.product.name, lot = line.lot_code,
            units = float(line.units), packages = float(line.packages), quantity = asked,
            quantity_done = picked, shortage = short, other_lots = other_lots(line)))
    return OutboundStatusOut(order_id = str(order.id), supplier = order.supplier.code,
                             warehouse_code = warehouse_code_of(order.warehouse),
                             status = order.status,
                             reason = INVENTORY_BREAK if has_break(order) else None,
                             completed_at = order.completed_at, lines = lines)


def _location(
    db: Session,
    client: str,
    order: OutboundOrder,
    name: str
) -> Spot:
    '''
        A location of the order's warehouse, by its label or its code.

        Args:
            db (Session): The database session.
            client (str): The company the token names.
            order (OutboundOrder): The order.
            name (str): The label or the code, as the warehouse gave it.

        Returns:
            Spot: The location.

        Raises:
            RegisterNotFoundError: LOCATION_NOT_FOUND.
    '''
    wanted = name.strip()
    spot = next((one for one in spots_of(db, client, [order.warehouse])
                 if one.level.label_id == wanted or one.code == wanted.upper()), None)
    if spot is None:
        raise RegisterNotFoundError(detail = OutboundError.LOCATION_NOT_FOUND.value)
    return spot


def _release(
    line: OutboundLine,
    quantity: float,
    kept_level_id: int
) -> None:
    '''
        Frees what a line had set aside in its other locations, the last set
        aside first; a reservation left with nothing, and never picked, goes.

        Args:
            line (OutboundLine): The line.
            quantity (float): How much to free, in units.
            kept_level_id (int): The location it is not freed from.
    '''
    for reservation in reversed(list(line.reservations)):
        if quantity <= _EPSILON:
            break
        take = round(min(still_reserved(reservation), quantity), 3)
        if reservation.level_id == kept_level_id or take <= _EPSILON:
            continue
        reservation.quantity = round(float(reservation.quantity) - take, 3)
        quantity = round(quantity - take, 3)
        if reservation.quantity <= _EPSILON:
            line.reservations.remove(reservation)


def _move_here(
    db: Session,
    line: OutboundLine,
    spot: Spot,
    quantity: float
) -> None:
    '''
        Sets aside in a location what the line takes from it beyond what it
        already had set aside there, freed from its other locations: the
        line keeps what it had set aside in all.

        Args:
            db (Session): The database session.
            line (OutboundLine): The line.
            spot (Spot): The location the warehouse takes it from.
            quantity (float): What it takes there, in units.

        Raises:
            InvalidInputError: LOCATION_LACKS_PRODUCT, when the location does
                not hold that much of the product free.
    '''
    here = sum(still_reserved(one) for one in line.reservations if one.level_id == spot.level.id)
    missing = round(quantity - here, 3)
    if missing <= _EPSILON:
        return
    free = _candidates(db, line, [spot])
    if sum(available for _, _, available in free) + _EPSILON < missing:
        raise InvalidInputError(detail = OutboundError.LOCATION_LACKS_PRODUCT.value)
    _release(line, missing, spot.level.id)
    for _, lot_id, available in free:
        if missing <= _EPSILON:
            break
        take = round(min(available, missing), 3)
        line.reservations.append(Reservation(level_id = spot.level.id, lot_id = lot_id,
                                             quantity = take))
        missing = round(missing - take, 3)
    db.flush()


def _advance(
    db: Session,
    order: OutboundOrder
) -> None:
    '''
        Where an order stands after a pick: in progress while something set
        aside is left to pick or a receipt still brings what it waits for;
        otherwise completed, or short with what it still waits for.

        Args:
            db (Session): The database session.
            order (OutboundOrder): The order, just picked.
    '''
    left = any(sum(still_reserved(one) for one in item.reservations) > _EPSILON
               for item in order.lines)
    waiting = {item.product_id for item in order.lines if line_figures(item)[2] > _EPSILON}
    if left or waiting & _on_the_way(db, order):
        order.status = OutboundStatus.IN_PROGRESS
    else:
        order.status = OutboundStatus.SHORT if waiting else OutboundStatus.COMPLETED
        order.completed_at = get_current_time_gmt()
    db.flush()


def pick(
    db: Session,
    client: str,
    order_id: int,
    data: PickIn,
    user: str
) -> OutboundStatusOut:
    '''
        Records a product of the order as taken out of the locations set
        aside for it, oldest expiry first, or out of the location the
        warehouse names: what it takes there is set aside there first.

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
            InvalidInputError: ORDER_CLOSED, PICK_EXCEEDS_RESERVED or
                LOCATION_LACKS_PRODUCT.
            RegisterNotFoundError: ORDER_LINE_NOT_FOUND or LOCATION_NOT_FOUND.
    '''
    order = find_order(db, client, order_id)
    if order.status in (OutboundStatus.COMPLETED, OutboundStatus.SHORT):
        raise InvalidInputError(detail = OutboundError.ORDER_CLOSED.value)
    line = next((one for one in order.lines if one.line_number == data.line_number), None)
    if line is None:
        raise RegisterNotFoundError(detail = OutboundError.ORDER_LINE_NOT_FOUND.value)
    fill_pending(db, client, order.warehouse, [item.product_id for item in order.lines])
    open_base = sum(still_reserved(one) for one in line.reservations)
    wanted = open_base if data.quantity is None else round(data.quantity, 3)
    if wanted > open_base + _EPSILON:
        raise InvalidInputError(detail = OutboundError.PICK_EXCEEDS_RESERVED.value)
    reservations = line.reservations
    if data.from_location:
        spot = _location(db, client, order, data.from_location)
        _move_here(db, line, spot, wanted)
        reservations = [one for one in line.reservations if one.level_id == spot.level.id]
    for reservation in reservations:
        take = round(min(still_reserved(reservation), wanted), 3)
        if take <= _EPSILON:
            continue
        db.add(Movement(client = client, kind = MovementKind.PICK, product_id = line.product_id,
                        lot_id = reservation.lot_id, from_level_id = reservation.level_id,
                        quantity = take, reservation_id = reservation.id, created_by = user))
        wanted = round(wanted - take, 3)
    db.flush()
    db.expire(order)
    _advance(db, order)
    message = f'{user} picked line {line.line_number} of order {order.id}: {order.status.value}.'
    logger.info(message)
    return order_status(db, client, order.id)
