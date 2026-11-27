'''
    Dispatch orders from VENDER and the guide the warehouse takes them out
    with.

    An order is of one supplier out of one of VENDER's warehouses, never one
    VENDER keeps not for sale: that one, like one for a warehouse or a
    supplier VENDER never sent, is refused whole, an answer with its reason
    and never an HTTP error. It is accepted with the lines that can enter:
    a line whose product is not in the catalog or is another supplier's, that
    brings no quantity, or whose expiry is not its lot's is set aside with
    its reason. A product withdrawn from the catalog is still dispatched from
    what it left in stock. VENDER already moved the stock when it sends the
    order, so the order is taken out by itself as soon as the warehouse of
    the layout matched to VENDER's is in use; until then it waits for it.
    Each line comes out of the lot VENDER names first and, when it is short,
    of the others, oldest expiry first and, at the same expiry, of the
    location holding least, so it empties first. Each part is a movement out
    of its location, and together they are the guide the warehouse follows
    to take the order out; nobody confirms it. What is not in stock yet waits
    while a receipt into the same VENDER warehouse still brings it: whatever
    is placed later is taken out for the orders waiting for it, the oldest
    first. While a warehouse's initial load is walked, what is not placed
    yet is taken out of what is still to place, with no location, so the
    balance matches VENDER's. An order with nothing left to wait for
    closes, completed or short; short is an inventory break, and VENDER
    reads it in the status.
    An order resent under VENDER's id is never applied, since it was taken
    out as it arrived: with nothing different it is a duplicate, and with
    other quantities it is refused and kept as an inconsistency; with
    another warehouse, supplier or product it is another document, refused
    as wrong.
'''
from sqlalchemy import select
from sqlalchemy.orm import Session

from core.exceptions import RegisterNotFoundError
from core.logger_config import custom_logger as logger
from core.utils import get_current_time_gmt
from models.wms import VenderWarehouse, Warehouse
from models.wms_inbound import InboundLine, InboundRequest, Lot, Supplier
from models.wms_outbound import OutboundLine, OutboundOrder, Reservation
from models.wms_stock import Movement
from schemas.wms_inbound import DocumentMark, InboundError, InboundStatus, LineRejected
from schemas.wms_outbound import (
    INVENTORY_BREAK,
    OutboundAccepted,
    OutboundError,
    OutboundBody,
    OutboundIn,
    OutboundLineStatus,
    OutboundStatus,
    OutboundStatusOut,
    LotPart
)
from schemas.wms_stock import MovementKind
from services.wms import code_order
from services.wms_discrepancies import another_document, differences, find_sent
from services.wms_discrepancies import record_discrepancy, totals
from services.wms_inbound import DocumentCheck, check_document, consumed_of, line_reason
from services.wms_inbound import products_of, units_of
from services.wms_initial_load import load_lines, to_place_of
from services.wms_stock import Spot, holdings, spots_of
from services.wms_vender import ready_warehouse

# Quantities come with three decimals: below this, nothing is left.
_EPSILON = 1e-6


def line_figures(line: OutboundLine) -> tuple[float, float, float]:
    '''
        What a line asked, what was taken out and what is still short, in units.

        Args:
            line (OutboundLine): The line.

        Returns:
            tuple[float, float, float]: Asked, taken out, short.
    '''
    asked = units_of(line)
    taken = round(sum(float(one.quantity) for one in line.reservations), 3)
    return asked, taken, round(max(0.0, asked - taken), 3)


