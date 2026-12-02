'''
    Suggestions to reorganize a warehouse (only suggestions, where it is most
    comfortable; the warehouse decides). Three kinds, from what the warehouse
    already holds:

    - a product and lot spread over several locations comes together: the
      smallest part goes where the rest is, if it fits;
    - what expires first goes to the location nearest a loading door that
      takes it, its lowest level first, so it is the first at hand to go out;
    - a nearly empty level is emptied into another that already holds
      something, the same product first.

    A warehouse already in order keeps its own: these are only suggestions,
    and the order of the warehouse is what its initial load set.

    A location gives once or takes, never both, so two suggestions never undo each other, and a
    location that takes several counts what the earlier ones bring; every move
    is checked again when it is made.
'''
from collections import defaultdict
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from core.service_parameters import load_parameters
from models.wms_inbound import Lot, Product
from schemas.wms_stock import Suggestion, SuggestionKind, SuggestionsResponse
from services.wms import find_warehouse
from services.wms_openings import loading_doors, to_door
from services.wms_placement import spot_centre
from services.wms_stock import Holding, Spot, fits, holdings, products_by_id, spots_of, unit_of
from services.wms_stock import used_volume_pct

PARAMETERS = load_parameters({'WMS_NEARLY_EMPTY_PCT': float})

# Quantities come with three decimals: below this, nothing is left.
_EPSILON = 1e-6


@dataclass
class _Warehouse:
    '''
        What the suggestions are worked out from: each location with what it
        holds, the products and the lots.
    '''
    spots: list[Spot]
    held: dict[int, list[Holding]]
    products: dict[int, Product]
    lots: dict[int, Lot]
    doors: list[tuple[float, float]]

    def room(
        self,
        spot: Spot,
        item: Holding
    ) -> int:
        '''
            How many base units of the holding's product still fit in a location.

            Args:
                spot (Spot): The location.
                item (Holding): The product to place.
        '''
        return fits(spot, unit_of(self.products[item.product_id]), self.held[spot.level.id],
                    self.products)

    def holds(
        self,
        spot: Spot,
        product_id: int
    ) -> bool:
        '''
            Whether a location holds a product.

            Args:
                spot (Spot): The location.
                product_id (int): The product.
        '''
        return any(one.product_id == product_id for one in self.held[spot.level.id])


def _load(
    db: Session,
    client: str,
    warehouse_id: int
) -> _Warehouse:
    '''
        The warehouse as the suggestions read it.

        Args:
            db (Session): The database session.
            client (str): The company the token names.
            warehouse_id (int): The warehouse.

        Raises:
            RegisterNotFoundError: WAREHOUSE_NOT_FOUND.
    '''
    warehouse = find_warehouse(db, client, warehouse_id)
    spots = spots_of(db, client, [warehouse])
    level_ids = [spot.level.id for spot in spots]
    held = holdings(db, level_ids)
    products = products_by_id(db, {one.product_id for items in held.values() for one in items})
    lot_ids = {one.lot_id for items in held.values() for one in items if one.lot_id}
    lots = ({row.id: row for row in db.scalars(select(Lot).where(Lot.id.in_(lot_ids)))}
            if lot_ids else {})
    return _Warehouse(spots, held, products, lots, loading_doors(db, warehouse))


def _suggestion(
    house: _Warehouse,
    kind: SuggestionKind,
    route: tuple[Spot, Spot],
    item: Holding
) -> Suggestion:
    '''
        A suggestion as the API answers it: all of the holding.

        Args:
            house (_Warehouse): The warehouse.
            kind (SuggestionKind): Why it is suggested.
            route (tuple[Spot, Spot]): From and to.
            item (Holding): What moves.
    '''
    origin, destination = route
    product = house.products[item.product_id]
    lot = house.lots.get(item.lot_id)
    return Suggestion(kind = kind, sku = product.sku, name = product.name,
                      supplier = product.supplier.name,
                      lot = lot.lot_code if lot else None,
                      expiry_date = lot.expiry_date if lot else None,
                      quantity = round(item.quantity, 3),
                      from_label = origin.level.label_id, from_code = origin.code,
                      to_label = destination.level.label_id, to_code = destination.code)


