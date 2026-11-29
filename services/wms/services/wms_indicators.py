'''
    The warehouse's indicators between two dates.

    How full each warehouse is, and each of its aisles, is the average of
    its locations by volume, as of now; so is what expires: the lots held
    that expired, and those that expire within the client's warning days.
    The receipts and orders are taken by VENDER's date, like the report:
    each receipt a truck that unloads, each order a truck that loads, with
    how long they took from arrival to done and how much of each order went
    out. The initial load is not a truck: it registers what already stood.
    The inconsistencies and the operators' movements are taken by the day
    they happened, in the service's zone.
'''
from collections import Counter, defaultdict
from datetime import date, datetime, time, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from core.db_connection import TIMEZONE
from core.exceptions import InvalidInputError
from core.logger_config import custom_logger as logger
from core.service_parameters import load_parameters
from models.wms import ClientParameter, Facility, Warehouse
from models.wms_inbound import InboundRequest, Lot
from models.wms_layout import Element, ElementLevel
from models.wms_outbound import OutboundOrder
from models.wms_stock import Movement
from schemas.wms_inbound import InboundStatus
from schemas.wms_indicators import (
    AisleOccupancy,
    DayCount,
    ExpiringLot,
    Indicators,
    OperatorMoves,
    OrderIndicators,
    ReasonCount,
    ReceiptIndicators,
    WarehouseOccupancy
)
from schemas.wms_outbound import OutboundStatus
from schemas.wms_report import ReportError, ReportQuery
from services.wms_inbound import placed_of, units_of
from services.wms_inbound_records import in_scope
from services.wms_members import scoped_warehouses
from services.wms_outbound import line_figures
from services.wms_report import inconsistencies_of
from services.wms_stock import Holding, holdings, products_by_id, spots_of, used_volume_pct

EXPIRY_DAYS = 'WMS_EXPIRY_WARNING_DAYS'
PARAMETERS = load_parameters({EXPIRY_DAYS: int})


def expiry_warning_days(
    db: Session,
    client: str
) -> int:
    '''
        How many days before it expires a lot is warned about: the client's
        own value, or the shared one.

        Args:
            db (Session): The database session.
            client (str): The company the token names.
    '''
    own = db.scalar(select(ClientParameter.value).where(ClientParameter.client == client,
                                                        ClientParameter.code == EXPIRY_DAYS))
    return int(own) if own else PARAMETERS[EXPIRY_DAYS]


def _warehouses(
    db: Session,
    client: str,
    scope: list[int] | None
) -> list[Warehouse]:
    '''
        The client's standing warehouses the caller sees, by facility and code.

        Args:
            db (Session): The database session.
            client (str): The company the token names.
            scope (list[int] | None): The warehouses; None for all of them.
    '''
    rows = select(Warehouse).join(Facility).where(Facility.client == client,
                                                  Warehouse.is_active.is_(True))
    if scope is not None:
        rows = rows.where(Warehouse.id.in_(scope))
    return list(db.scalars(rows.order_by(Facility.code, Warehouse.code)).all())


def _average(values: list[float]) -> float:
    '''
        The average of some percentages, with one decimal; 0 for none.

        Args:
            values (list[float]): The percentages.
    '''
    return round(sum(values) / len(values), 1) if values else 0.0


def _occupancy(
    db: Session,
    client: str,
    warehouse: Warehouse
) -> tuple[WarehouseOccupancy, dict[int, list[Holding]]]:
    '''
        How full a warehouse and each of its aisles are, and what each
        location holds.

        Args:
            db (Session): The database session.
            client (str): The company the token names.
            warehouse (Warehouse): The warehouse.
    '''
    spots = spots_of(db, client, [warehouse])
    held = holdings(db, [spot.level.id for spot in spots])
    products = products_by_id(db, {one.product_id for items in held.values() for one in items})
    used = {spot.level.id: used_volume_pct(spot, held[spot.level.id], products)
            if held.get(spot.level.id) else 0.0 for spot in spots}
    by_aisle = defaultdict(list)
    for spot in spots:
        if spot.element.aisle is not None:
            by_aisle[spot.element.aisle.number].append(spot.level.id)
    aisles = [AisleOccupancy(aisle_number = number, locations = len(levels),
                             occupied = sum(1 for level in levels if held.get(level)),
                             used_volume_pct = _average([used[level] for level in levels]))
              for number, levels in sorted(by_aisle.items())]
    return WarehouseOccupancy(
        warehouse_id = warehouse.id, code = warehouse.code, name = warehouse.name,
        status = warehouse.status, locations = len(spots),
        occupied = sum(1 for spot in spots if held.get(spot.level.id)),
        used_volume_pct = _average(list(used.values())), aisles = aisles), held


