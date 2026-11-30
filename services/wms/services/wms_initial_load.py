'''
    The initial load of a warehouse that already works.

    VENDER knows how much the warehouse holds but not where: it sends it as
    receipts marked as the initial load, which are never placed by
    themselves and wait «to place». Whoever walks the warehouse registers
    what they find where it stands (a FOUND movement into that location):
    it comes off what is to place of that product and lot, and what goes
    beyond what VENDER sent is a surplus, registered only when the walker
    confirms it. What was registered by mistake is taken back from the
    location, the latest first: an ADJUST out of it names each FOUND it
    corrects, and what it took off what is to place goes back to it. The warehouse does not stop
    meanwhile: an order takes out what is placed first and the rest from
    what is still to place, with no location, so the balance always matches
    VENDER's. The progress says, per product and lot, what VENDER sent,
    what was found, what went out before being found, what is still to
    place and the surplus.
'''
from collections import defaultdict

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from core.exceptions import InvalidInputError, RegisterNotFoundError
from core.logger_config import custom_logger as logger
from core.utils import get_current_time_gmt
from models.wms import Warehouse
from models.wms_inbound import InboundLine, InboundRequest, Lot, Product
from models.wms_stock import Movement
from schemas.wms_inbound import InboundStatus
from schemas.wms_initial_load import FoundIn, FoundItem, FoundOut, InitialLoadOut, LoadError
from schemas.wms_initial_load import LoadLineOut
from schemas.wms_stock import MoveError, MovementKind
from services.wms import find_warehouse
from services.wms_inbound import consumed_of, units_of
from services.wms_members import sees
from services.wms_moves import find_spot
from services.wms_stock import Holding, Spot, holdings, spots_of

# Quantities come with three decimals: below this, nothing is left.
_EPSILON = 1e-6

# A product and its lot, by their ids.
type LotKey = tuple[int, int | None]


def to_place_of(line: InboundLine) -> float:
    '''
        What is still to place of a line, in units: neither placed nor taken
        out before it was found.

        Args:
            line (InboundLine): The line.
    '''
    return round(max(0.0, units_of(line) - consumed_of(line)), 3)


def load_lines(
    db: Session,
    client: str,
    vender_warehouse_id: int | None
) -> list[InboundLine]:
    '''
        The lines of the initial load of one of VENDER's warehouses, the
        oldest first.

        Args:
            db (Session): The database session.
            client (str): The company the token names.
            vender_warehouse_id (int | None): VENDER's warehouse; none when
                the warehouse is not matched to one.
    '''
    if vender_warehouse_id is None:
        return []
    return list(db.scalars(
        select(InboundLine).join(InboundRequest)
        .where(InboundRequest.client == client, InboundRequest.initial_load.is_(True),
               InboundRequest.vender_warehouse_id == vender_warehouse_id)
        .order_by(InboundRequest.received_at, InboundRequest.id, InboundLine.line_number)))


def _lot_for(
    db: Session,
    product: Product,
    code: str | None
) -> Lot | None:
    '''
        The lot found, created when VENDER never sent it: it can only be a
        surplus.

        Args:
            db (Session): The database session.
            product (Product): The product.
            code (str | None): The lot's code, none when it has none.
    '''
    if not code:
        return None
    lot = db.scalar(select(Lot).where(Lot.product_id == product.id, Lot.lot_code == code))
    if lot is None:
        lot = Lot(product_id = product.id, lot_code = code)
        db.add(lot)
        db.flush()
    return lot


def _close_done(
    db: Session,
    lines: list[InboundLine],
    warehouse: Warehouse
) -> None:
    '''
        The receipts of the lines found: they run in the warehouse walked,
        and one with nothing left to place is completed.

        Args:
            db (Session): The database session.
            lines (list[InboundLine]): The lines something was found for.
            warehouse (Warehouse): The warehouse walked.
    '''
    for request_id in {line.request_id for line in lines}:
        request = db.get(InboundRequest, request_id)
        request.warehouse = warehouse
        if all(to_place_of(line) <= _EPSILON for line in request.lines):
            request.status = InboundStatus.COMPLETED
            request.completed_at = request.completed_at or get_current_time_gmt()
        elif request.status is InboundStatus.COMPLETED:
            # Something taken back: it waits to place again.
            request.status = InboundStatus.IN_PROGRESS
            request.completed_at = None