def other_lots(line: OutboundLine) -> list[LotPart]:
    '''
        What was taken out for a line of lots other than the one it asked for.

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


def _candidates(
    db: Session,
    line: OutboundLine,
    spots: list[Spot]
) -> list[tuple[Spot, int | None, float]]:
    '''
        Where the line's product is: the lot it asks for first, then oldest
        expiry first and, at the same expiry, the location holding least.

        Args:
            db (Session): The database session.
            line (OutboundLine): The line.
            spots (list[Spot]): The warehouse's locations.

        Returns:
            list[tuple[Spot, int | None, float]]: Location, lot and units.
    '''
    by_level = {spot.level.id: spot for spot in spots}
    held = holdings(db, list(by_level))
    lots = {lot.id: lot for lot in db.scalars(select(Lot).where(Lot.product_id == line.product_id))}
    wanted = next((lot.id for lot in lots.values() if lot.lot_code == line.lot_code), None)
    found = [(by_level[level_id], one.lot_id, one.quantity)
             for level_id, items in held.items() for one in items
             if one.product_id == line.product_id and one.quantity > _EPSILON]

    def order(candidate: tuple) -> tuple:
        lot = lots.get(candidate[1])
        expiry = lot.expiry_date if lot and lot.expiry_date else None
        other = bool(line.lot_code) and candidate[1] != wanted
        return (other, expiry is None, expiry or '', candidate[2], code_order(candidate[0].code))

    return sorted(found, key = order)


def _to_place(
    db: Session,
    line: OutboundLine
) -> list[InboundLine]:
    '''
        The lines of the initial load of the order's VENDER warehouse that
        still have the line's product to place: the lot it asks for first,
        then oldest expiry first.

        Args:
            db (Session): The database session.
            line (OutboundLine): The order's line.
    '''
    order = db.get(OutboundOrder, line.order_id)
    sources = [one for one in load_lines(db, order.client, order.vender_warehouse_id)
               if one.product_id == line.product_id and to_place_of(one) > _EPSILON]

    def rank(source: InboundLine) -> tuple:
        expiry = source.lot.expiry_date if source.lot else None
        other = bool(line.lot_code) and (source.lot is None or source.lot.lot_code != line.lot_code)
        return (other, expiry is None, expiry or '')

    return sorted(sources, key = rank)


def _take(
    db: Session,
    line: OutboundLine,
    spots: list[Spot],
    author: tuple[str, str]
) -> None:
    '''
        Takes out what the line still waits for where its product is: each
        part a movement out of its location; then, while the warehouse's
        initial load is walked, from what is still to place, with no
        location.

        Args:
            db (Session): The database session.
            line (OutboundLine): The line, with its product.
            spots (list[Spot]): The warehouse's locations.
            author (tuple[str, str]): The company the token names and who runs it.
    '''
    client, user = author
    remaining = line_figures(line)[2]
    for spot, lot_id, available in _candidates(db, line, spots):
        if remaining <= _EPSILON:
            break
        take = round(min(available, remaining), 3)
        part = Reservation(level_id = spot.level.id, lot_id = lot_id, quantity = take)
        line.reservations.append(part)
        db.flush()
        db.add(Movement(client = client, kind = MovementKind.PICK, product_id = line.product_id,
                        lot_id = lot_id, from_level_id = spot.level.id, quantity = take,
                        reservation_id = part.id, created_by = user))
        remaining = round(remaining - take, 3)
    for source in _to_place(db, line) if remaining > _EPSILON else []:
        take = round(min(to_place_of(source), remaining), 3)
        if take <= _EPSILON:
            continue
        line.reservations.append(Reservation(source_line_id = source.id, lot_id = source.lot_id,
                                             quantity = take))
        db.flush()
        db.expire(source)
        remaining = round(remaining - take, 3)
    db.flush()


def _sort_lines(
    db: Session,
    client: str,
    data: OutboundBody,
    supplier: Supplier
) -> tuple[list[OutboundLine], list[LineRejected]]:
    '''
        The lines of an order that enter, with their product, and those set
        aside with their reason.

        Args:
            db (Session): The database session.
            client (str): The company the token names.
            data (OutboundBody): The order.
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
    vender_warehouse: VenderWarehouse,
    client: str
) -> InboundError | None:
    '''
        Why an order cannot come out of a warehouse VENDER keeps not for sale
        (prizes, exchanges, expired…): its stock only moves inside the WMS.

        Args:
            vender_warehouse (VenderWarehouse): VENDER's warehouse.
            client (str): The company the token names.

        Returns:
            InboundError | None: WAREHOUSE_NOT_FOR_SALE, or None when it is for sale.
    '''
    if vender_warehouse.sale:
        return None
    error_msg = (f'Order of {client} out of VENDER warehouse {vender_warehouse.code} refused: '
                 'it is not for sale.')
    logger.warning(error_msg)
    return InboundError.WAREHOUSE_NOT_FOR_SALE


def _on_the_way(
    db: Session,
    order: OutboundOrder
) -> set[int]:
    '''
        The order's products an open receipt into the same VENDER warehouse
        still has to place: the order waits for them instead of closing short.

        Args:
            db (Session): The database session.
            order (OutboundOrder): The order.
    '''
    lines = db.scalars(
        select(InboundLine).join(InboundRequest)
        .where(InboundRequest.client == order.client,
               InboundRequest.vender_warehouse_id == order.vender_warehouse_id,
               InboundRequest.status.in_((InboundStatus.RECEIVED, InboundStatus.IN_PROGRESS)),
               InboundLine.product_id.in_([line.product_id for line in order.lines]))).all()
    return {line.product_id for line in lines if units_of(line) - consumed_of(line) > _EPSILON}