def _consolidate(house: _Warehouse) -> list[tuple[SuggestionKind, Spot, Spot, Holding]]:
    '''
        For each product and lot in several locations, its smallest part to
        the largest other part that takes it.

        Args:
            house (_Warehouse): The warehouse.
    '''
    parts = defaultdict(list)
    for spot in house.spots:
        for item in house.held[spot.level.id]:
            parts[(item.product_id, item.lot_id)].append((spot, item))
    found = []
    for spread in parts.values():
        if len(spread) < 2:
            continue
        spread.sort(key = lambda part: part[1].quantity)
        origin, item = spread[0]
        target = next((spot for spot, _ in reversed(spread[1:])
                       if house.room(spot, item) + _EPSILON >= item.quantity), None)
        if target is not None:
            found.append((SuggestionKind.CONSOLIDATE, origin, target, item))
    return found


def _near_door(
    house: _Warehouse,
    spot: Spot
) -> tuple[float, int]:
    '''
        How near a location is to going out: its distance to the nearest
        loading door, to the decimetre, then its level.

        Args:
            house (_Warehouse): The warehouse.
            spot (Spot): The location.
    '''
    return (round(to_door(spot_centre(spot), house.doors), 1), spot.level.level)


def _expiry_near_door(house: _Warehouse) -> list[tuple[SuggestionKind, Spot, Spot, Holding]]:
    '''
        For each product, its lot that expires first, to the location nearest
        a loading door that takes it, its lowest level first; only where that
        is nearer to going out than where it is. Without loading doors, only
        the level counts.

        Args:
            house (_Warehouse): The warehouse.
    '''
    earliest: dict[int, tuple] = {}
    for spot in house.spots:
        for item in house.held[spot.level.id]:
            lot = house.lots.get(item.lot_id)
            if lot is None or lot.expiry_date is None:
                continue
            best = earliest.get(item.product_id)
            if best is None or lot.expiry_date < best[0]:
                earliest[item.product_id] = (lot.expiry_date, item.lot_id)
    found = []
    for spot in house.spots:
        for item in house.held[spot.level.id]:
            if item.product_id not in earliest or earliest[item.product_id][1] != item.lot_id:
                continue
            here = _near_door(house, spot)
            # Another product's location comes after an empty one or one with the same product.
            ordered = sorted((other for other in house.spots if _near_door(house, other) < here),
                             key = lambda other, product = item.product_id: (
                                 _near_door(house, other),
                                 bool(house.held[other.level.id])
                                 and not house.holds(other, product)))
            target = next((other for other in ordered
                           if house.room(other, item) + _EPSILON >= item.quantity), None)
            if target is not None:
                found.append((SuggestionKind.EXPIRY_NEAR_DOOR, spot, target, item))
    return found


def _nearly_empty(house: _Warehouse) -> list[tuple[SuggestionKind, Spot, Spot, Holding]]:
    '''
        For each level below the nearly-empty mark, each holding to another
        level that already holds something and takes it, the same product
        first.

        Args:
            house (_Warehouse): The warehouse.
    '''
    found = []
    for spot in house.spots:
        held = house.held[spot.level.id]
        if not held or used_volume_pct(spot, held, house.products) >= \
                PARAMETERS['WMS_NEARLY_EMPTY_PCT']:
            continue
        for item in held:
            others = sorted((other for other in house.spots
                             if other is not spot and house.held[other.level.id]),
                            key = lambda other, product = item.product_id:
                            not house.holds(other, product))
            target = next((other for other in others
                           if house.room(other, item) + _EPSILON >= item.quantity), None)
            if target is not None:
                found.append((SuggestionKind.NEARLY_EMPTY, spot, target, item))
    return found


def suggestions(
    db: Session,
    client: str,
    warehouse_id: int
) -> SuggestionsResponse:
    '''
        The moves suggested for a warehouse.

        Args:
            db (Session): The database session.
            client (str): The company the token names.
            warehouse_id (int): The warehouse.

        Returns:
            SuggestionsResponse: Each with its origin, destination and quantity.

        Raises:
            RegisterNotFoundError: WAREHOUSE_NOT_FOUND.
    '''
    house = _load(db, client, warehouse_id)
    items = []
    origins, destinations = set(), set()
    for kind, origin, destination, item in (_consolidate(house) + _expiry_near_door(house)
                                            + _nearly_empty(house)):
        # A location either gives or takes: two suggestions never undo each other.
        if (origin.level.id in origins | destinations or destination.level.id in origins
                or house.room(destination, item) + _EPSILON < item.quantity):
            continue
        origins.add(origin.level.id)
        destinations.add(destination.level.id)
        # What this suggestion brings takes room from the next one into the same location.
        house.held[destination.level.id].append(item)
        items.append(_suggestion(house, kind, (origin, destination), item))
    return SuggestionsResponse(warehouse_id = warehouse_id, items = items)