def _found_in(
    db: Session,
    warehouse: Warehouse
) -> dict[LotKey, float]:
    '''
        What the walk registered in a warehouse, per product and lot, in
        units, less what was taken back.

        Args:
            db (Session): The database session.
            warehouse (Warehouse): The warehouse.
    '''
    levels = [spot.level.id for spot in spots_of(db, warehouse.facility.client, [warehouse])]
    found: dict[LotKey, float] = defaultdict(float)
    registered = (Movement.kind == MovementKind.FOUND) & Movement.to_level_id.in_(levels)
    taken_back = ((Movement.kind == MovementKind.ADJUST) & Movement.reverses_id.is_not(None)
                  & Movement.from_level_id.in_(levels))
    for condition, sign in ((registered, 1), (taken_back, -1)):
        rows = db.execute(select(Movement.product_id, Movement.lot_id, func.sum(Movement.quantity))
                          .where(condition).group_by(Movement.product_id, Movement.lot_id)).all()
        for product_id, lot_id, quantity in rows:
            found[(product_id, lot_id)] += sign * float(quantity)
    return {key: round(quantity, 3) for key, quantity in found.items() if quantity > _EPSILON}


def _progress_lines(
    db: Session,
    warehouse: Warehouse
) -> list[LoadLineOut]:
    '''
        Each product and lot of a warehouse's initial load, or found in its
        walk, with its figures in units, by SKU and lot.

        Args:
            db (Session): The database session.
            warehouse (Warehouse): The warehouse.
    '''
    expected: dict[LotKey, float] = defaultdict(float)
    taken: dict[LotKey, float] = defaultdict(float)
    names: dict[LotKey, tuple[Product, Lot | None]] = {}
    for line in load_lines(db, warehouse.facility.client, warehouse.vender_warehouse_id):
        key = (line.product_id, line.lot_id)
        expected[key] += units_of(line)
        taken[key] += sum(float(one.quantity) for one in line.unlocated)
        names[key] = (line.product, line.lot)
    found = _found_in(db, warehouse)
    for key in found.keys() - names.keys():
        names[key] = (db.get(Product, key[0]), db.get(Lot, key[1]) if key[1] else None)
    out = []
    for key, (product, lot) in names.items():
        sent, seen, gone = expected[key], found.get(key, 0.0), taken[key]
        out.append(LoadLineOut(sku = product.sku, name = product.name,
                               lot = lot.lot_code if lot else None, expected = round(sent, 3),
                               found = round(seen, 3), taken_out = round(gone, 3),
                               to_place = round(max(0.0, sent - seen - gone), 3),
                               surplus = round(max(0.0, seen + gone - sent), 3)))
    return sorted(out, key = lambda one: (one.sku, one.lot or ''))


def _record_found(
    db: Session,
    lines: list[InboundLine],
    item: Holding,
    spot: Spot,
    author: tuple[str, str]
) -> list[InboundLine]:
    '''
        The FOUND movements of what was found: off what is to place of its
        product and lot, line by line, and the rest as a surplus.

        Args:
            db (Session): The database session.
            lines (list[InboundLine]): The warehouse's initial load.
            item (Holding): The product, its lot and the units found.
            spot (Spot): The location.
            author (tuple[str, str]): The company the token names and who walks.

        Returns:
            list[InboundLine]: The lines something was found for.
    '''
    client, user = author
    left, touched = item.quantity, []
    for line in lines:
        take = round(min(left, to_place_of(line)), 3)
        if line.product_id != item.product_id or line.lot_id != item.lot_id or take <= _EPSILON:
            continue
        db.add(Movement(client = client, kind = MovementKind.FOUND, product_id = item.product_id,
                        lot_id = item.lot_id, to_level_id = spot.level.id, quantity = take,
                        inbound_line_id = line.id, created_by = user))
        left, touched = round(left - take, 3), [*touched, line]
    if left > _EPSILON:
        db.add(Movement(client = client, kind = MovementKind.FOUND, product_id = item.product_id,
                        lot_id = item.lot_id, to_level_id = spot.level.id, quantity = left,
                        created_by = user))
    db.flush()
    for line in touched:
        db.expire(line)
    return touched