def _expiring(
    db: Session,
    stock: list[tuple[Warehouse, dict[int, list[Holding]]]],
    days: int
) -> list[ExpiringLot]:
    '''
        The lots held that expired or expire within the warning days, per
        warehouse, the first to expire first.

        Args:
            db (Session): The database session.
            stock (list): Each warehouse with what each of its locations holds.
            days (int): The warning days.
    '''
    today = datetime.now(TIMEZONE).date()
    totals: dict[tuple[str, int, int], float] = defaultdict(float)
    for warehouse, held in stock:
        for items in held.values():
            for one in items:
                if one.lot_id is not None:
                    totals[(warehouse.code, one.product_id, one.lot_id)] += one.quantity
    lots = {lot.id: lot for lot in db.scalars(select(Lot).where(
        Lot.id.in_({lot_id for _, _, lot_id in totals}), Lot.expiry_date.is_not(None),
        Lot.expiry_date <= today + timedelta(days = days)))}
    products = products_by_id(db, {lots[lot_id].product_id for _, _, lot_id in totals
                                   if lot_id in lots})
    found = [ExpiringLot(warehouse_code = code, sku = products[product_id].sku,
                         name = products[product_id].name, lot = lots[lot_id].lot_code,
                         expiry_date = lots[lot_id].expiry_date,
                         days_left = (lots[lot_id].expiry_date - today).days,
                         quantity = round(quantity, 3))
             for (code, product_id, lot_id), quantity in totals.items() if lot_id in lots]
    return sorted(found, key = lambda one: (one.expiry_date, one.warehouse_code, one.sku))


def _documents(
    db: Session,
    client: str,
    model: type[InboundRequest] | type[OutboundOrder],
    query: tuple[list[int] | None, tuple[date, date]]
) -> list:
    '''
        The receipts or orders of the days, by VENDER's date, that entered.

        Args:
            db (Session): The database session.
            client (str): The company the token names.
            model (type): InboundRequest or OutboundOrder.
            query (tuple): The warehouses (None for all) and the first and last day.
    '''
    scope, days = query
    rows = select(model).where(model.client == client, model.document_date >= days[0],
                               model.document_date <= days[1],
                               model.status.not_in([InboundStatus.REJECTED.value]))
    if scope is not None:
        rows = rows.where(in_scope(model, scope))
    return list(db.scalars(rows).all())


def _hours(documents: list) -> float | None:
    '''
        How long the documents done took on average, from arrival to done,
        in hours; None when none is done.

        Args:
            documents (list): Receipts or orders.
    '''
    spans = [(one.completed_at - one.received_at).total_seconds() / 3600
             for one in documents if one.completed_at is not None]
    return round(sum(spans) / len(spans), 1) if spans else None


def _by_day(documents: list[tuple[date, float, float]]) -> list[DayCount]:
    '''
        The documents of each day: how many, the units sent or asked and
        the units done.

        Args:
            documents (list[tuple[date, float, float]]): Each document's
                day, units and units done.
    '''
    days: dict[date, list[tuple[float, float]]] = defaultdict(list)
    for day, units, done in documents:
        days[day].append((units, done))
    return [DayCount(day = day, documents = len(figures),
                     units = round(sum(one[0] for one in figures), 3),
                     done = round(sum(one[1] for one in figures), 3))
            for day, figures in sorted(days.items())]


def _receipts(rows: list[InboundRequest]) -> ReceiptIndicators:
    '''
        The receipts of the days, without the initial load.

        Args:
            rows (list[InboundRequest]): The receipts.
    '''
    trucks = [row for row in rows if not row.initial_load]
    units = {row.id: sum(units_of(line) for line in row.lines) for row in trucks}
    placed = {row.id: sum(placed_of(line) for line in row.lines) for row in trucks}
    return ReceiptIndicators(
        documents = len(trucks), units = round(sum(units.values()), 3),
        placed = round(sum(placed.values()), 3),
        completed = sum(1 for row in trucks if row.status is InboundStatus.COMPLETED),
        waiting = sum(1 for row in trucks if row.status is not InboundStatus.COMPLETED),
        average_hours = _hours(trucks),
        by_day = _by_day([(row.document_date, units[row.id], placed[row.id]) for row in trucks]))


