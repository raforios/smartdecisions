'''
    Placing what was received: the warehouse drops a line on a location, the
    system says how much of it fits there and proposes where the rest would
    go, nearest first; the warehouse decides and places it.

    Without a location dropped on, the proposal starts with the locations
    that already hold the product (its lot first), as a second receipt of a
    product fills the spaces beside it. The pivot area is never proposed: it
    is for moving products, though the warehouse may place there on purpose.
    Each placement is a movement; a receipt is completed when every line is
    placed whole.
'''
import math

from sqlalchemy.orm import Session

from core.exceptions import InvalidInputError, RegisterNotFoundError
from core.logger_config import custom_logger as logger
from core.utils import get_current_time_gmt
from models.wms_inbound import InboundLine, InboundRequest
from models.wms_stock import Movement
from schemas.wms_inbound import InboundStatus, InboundStatusOut
from schemas.wms_stock import (
    Allocation,
    LocationFit,
    MovementKind,
    PlacementIn,
    PlacementProposal,
    StockError
)
from services.wms_inbound import find_request, inbound_status, placed_of
from services.wms_stock import (
    Spot,
    city_warehouses,
    code_order,
    fits,
    holdings,
    products_by_id,
    spots_of
)

# Below this a line is placed whole: quantities come with three decimals.
_EPSILON = 1e-6


def _line(
    request: InboundRequest,
    line_number: int
) -> InboundLine:
    '''
        One line of the receipt.

        Args:
            request (InboundRequest): The receipt.
            line_number (int): The line.

        Raises:
            RegisterNotFoundError: LINE_NOT_FOUND.
    '''
    line = next((one for one in request.lines if one.line_number == line_number), None)
    if line is None:
        raise RegisterNotFoundError(detail = StockError.LINE_NOT_FOUND.value)
    return line


def _pending(line: InboundLine) -> float:
    '''
        What is still to place of a line, in its presentation.

        Args:
            line (InboundLine): The line.
    '''
    return round(float(line.quantity) - placed_of(line), 3)


def _centre(spot: Spot) -> tuple[float, float]:
    '''
        The middle of a location's element on its warehouse's plan.

        Args:
            spot (Spot): The location.
    '''
    element = spot.element
    return (float(element.pos_x_m) + float(element.width_m) / 2,
            float(element.pos_y_m) + float(element.length_m) / 2)


def _nearest_first(
    spots: list[Spot],
    chosen: Spot
) -> list[Spot]:
    '''
        The other locations by how near they are to the chosen one: its own
        element's other levels, then its warehouse by distance, then the
        other warehouses.

        Args:
            spots (list[Spot]): Every location.
            chosen (Spot): Where the line was dropped.
    '''
    here = _centre(chosen)

    def nearness(spot: Spot) -> tuple:
        same_warehouse = spot.element.warehouse_id == chosen.element.warehouse_id
        return (not same_warehouse, spot.element.id != chosen.element.id,
                math.dist(here, _centre(spot)) if same_warehouse else 0, code_order(spot.code))

    return sorted((spot for spot in spots if spot is not chosen), key = nearness)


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


class _Room:  # pylint: disable=too-few-public-methods
    '''
        What every location of the city holds, to say how much of a line
        fits in each.
    '''

    def __init__(
        self,
        db: Session,
        line: InboundLine,
        spots: list[Spot]
    ) -> None:
        '''
            Reads what the locations hold.

            Args:
                db (Session): The database session.
                line (InboundLine): The line to place.
                spots (list[Spot]): The city's locations.
        '''
        self.line = line
        self.held = holdings(db, [spot.level.id for spot in spots])
        self.products = products_by_id(db, {line.product_id} | {
            one.product_id for items in self.held.values() for one in items})

    def fit_of(
        self,
        spot: Spot
    ) -> LocationFit:
        '''
            How much more of the line fits in a location.

            Args:
                spot (Spot): The location.
        '''
        items = self.held.get(spot.level.id, [])
        return LocationFit(label_id = spot.level.label_id, code = spot.code,
                           warehouse_id = spot.element.warehouse_id,
                           fits = fits(spot, self.line.unit, items, self.products),
                           holds_product = any(one.product_id == self.line.product_id
                                               for one in items))


def _allocate(
    candidates: list[LocationFit],
    pending: float
) -> tuple[list[Allocation], float]:
    '''
        Fills the candidates in order until the line is placed.

        Args:
            candidates (list[LocationFit]): The locations, in the order proposed.
            pending (float): What is still to place.

        Returns:
            tuple[list[Allocation], float]: The proposal and what found no room.
    '''
    remaining = pending
    proposal = []
    for fit in candidates:
        if remaining <= _EPSILON:
            break
        take = min(fit.fits, remaining)
        if take > 0:
            proposal.append(Allocation(label_id = fit.label_id, quantity = take))
            remaining = round(remaining - take, 3)
    return proposal, max(0.0, remaining)