def register_found(
    db: Session,
    client: str,
    data: FoundIn,
    user: str
) -> FoundOut:
    '''
        Registers what the walk found in a location: it comes off what is to
        place of that product and lot, the oldest receipt first, and what
        goes beyond is a surplus. Each part is a FOUND movement into the
        location; what it holds is where it already stood, so its room is
        not checked.

        Args:
            db (Session): The database session.
            client (str): The company the token names.
            data (FoundIn): The location's label, the product, its lot and
                how many units and packages.
            user (str): Who walks the warehouse.

        Returns:
            FoundOut: What was registered and what of it is still to place
                or a surplus.

        Raises:
            RegisterNotFoundError: LOCATION_NOT_FOUND, also in a facility the
                caller does not see, or PRODUCT_NOT_FOUND.
            InvalidInputError: NO_INITIAL_LOAD when VENDER sent no
                initial load for the warehouse, QUANTITY_REQUIRED, or
                SURPLUS_NOT_CONFIRMED when it goes beyond what is still to
                place and the walker did not confirm the surplus.
    '''
    warehouse, spot, product, lines, quantity = _walked(db, client, data)
    lot = _lot_for(db, product, data.lot)
    lot_id = lot.id if lot else None
    left = sum(to_place_of(line) for line in lines
               if line.product_id == product.id and line.lot_id == lot_id)
    if quantity - left > _EPSILON and not data.confirm_surplus:
        raise InvalidInputError(detail = LoadError.SURPLUS_NOT_CONFIRMED.value)
    touched = _record_found(db, lines, Holding(product.id, lot_id, quantity), spot, (client, user))
    _close_done(db, touched, warehouse)
    db.flush()
    figures = _figures(db, warehouse, product, data.lot)
    message = (f'{user} found {quantity} of {product.sku} ({data.lot}) in {spot.code} for '
               f'{client}: {figures.to_place} still to place, {figures.surplus} surplus.')
    logger.info(message)
    return FoundOut(code = spot.code, sku = product.sku, lot = data.lot, quantity = quantity,
                    to_place = figures.to_place, surplus = figures.surplus)


def _walked(
    db: Session,
    client: str,
    data: FoundItem
) -> tuple[Warehouse, Spot, Product, list[InboundLine], float]:
    '''
        The warehouse, location, product, initial load and units of what
        the walk registers or takes back.

        Args:
            db (Session): The database session.
            client (str): The company the token names.
            data (FoundItem): The location's label, the product, its lot
                and how many units and packages.

        Raises:
            RegisterNotFoundError: LOCATION_NOT_FOUND, also in a facility the
                caller does not see, or PRODUCT_NOT_FOUND.
            InvalidInputError: NO_INITIAL_LOAD, QUANTITY_REQUIRED.
    '''
    warehouse, spot = find_spot(db, client, data.label_id)
    if not sees(warehouse.facility_id):
        raise RegisterNotFoundError(detail = MoveError.LOCATION_NOT_FOUND.value)
    product = db.scalar(select(Product).where(Product.client == client, Product.sku == data.sku))
    if product is None:
        raise RegisterNotFoundError(detail = MoveError.PRODUCT_NOT_FOUND.value)
    lines = load_lines(db, client, warehouse.vender_warehouse_id)
    if not lines:
        raise InvalidInputError(detail = LoadError.NO_INITIAL_LOAD.value)
    quantity = round(data.packages * product.factor + data.units, 3)
    if quantity <= _EPSILON:
        raise InvalidInputError(detail = LoadError.QUANTITY_REQUIRED.value)
    return warehouse, spot, product, lines, quantity


def _figures(
    db: Session,
    warehouse: Warehouse,
    product: Product,
    lot: str | None
) -> LoadLineOut:
    '''
        Where a product and lot stand in a warehouse's initial load.

        Args:
            db (Session): The database session.
            warehouse (Warehouse): The warehouse.
            product (Product): The product.
            lot (str | None): Its lot's code.
    '''
    return next((one for one in _progress_lines(db, warehouse) if one.sku == product.sku
                 and one.lot == lot),
                LoadLineOut(sku = product.sku, name = product.name, lot = lot, expected = 0,
                            found = 0, taken_out = 0, to_place = 0, surplus = 0))


def _still_found(
    db: Session,
    spot: Spot,
    item: Holding
) -> list[tuple[Movement, float]]:
    '''
        The FOUND movements of a product and lot into a location, the latest
        first, each with what was not taken back yet.

        Args:
            db (Session): The database session.
            spot (Spot): The location.
            item (Holding): The product and lot; its quantity is not used.
    '''
    lot_match = Movement.lot_id.is_(None) if item.lot_id is None else Movement.lot_id == item.lot_id
    founds = db.scalars(select(Movement).where(
        Movement.kind == MovementKind.FOUND, Movement.to_level_id == spot.level.id,
        Movement.product_id == item.product_id, lot_match).order_by(Movement.id.desc())).all()
    undone = dict(db.execute(select(Movement.reverses_id, func.sum(Movement.quantity))
                             .where(Movement.reverses_id.in_([one.id for one in founds]))
                             .group_by(Movement.reverses_id)).all())
    return [(one, round(float(one.quantity) - float(undone.get(one.id, 0)), 3)) for one in founds]