def _orders(rows: list[OutboundOrder]) -> OrderIndicators:
    '''
        The orders of the days, with how much of what they asked went out.

        Args:
            rows (list[OutboundOrder]): The orders.
    '''
    figures = {row.id: [line_figures(line) for line in row.lines] for row in rows}
    asked = {row_id: sum(one[0] for one in lines) for row_id, lines in figures.items()}
    out = {row_id: sum(one[1] for one in lines) for row_id, lines in figures.items()}
    taken = sum(out.values())
    total = sum(asked.values())
    return OrderIndicators(
        documents = len(rows), units = round(total, 3), taken = round(taken, 3),
        fill_rate_pct = round(100 * taken / total, 1) if total else None,
        completed = sum(1 for row in rows if row.status is OutboundStatus.COMPLETED),
        short = sum(1 for row in rows if row.status is OutboundStatus.SHORT),
        average_hours = _hours(rows),
        by_day = _by_day([(row.document_date, asked[row.id], out[row.id]) for row in rows]))


def _operators(
    db: Session,
    client: str,
    warehouses: list[Warehouse],
    span: tuple[datetime, datetime]
) -> list[OperatorMoves]:
    '''
        The movements each operator made in the warehouses on those days,
        the busiest first.

        Args:
            db (Session): The database session.
            client (str): The company the token names.
            warehouses (list[Warehouse]): The warehouses.
            span (tuple[datetime, datetime]): From the first day's start to the day after the last.
    '''
    levels = select(ElementLevel.id).join(Element).where(
        Element.warehouse_id.in_([one.id for one in warehouses]))
    rows = db.execute(select(Movement.created_by, Movement.created_at).where(
        Movement.client == client, Movement.created_at >= span[0], Movement.created_at < span[1],
        func.coalesce(Movement.to_level_id, Movement.from_level_id).in_(levels))).all()
    counts = Counter(user or '' for user, _ in rows)
    days: dict[str, set[date]] = defaultdict(set)
    for user, stamp in rows:
        days[user or ''].add(stamp.astimezone(TIMEZONE).date())
    return sorted((OperatorMoves(user = user, movements = count, days = len(days[user]),
                                 per_day = round(count / len(days[user]), 1))
                   for user, count in counts.items()),
                  key = lambda one: (-one.movements, one.user))


def indicators(
    db: Session,
    client: str,
    query: ReportQuery
) -> Indicators:
    '''
        The warehouse's indicators between two dates.

        Args:
            db (Session): The database session.
            client (str): The company the token names.
            query (ReportQuery): The first and last day, and only this
                warehouse's when given; for someone working in a facility,
                always one of its own.

        Returns:
            Indicators: How full, the trucks, what expires, the
                inconsistencies and the operators.

        Raises:
            InvalidInputError: DATES_REVERSED when the first day is after the last.
    '''
    days = (query.date_from, query.date_to)
    if days[0] > days[1]:
        raise InvalidInputError(detail = ReportError.DATES_REVERSED.value)
    scope = scoped_warehouses(db, query.warehouse_id)
    warehouses = _warehouses(db, client, scope)
    stock = [(warehouse, *_occupancy(db, client, warehouse)) for warehouse in warehouses]
    warning = expiry_warning_days(db, client)
    expiring = _expiring(db, [(warehouse, held) for warehouse, _, held in stock], warning)
    span = (datetime.combine(days[0], time.min, tzinfo = TIMEZONE),
            datetime.combine(days[1], time.min, tzinfo = TIMEZONE) + timedelta(days = 1))
    reasons = Counter(one.reason for one in inconsistencies_of(db, client, scope, days))
    message = f'{client} read the indicators from {days[0]} to {days[1]}.'
    logger.info(message)
    return Indicators(
        date_from = days[0], date_to = days[1], expiry_warning_days = warning,
        occupancy = [occupancy for _, occupancy, _ in stock],
        receipts = _receipts(_documents(db, client, InboundRequest, (scope, days))),
        orders = _orders(_documents(db, client, OutboundOrder, (scope, days))),
        expired = [one for one in expiring if one.days_left < 0],
        expiring = [one for one in expiring if one.days_left >= 0],
        inconsistencies = [ReasonCount(reason = reason, count = count)
                           for reason, count in reasons.most_common()],
        operators = _operators(db, client, warehouses, span))