def _advance(
    db: Session,
    order: OutboundOrder
) -> None:
    '''
        Where an order stands once taken out: in progress while a receipt
        still brings what it waits for; otherwise completed, or short with
        what it still waits for.

        Args:
            db (Session): The database session.
            order (OutboundOrder): The order, in its warehouse.
    '''
    waiting = {item.product_id for item in order.lines if line_figures(item)[2] > _EPSILON}
    if waiting & _on_the_way(db, order):
        order.status = OutboundStatus.IN_PROGRESS
    else:
        order.status = OutboundStatus.SHORT if waiting else OutboundStatus.COMPLETED
        order.completed_at = get_current_time_gmt()
    db.flush()


def run_order(
    db: Session,
    order: OutboundOrder,
    warehouse: Warehouse,
    user: str
) -> None:
    '''
        Takes an order out of the warehouse it runs in, line by line; what
        is not in stock yet waits for it, logged.

        Args:
            db (Session): The database session.
            order (OutboundOrder): The order, waiting for its warehouse.
            warehouse (Warehouse): The warehouse in use matched to VENDER's.
            user (str): Who runs it.
    '''
    order.warehouse = warehouse
    spots = spots_of(db, order.client, [warehouse])
    for line in order.lines:
        _take(db, line, spots, (order.client, user))
    _advance(db, order)
    shortfall = round(sum(line_figures(line)[2] for line in order.lines), 3)
    message = (f'Order {order.id} of {order.client} taken out of warehouse {warehouse.code}: '
               f'{order.status.value}, {shortfall} unit(s) short.')
    logger.info(message)


def fill_pending(
    db: Session,
    warehouse: Warehouse,
    product_ids: list[int] | None,
    user: str
) -> int:
    '''
        Takes out what the open orders of a warehouse still wait for, the
        oldest order first, and closes those left with nothing to wait for.

        Args:
            db (Session): The database session.
            warehouse (Warehouse): The warehouse the stock is in.
            product_ids (list[int] | None): The products whose stock it has
                now; None for every product.
            user (str): Who runs it.

        Returns:
            int: How many orders took something out.
    '''
    orders = db.scalars(
        select(OutboundOrder).where(OutboundOrder.warehouse_id == warehouse.id,
                                    OutboundOrder.status == OutboundStatus.IN_PROGRESS)
        .order_by(OutboundOrder.received_at, OutboundOrder.id)).all()
    spots = spots_of(db, orders[0].client, [warehouse]) if orders else []
    served = 0
    for order in orders:
        before = sum(line_figures(line)[1] for line in order.lines)
        for line in order.lines:
            if product_ids is None or line.product_id in product_ids:
                _take(db, line, spots, (order.client, user))
        served += sum(line_figures(line)[1] for line in order.lines) > before + _EPSILON
        _advance(db, order)
    return served


def _resent(
    db: Session,
    sent: OutboundOrder,
    entering: list[OutboundLine],
    rejected: list[LineRejected],
    user: str
) -> OutboundAccepted:
    '''
        An order resent under its id, never applied: a duplicate when
        nothing differs; otherwise its differences are kept as an
        inconsistency.

        Args:
            db (Session): The database session.
            sent (OutboundOrder): The order recorded under that id.
            entering (list[OutboundLine]): The resend's lines that enter.
            rejected (list[LineRejected]): The resend's lines set aside.
            user (str): Who sent it.

        Returns:
            OutboundAccepted: REJECTED with the order's id, DUPLICATE_REQUEST
                or RESENT_WITH_DIFFERENCES, and what differs.
    '''
    products = {line.product.id: line.product for line in [*sent.lines, *entering]}
    found = differences(
        totals((line.product, line.lot_code, units_of(line)) for line in sent.lines),
        totals((line.product, line.lot_code, units_of(line)) for line in entering), products)
    reason = InboundError.RESENT_WITH_DIFFERENCES if found else InboundError.DUPLICATE_REQUEST
    if found:
        record_discrepancy(db, sent, reason, found, user)
    return OutboundAccepted(order_id = str(sent.id), status = OutboundStatus.REJECTED,
                            lines_received = 0, lines_rejected = rejected, reason = reason,
                            differences = [one.out() for one in found])