def _reverse(
    db: Session,
    remaining: list[tuple[Movement, float]],
    item: Holding,
    author: tuple[str, str]
) -> list[InboundLine]:
    '''
        The ADJUST movements that take back what was found, the latest
        first, each naming the FOUND it corrects and its line of the load.

        Args:
            db (Session): The database session.
            remaining (list[tuple[Movement, float]]): Each FOUND and what is
                left of it.
            item (Holding): The product, its lot and the units to take back.
            author (tuple[str, str]): The company the token names and who corrects.

        Returns:
            list[InboundLine]: The lines that get something to place again.
    '''
    client, user = author
    left, lines = item.quantity, []
    for found, still in remaining:
        take = round(min(left, still), 3)
        if take <= _EPSILON:
            continue
        db.add(Movement(client = client, kind = MovementKind.ADJUST, product_id = item.product_id,
                        lot_id = item.lot_id, from_level_id = found.to_level_id, quantity = take,
                        inbound_line_id = found.inbound_line_id, reverses_id = found.id,
                        created_by = user))
        if found.inbound_line_id is not None:
            lines.append(db.get(InboundLine, found.inbound_line_id))
        left = round(left - take, 3)
        if left <= _EPSILON:
            break
    db.flush()
    for line in lines:
        db.expire(line)
    return lines


def take_back_found(
    db: Session,
    client: str,
    data: FoundItem,
    user: str
) -> FoundOut:
    '''
        Takes back what the walk registered by mistake in a location: the
        latest FOUND of that product and lot there first, each with an
        ADJUST out of the location that names it. What came off what is
        to place goes back to it, and its receipt waits to place again.

        Args:
            db (Session): The database session.
            client (str): The company the token names.
            data (FoundItem): The location's label, the product, its lot
                and how many units and packages to take back.
            user (str): Who corrects the walk.

        Returns:
            FoundOut: What was taken back and where that product and lot
                stand now.

        Raises:
            RegisterNotFoundError: LOCATION_NOT_FOUND, PRODUCT_NOT_FOUND.
            InvalidInputError: NO_INITIAL_LOAD, QUANTITY_REQUIRED,
                MORE_THAN_FOUND when the walk registered less there, or
                STOCK_NOT_HERE when the location no longer holds it (it went
                out with an order or was moved).
    '''
    warehouse, spot, product, _, quantity = _walked(db, client, data)
    lot = db.scalar(select(Lot).where(Lot.product_id == product.id, Lot.lot_code == data.lot)) \
        if data.lot else None
    item = Holding(product.id, lot.id if lot else None, quantity)
    remaining = _still_found(db, spot, item)
    if quantity - sum(left for _, left in remaining) > _EPSILON:
        raise InvalidInputError(detail = LoadError.MORE_THAN_FOUND.value)
    held = sum(one.quantity for one in holdings(db, [spot.level.id]).get(spot.level.id, [])
               if (one.product_id, one.lot_id) == (item.product_id, item.lot_id))
    if quantity - held > _EPSILON:
        raise InvalidInputError(detail = MoveError.STOCK_NOT_HERE.value)
    lines = _reverse(db, remaining, item, (client, user))
    _close_done(db, lines, warehouse)
    db.flush()
    figures = _figures(db, warehouse, product, data.lot)
    message = (f'{user} took back {quantity} of {product.sku} ({data.lot}) from {spot.code} for '
               f'{client}: {figures.to_place} still to place, {figures.surplus} surplus.')
    logger.info(message)
    return FoundOut(code = spot.code, sku = product.sku, lot = data.lot, quantity = quantity,
                    to_place = figures.to_place, surplus = figures.surplus)


def initial_load(
    db: Session,
    client: str,
    warehouse_id: int
) -> InitialLoadOut:
    '''
        The progress of a warehouse's initial load and its differences with
        what VENDER sent.

        Args:
            db (Session): The database session.
            client (str): The company the token names.
            warehouse_id (int): The warehouse.

        Returns:
            InitialLoadOut: Per product and lot, and in total; empty when
                VENDER sent no initial load for it.

        Raises:
            RegisterNotFoundError: WAREHOUSE_NOT_FOUND, also for another client's.
    '''
    warehouse = find_warehouse(db, client, warehouse_id)
    lines = _progress_lines(db, warehouse)
    return InitialLoadOut(
        warehouse_id = warehouse.id, lines = lines,
        **{field: round(sum(getattr(one, field) for one in lines), 3)
           for field in ('expected', 'found', 'taken_out', 'to_place', 'surplus')})
