'''
    Placing what was received, by itself: a receipt is placed as soon as the
    warehouse of the layout matched to VENDER's warehouse is in use, and
    until then it waits for it. Each line goes first where the same product
    and lot already are, then where the same product is, then to the free
    location nearest to it (for a product not yet stored, an empty location
    before one another product fills, then the nearest to a loading door,
    then by code), as much as fits in each. What finds no room waits until
    the warehouse adds locations, and the receipt stays in progress. Each
    placement is a movement, and what is placed is taken out for the open
    orders waiting for it. A warehouse put
    in use, or given more room, runs what waits for it in one go, the oldest
    first: receipts, then orders.

    A resend of a receipt (VENDER's id again) with nothing different is a
    duplicate. With other quantities it is held until the warehouse confirms
    it (`wms_replacements`); confirmed, it replaces the receipt: what grew
    is placed like anything received, and what shrank is taken back from
    the locations it went to, the last first, each part a movement. When
    what is left of it there no longer covers what shrank (it went out with
    an order or was moved), the resend is not applied and is kept as an
    inconsistency. One that names another warehouse or supplier, or a
    product the receipt did not have, is another document: refused as wrong.
    The initial load of a warehouse that already works is never placed
    here: the walk registers where it stands (`wms_initial_load`).
'''
import math

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from core.exceptions import InvalidInputError
from core.logger_config import custom_logger as logger
from core.utils import get_current_time_gmt
from models.wms import Warehouse
from models.wms_inbound import InboundLine, InboundRequest, Product
from models.wms_outbound import OutboundOrder
from models.wms_stock import Movement
from schemas.wms import WarehouseStatus, WmsError
from schemas.wms_inbound import DocumentLineIn, InboundAccepted, InboundError, InboundIn
from schemas.wms_inbound import InboundStatus
from schemas.wms_outbound import OutboundStatus
from schemas.wms_stock import MovementKind, WaitingRun
from services.wms import code_order, find_warehouse
from services.wms_geometry import Point
from services.wms_discrepancies import Key, another_document, differences, find_sent
from services.wms_discrepancies import record_discrepancy, totals
from services.wms_inbound import build_lines, check_document, consumed_of, find_request
from services.wms_inbound import placed_of
from services.wms_inbound import receipt_lines, receive_inbound, units_of
from services.wms_openings import loading_doors, to_door
from services.wms_outbound import fill_pending, line_figures, run_order
from services.wms_replacements import Resend, hold_replacement
from services.wms_stock import Spot, fits, holdings, products_by_id, spots_of, unit_of
from services.wms_vender import ready_warehouse

# Below this a line is placed whole: quantities come with three decimals.
_EPSILON = 1e-6
# Where a receipt still has something to place.
_OPEN = (InboundStatus.RECEIVED, InboundStatus.IN_PROGRESS)


def _pending(line: InboundLine) -> float:
    '''
        What is still to place of a line, in units: neither placed nor, in
        an initial load, taken out by an order before it was found.

        Args:
            line (InboundLine): The line.
    '''
    return round(units_of(line) - consumed_of(line), 3)


def spot_centre(spot: Spot) -> tuple[float, float]:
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
    line: InboundLine,
    doors: list[Point]
) -> list[Spot]:
    '''
        The locations that already hold the product first (its lot first),
        then the rest by how near they are to it; at the same distance (and
        always for a product not yet stored) the empty ones before those
        another product fills, then the nearest to a loading door, then by
        code.

        Args:
            spots (list[Spot]): Every location.
            held (dict): What each location holds.
            line (InboundLine): The line.
            doors (list[Point]): The warehouse's loading doors on its plan.
    '''
    holders = [spot_centre(spot) for spot in spots
               if any(one.product_id == line.product_id for one in held.get(spot.level.id, []))]

    def rank(spot: Spot) -> tuple:
        items = held.get(spot.level.id, [])
        same_lot = any(one.product_id == line.product_id and one.lot_id == line.lot_id
                       for one in items)
        same_product = any(one.product_id == line.product_id for one in items)
        beside = min((math.dist(spot_centre(spot), where) for where in holders), default = 0)
        # Without the product nearby, an empty location before one another product fills.
        taken_by_others = bool(items) and not same_product
        door = round(to_door(spot_centre(spot), doors), 3)
        return (not same_lot, not same_product, beside, taken_by_others, door,
                code_order(spot.code))

    return sorted(spots, key = rank)