def propose(
    db: Session,
    client: str,
    target: tuple[int, int],
    label_id: str | None
) -> PlacementProposal:
    '''
        How much of a line fits where it was dropped and where the rest
        would go.

        Args:
            db (Session): The database session.
            client (str): The company the token names.
            target (tuple[int, int]): The receipt and the line number.
            label_id (str | None): The location it was dropped on, if any.

        Returns:
            PlacementProposal: The fit and the proposal.

        Raises:
            RegisterNotFoundError: LOCATION_NOT_FOUND when the location is not
                in the receipt's city.
    '''
    request = find_request(db, client, target[0])
    line = _line(request, target[1])
    spots = spots_of(db, client, city_warehouses(db, client, request.city))
    chosen = None
    if label_id:
        chosen = next((spot for spot in spots if spot.level.label_id == label_id), None)
        if chosen is None:
            raise RegisterNotFoundError(detail = StockError.LOCATION_NOT_FOUND.value)
    room = _Room(db, line, spots)
    others = [spot for spot in (_nearest_first(spots, chosen) if chosen
                                else _holders_first(spots, room.held, line)) if not spot.is_pivot]
    candidates = [room.fit_of(spot) for spot in ([chosen] if chosen else []) + others]
    proposal, unplaced = _allocate(candidates, _pending(line))
    chosen_fit = room.fit_of(chosen) if chosen else None
    return PlacementProposal(
        line_number = line.line_number, unit = line.unit.unit, pending = _pending(line),
        chosen = chosen_fit, fits_all = bool(chosen_fit) and chosen_fit.fits >= _pending(line),
        proposal = proposal, unplaced = unplaced)


def place(
    db: Session,
    client: str,
    request_id: int,
    data: PlacementIn,
    user: str
) -> InboundStatusOut:
    '''
        Places part or all of a line where the warehouse decided.

        Args:
            db (Session): The database session.
            client (str): The company the token names.
            request_id (int): The receipt.
            data (PlacementIn): The line and where each part goes.
            user (str): Who places it.

        Returns:
            InboundStatusOut: The receipt, completed once every line is placed.

        Raises:
            InvalidInputError: REQUEST_CLOSED, EXCEEDS_PENDING or EXCEEDS_CAPACITY.
            RegisterNotFoundError: LINE_NOT_FOUND or LOCATION_NOT_FOUND.
    '''
    request = find_request(db, client, request_id)
    if request.status in (InboundStatus.COMPLETED, InboundStatus.REJECTED):
        raise InvalidInputError(detail = StockError.REQUEST_CLOSED.value)
    line = _line(request, data.line_number)
    if sum(one.quantity for one in data.allocations) > _pending(line) + _EPSILON:
        raise InvalidInputError(detail = StockError.EXCEEDS_PENDING.value)
    spots = {spot.level.label_id: spot
             for spot in spots_of(db, client, city_warehouses(db, client, request.city))}
    factor = float(line.unit.factor)
    for allocation in data.allocations:
        spot = spots.get(allocation.label_id)
        if spot is None:
            raise RegisterNotFoundError(detail = StockError.LOCATION_NOT_FOUND.value)
        items = holdings(db, [spot.level.id]).get(spot.level.id, [])
        products = products_by_id(db, {line.product_id} | {one.product_id for one in items})
        if allocation.quantity > fits(spot, line.unit, items, products) + _EPSILON:
            raise InvalidInputError(detail = StockError.EXCEEDS_CAPACITY.value)
        db.add(Movement(client = client, kind = MovementKind.PUTAWAY, product_id = line.product_id,
                        lot_id = line.lot_id, to_level_id = spot.level.id,
                        quantity = round(allocation.quantity * factor, 3),
                        inbound_line_id = line.id, created_by = user))
        db.flush()
    db.expire(request)
    done = all(_pending(one) <= _EPSILON for one in request.lines)
    request.status = InboundStatus.COMPLETED if done else InboundStatus.IN_PROGRESS
    request.completed_at = get_current_time_gmt() if done else None
    db.flush()
    message = (f'{user} placed line {line.line_number} of receipt {request.id}: '
               f'{len(data.allocations)} location(s), receipt {request.status.value}.')
    logger.info(message)
    return inbound_status(db, client, request.id)