def _new_order(
    author: tuple[str, str],
    data: OutboundBody,
    check: DocumentCheck,
    mark: DocumentMark
) -> OutboundOrder:
    '''
        A new order, not yet added, waiting for its warehouse.

        Args:
            author (tuple[str, str]): The company the token names and who sends it.
            data (OutboundBody): The order.
            check (DocumentCheck): VENDER's warehouse and the supplier it found.
            mark (DocumentMark): VENDER's id and whether it is direct.
    '''
    client, user = author
    return OutboundOrder(
        client = client, vender_warehouse_id = check.vender_warehouse.id,
        supplier_id = check.supplier.id, document_date = data.document_date,
        description = data.description, delivery_date = data.delivery_date,
        customer_code = data.customer.code if data.customer else None,
        customer_name = data.customer.name if data.customer else None,
        route_code = data.route_code, truck_code = data.truck_code,
        vender_id = mark.vender_id, direct = mark.direct, received_by = user,
        status = OutboundStatus.RECEIVED)


def take_order(
    db: Session,
    author: tuple[str, str],
    data: OutboundBody,
    mark: DocumentMark
) -> OutboundAccepted:
    '''
        Accepts a dispatch order, one VENDER sends or one the warehouse
        registers directly, and takes it out at once when its warehouse is
        in use. Only one with VENDER's id can be a resend.

        Args:
            db (Session): The database session.
            author (tuple[str, str]): The company the token names and who sends it.
            data (OutboundBody): The order.
            mark (DocumentMark): VENDER's id and whether it is direct.

        Returns:
            OutboundAccepted: The order's id, its status, its lines and those
                set aside; REJECTED with no id when none entered, or with the
                reason when it was refused whole; REJECTED with the order's id
                and what differs for a resend.
    '''
    client, user = author
    check = check_document(db, client, data)
    refused = check.refused or _not_for_sale(check.vender_warehouse, client)
    if refused is not None:
        return OutboundAccepted(order_id = None, status = OutboundStatus.REJECTED,
                                lines_received = 0, lines_rejected = [], reason = refused)
    entering, rejected = _sort_lines(db, client, data, check.supplier)
    sent = find_sent(db, (client, OutboundOrder), mark.vender_id) if mark.vender_id else None
    if sent is not None and another_document(sent, check.vender_warehouse, check.supplier,
                                             {line.product.id for line in entering}):
        return OutboundAccepted(order_id = None, status = OutboundStatus.REJECTED,
                                lines_received = 0, lines_rejected = rejected,
                                reason = InboundError.DOCUMENT_MISMATCH)
    if sent is not None:
        return _resent(db, sent, entering, rejected, user)
    if not entering:
        return OutboundAccepted(order_id = None, status = OutboundStatus.REJECTED,
                                lines_received = 0, lines_rejected = rejected)
    order = _new_order(author, data, check, mark)
    order.lines.extend(entering)
    db.add(order)
    db.flush()
    message = (f'{user} sent order {order.id} ({mark.vender_id or "direct"}) of '
               f'{check.supplier.code} from VENDER warehouse {check.vender_warehouse.code} for '
               f'{client}; {len(rejected)} line(s) set aside.')
    logger.info(message)
    warehouse = ready_warehouse(db, check.vender_warehouse)
    if warehouse is not None:
        run_order(db, order, warehouse, user)
    return OutboundAccepted(order_id = str(order.id), status = order.status,
                            lines_received = len(order.lines), lines_rejected = rejected)


def receive_outbound(
    db: Session,
    client: str,
    data: OutboundIn,
    user: str
) -> OutboundAccepted:
    '''
        Accepts a dispatch order from VENDER, new or resent.

        Args:
            db (Session): The database session.
            client (str): The company the token names.
            data (OutboundIn): The order.
            user (str): VENDER's technical user.

        Returns:
            OutboundAccepted: As `take_order`.
    '''
    return take_order(db, (client, user), data, DocumentMark(data.vender_id))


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
        asked, taken, short = line_figures(line)
        lines.append(OutboundLineStatus(
            sku = line.product.sku, name = line.product.name, lot = line.lot_code,
            units = float(line.units), packages = float(line.packages), quantity = asked,
            quantity_done = taken, shortage = short, other_lots = other_lots(line)))
    return OutboundStatusOut(order_id = str(order.id), supplier = order.supplier.code,
                             warehouse_code = order.vender_warehouse.code,
                             status = order.status,
                             reason = INVENTORY_BREAK if has_break(order) else None,
                             completed_at = order.completed_at, lines = lines)