def _place_line(
    db: Session,
    line: InboundLine,
    spots: list[Spot],
    author: tuple[str, str],
    doors: list[Point]
) -> float:
    '''
        Places what is pending of a line, location by location in the
        order of `_holders_first`, as much as fits in each.

        Args:
            db (Session): The database session.
            line (InboundLine): The line, with its product.
            spots (list[Spot]): The warehouse's locations.
            author (tuple[str, str]): The company the token names and who runs it.
            doors (list[Point]): The warehouse's loading doors on its plan.

        Returns:
            float: What was placed, in units.
    '''
    client, user = author
    pending = _pending(line)
    held = holdings(db, [spot.level.id for spot in spots])
    products = products_by_id(db, {line.product_id} | {
        one.product_id for items in held.values() for one in items})
    for spot in _holders_first(spots, held, line, doors):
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
    doors = loading_doors(db, warehouse)
    placed = sum(_place_line(db, line, spots, (request.client, user), doors)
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


def _key(line: InboundLine) -> Key:
    '''
        A recorded line's product and lot code.

        Args:
            line (InboundLine): The line.
    '''
    return (line.product_id, line.lot.lot_code if line.lot else None)


def asked_of(entering: list[tuple[int, DocumentLineIn, Product]]) -> dict[Key, tuple[float, float]]:
    '''
        The units and packages a resend brings of each product and lot,
        adding the lines that repeat one.

        Args:
            entering (list): Each line that enters with its number and product.
    '''
    asked: dict[Key, tuple[float, float]] = {}
    for _, line, product in entering:
        units, packages = asked.get((product.id, line.lot), (0.0, 0.0))
        asked[(product.id, line.lot)] = (units + line.units, packages + line.packages)
    return asked


def _held_by(
    db: Session,
    lines: list[InboundLine]
) -> float:
    '''
        What is left of a product and lot in the locations its lines went
        to: the most a resend can take back.

        Args:
            db (Session): The database session.
            lines (list[InboundLine]): The lines of one product and lot.
    '''
    levels = list({one.to_level_id for line in lines for one in line.placements
                   if one.to_level_id})
    first = lines[0]
    return sum(item.quantity for items in holdings(db, levels).values() for item in items
               if item.product_id == first.product_id and item.lot_id == first.lot_id)


def _take_back(
    db: Session,
    line: InboundLine,
    excess: float,
    user: str
) -> None:
    '''
        Takes back what a resend lowered of a placed line, from the
        locations it went to, the last first: each part a movement out.

        Args:
            db (Session): The database session.
            line (InboundLine): The line, already lowered.
            excess (float): What was placed beyond its new quantity, in units.
            user (str): Who sent the resend.
    '''
    puts = sorted((one for one in line.placements if one.to_level_id),
                  key = lambda one: one.id, reverse = True)
    held = holdings(db, list({one.to_level_id for one in puts}))
    left = {level_id: sum(item.quantity for item in items if item.product_id == line.product_id
                          and item.lot_id == line.lot_id) for level_id, items in held.items()}
    for put in puts:
        take = round(min(excess, left.get(put.to_level_id, 0.0), float(put.quantity)), 3)
        if take <= _EPSILON:
            continue
        db.add(Movement(client = line.product.client, kind = MovementKind.ADJUST,
                        product_id = line.product_id, lot_id = line.lot_id,
                        from_level_id = put.to_level_id, quantity = take,
                        inbound_line_id = line.id, created_by = user))
        left[put.to_level_id] -= take
        excess = round(excess - take, 3)
    db.flush()
    db.expire(line)


def _by_key(request: InboundRequest) -> dict[Key, list[InboundLine]]:
    '''
        A receipt's lines by product and lot, in their order.

        Args:
            request (InboundRequest): The receipt.
    '''
    by_key: dict[Key, list[InboundLine]] = {}
    for line in request.lines:
        by_key.setdefault(_key(line), []).append(line)
    return by_key


def _settle(request: InboundRequest) -> None:
    '''
        Where a replaced receipt stands: open again while something is still
        to place, completed otherwise.

        Args:
            request (InboundRequest): The receipt.
    '''
    if any(_pending(line) > _EPSILON for line in request.lines):
        request.status = (InboundStatus.IN_PROGRESS if request.warehouse_id
                          else InboundStatus.RECEIVED)
        request.completed_at = None
    else:
        request.status = InboundStatus.COMPLETED
        request.completed_at = request.completed_at or get_current_time_gmt()


def replace_receipt(
    db: Session,
    request: InboundRequest,
    entering: list[tuple[int, DocumentLineIn, Product]],
    user: str
) -> None:
    '''
        Gives a receipt the quantities of its resend: of each product and
        lot, its first line takes what the resend brings and the others
        nothing; what is new comes as new lines. What was placed beyond the
        new quantities is taken back, and the receipt is open again while
        something is still to place.

        Args:
            db (Session): The database session.
            request (InboundRequest): The receipt.
            entering (list): The resend's lines that enter.
            user (str): Who sent it.
    '''
    asked = asked_of(entering)
    by_key = _by_key(request)
    for key, lines in by_key.items():
        for position, line in enumerate(lines):
            line.units, line.packages = asked.get(key, (0, 0)) if position == 0 else (0, 0)
    number = max(line.line_number for line in request.lines)
    fresh = [item for item in entering if (item[2].id, item[1].lot) not in by_key]
    request.lines.extend(build_lines(db, [(number + i, line, product)
                                          for i, (_, line, product) in enumerate(fresh, 1)]))
    db.flush()
    for line in request.lines:
        excess = round(placed_of(line) - units_of(line), 3)
        if excess > _EPSILON:
            _take_back(db, line, excess, user)
    _settle(request)
    db.flush()


def short_of_stock(
    db: Session,
    request: InboundRequest,
    asked: dict[Key, tuple[float, float]]
) -> bool:
    '''
        Whether some product and lot a resend lowers was placed beyond its
        new quantity by more than is left of it where it went.

        Args:
            db (Session): The database session.
            request (InboundRequest): The receipt.
            asked (dict): The units and packages the resend brings, by product and lot.
    '''
    for key, lines in _by_key(request).items():
        units, packages = asked.get(key, (0.0, 0.0))
        wanted = packages * lines[0].product.factor + units
        excess = sum(consumed_of(line) for line in lines) - wanted
        # What the walk of an initial load found stands where it stood: never taken back.
        covered = 0.0 if request.initial_load else _held_by(db, lines)
        if excess > _EPSILON and excess > covered + _EPSILON:
            return True
    return False


def resend_receipt(
    db: Session,
    sent: InboundRequest,
    data: InboundIn,
    user: str
) -> InboundAccepted:
    '''
        A receipt whose id VENDER already sent: a duplicate when nothing
        differs, held for the warehouse to confirm when its quantities do,
        and kept as an inconsistency when it cannot be applied.

        Args:
            db (Session): The database session.
            sent (InboundRequest): The receipt recorded under that id.
            data (InboundIn): The resend.
            user (str): VENDER's technical user.

        Returns:
            InboundAccepted: The receipt's id with what would change and
                CONFIRMATION_REQUIRED, the receipt as it was; REJECTED with
                DUPLICATE_REQUEST or STOCK_ALREADY_TAKEN when it cannot be
                applied, and with DOCUMENT_MISMATCH (no id) when it is
                another document.
    '''
    check = check_document(db, sent.client, data)
    if check.refused is not None:
        return InboundAccepted(request_id = None, status = InboundStatus.REJECTED,
                               lines_received = 0, lines_rejected = [], reason = check.refused)
    entering, rejected = receipt_lines(db, sent.client, data, check.supplier)
    products = {line.product_id: line.product for line in sent.lines}
    products.update({product.id: product for _, _, product in entering})
    recorded = totals((line.product, _key(line)[1], units_of(line)) for line in sent.lines)
    found = differences(
        recorded,
        totals((product, line.lot, line.packages * product.factor + line.units)
               for _, line, product in entering), products)
    if another_document(sent, check.vender_warehouse, check.supplier,
                        {product.id for _, _, product in entering}):
        return InboundAccepted(request_id = None, status = InboundStatus.REJECTED,
                               lines_received = 0, lines_rejected = rejected,
                               reason = InboundError.DOCUMENT_MISMATCH)
    reason = (InboundError.DUPLICATE_REQUEST if not found
              else InboundError.STOCK_ALREADY_TAKEN if short_of_stock(db, sent, asked_of(entering))
              else None)
    if reason is not None:
        if reason is InboundError.STOCK_ALREADY_TAKEN:
            record_discrepancy(db, sent, reason, found, user)
        return InboundAccepted(request_id = str(sent.id), status = InboundStatus.REJECTED,
                               lines_received = 0, lines_rejected = rejected, reason = reason,
                               differences = [one.out() for one in found])
    hold_replacement(db, sent, Resend(data.document_date, data.description, entering, recorded),
                     user)
    return InboundAccepted(request_id = str(sent.id), status = sent.status,
                           lines_received = len(entering), lines_rejected = rejected,
                           reason = InboundError.CONFIRMATION_REQUIRED,
                           differences = [one.out() for one in found])


def receive_receipt(
    db: Session,
    client: str,
    data: InboundIn,
    user: str
) -> InboundAccepted:
    '''
        Accepts a receipt from VENDER, new or resent, and places it at once
        when its warehouse is in use.

        Args:
            db (Session): The database session.
            client (str): The company the token names.
            data (InboundIn): The receipt.
            user (str): VENDER's technical user.

        Returns:
            InboundAccepted: As `receive_inbound` or `resend_receipt`, with
                the status once placed.
    '''
    sent = find_sent(db, (client, InboundRequest), data.vender_id)
    if sent is None:
        accepted = receive_inbound(db, client, data, user)
    else:
        accepted = resend_receipt(db, sent, data, user)
    return place_received(db, client, accepted, user)


def place_received(
    db: Session,
    client: str,
    accepted: InboundAccepted,
    user: str
) -> InboundAccepted:
    '''
        Places a receipt just accepted at once when its warehouse is in use,
        unless it is the initial load or it already runs in another one.

        Args:
            db (Session): The database session.
            client (str): The company the token names.
            accepted (InboundAccepted): The answer to the receipt.
            user (str): Who sent it.

        Returns:
            InboundAccepted: The same answer, with the status once placed.
    '''
    if accepted.request_id is None or accepted.status is InboundStatus.REJECTED:
        return accepted
    request = find_request(db, client, int(accepted.request_id))
    warehouse = ready_warehouse(db, request.vender_warehouse)
    if (request.status in _OPEN and warehouse is not None and not request.initial_load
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
        InboundRequest.status.in_(_OPEN), InboundRequest.initial_load.is_(False),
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
