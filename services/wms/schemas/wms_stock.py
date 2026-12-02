'''
    WMS Schemas: what each location holds and what ran by itself.

    Stock is never stored as a number: it is what the movements brought into
    a location minus what they took out. A location holds as many products
    and lots as the warehouse decides. How many more units of a product fit
    comes from the level's measures, what it already holds and its weight
    limit.
'''
from datetime import date, datetime
from enum import Enum

from pydantic import BaseModel, Field


class MovementKind(str, Enum):
    '''
        What a movement did: placed what arrived, moved it, took it out,
        corrected a count, or registered what the walk of an initial load
        found where it already stood.
    '''
    PUTAWAY = 'PUTAWAY'
    RELOCATE = 'RELOCATE'
    PICK = 'PICK'
    ADJUST = 'ADJUST'
    FOUND = 'FOUND'


class WaitingRun(BaseModel):
    '''
        What ran in a warehouse once it could: the receipts placed, whole or
        in part, and the orders taken out, the oldest first.
    '''
    warehouse_id: int
    receipts: int = Field(..., description = 'Receipts that placed something.')
    orders: int = Field(..., description = 'Orders that took something out.')
    waiting_room: int = Field(..., description = 'Receipts still waiting for room.')


class StockItem(BaseModel):
    '''
        A product and lot in a location, in units.
    '''
    sku: str
    name: str | None = Field(..., description = 'The product\'s name, when the catalog gives it.')
    supplier: str = Field(..., description = 'The product\'s supplier, by name.')
    lot: str | None
    expiry_date: date | None
    quantity: float


class ExpiryLight(str, Enum):
    '''
        How near a location's first lot is to expiring, against the company's
        two ranges: beyond the first, within it, or at or below the second
        (what already expired too).
    '''
    GREEN = 'GREEN'
    YELLOW = 'YELLOW'
    RED = 'RED'


class ExpiryRanges(BaseModel):
    '''
        The days that split the expiry lights of a company: more than
        `green_days` is green, from there down to above `red_days` yellow,
        `red_days` or less red.
    '''
    green_days: int = Field(..., ge = 1, description = 'More days than this to expire: green.')
    red_days: int = Field(..., ge = 0, description = 'This many days or fewer to expire: red.')


class ExpiryError(str, Enum):
    '''
        Why the expiry ranges were refused.
    '''
    RANGES_OUT_OF_ORDER = 'RANGES_OUT_OF_ORDER'


class LocationStock(BaseModel):
    '''
        What a location holds and how full it is by volume, and how near its
        first lot is to expiring.
    '''
    label_id: str
    code: str
    element_id: int
    level: int
    used_volume_pct: float
    expiry_light: ExpiryLight | None = Field(
        None, description = 'From the lot that expires first; none when no lot has a date.')
    items: list[StockItem]


class WarehouseStockOut(BaseModel):
    '''
        The locations of a warehouse that hold something, and the company's
        expiry ranges their lights come from.
    '''
    warehouse_id: int
    expiry_ranges: ExpiryRanges
    locations: list[LocationStock]


class MoveError(str, Enum):
    '''
        Why a move between locations was refused.
    '''
    LOCATION_NOT_FOUND = 'LOCATION_NOT_FOUND'
    EXCEEDS_CAPACITY = 'EXCEEDS_CAPACITY'
    SAME_LOCATION = 'SAME_LOCATION'
    STOCK_NOT_HERE = 'STOCK_NOT_HERE'
    VEHICLE_NOT_FOUND = 'VEHICLE_NOT_FOUND'
    PRODUCT_NOT_FOUND = 'PRODUCT_NOT_FOUND'


class MoveIn(BaseModel):
    '''
        Part of what a location holds, moved to another one.
    '''
    from_label: str = Field(..., min_length = 1, max_length = 36)
    to_label: str = Field(..., min_length = 1, max_length = 36)
    sku: str = Field(..., min_length = 1, max_length = 60)
    lot: str | None = Field(None, max_length = 60)
    quantity: float = Field(..., gt = 0, description = 'In units.')
    vehicle_id: int | None = Field(None, ge = 1, description = 'Moved with it: says the trips.')


class SwapIn(BaseModel):
    '''
        Two locations that exchange what they hold, straight from one to the
        other; each way is a movement.
    '''
    first_label: str = Field(..., min_length = 1, max_length = 36)
    second_label: str = Field(..., min_length = 1, max_length = 36)
    vehicle_id: int | None = Field(None, ge = 1, description = 'Moved with it: says the trips.')


class MovementOut(BaseModel):
    '''
        One movement of the kárdex, in units.
    '''
    movement_id: int
    kind: MovementKind
    sku: str
    name: str | None = Field(..., description = 'The product\'s name, when the catalog gives it.')
    lot: str | None
    quantity: float
    from_code: str | None
    to_code: str | None
    created_by: str
    created_at: datetime


class MovementsResponse(BaseModel):
    '''
        Movements, the latest first.
    '''
    items: list[MovementOut]


class MovesDone(MovementsResponse):
    '''
        The movements a move or a swap made and, made with a vehicle, how
        many trips it takes: the weight moved over what the vehicle carries.
    '''
    trips: int | None = None


class VehicleIn(BaseModel):
    '''
        A vehicle of a facility and how much it carries by weight.
    '''
    name: str = Field(..., min_length = 1, max_length = 60)
    capacity_kg: float = Field(..., gt = 0)


class VehicleOut(BaseModel):
    '''
        A vehicle in use.
    '''
    vehicle_id: int
    facility_id: int
    name: str
    capacity_kg: float
    created_by: str
    created_at: datetime


class VehiclesResponse(BaseModel):
    '''
        The vehicles of a facility, by name.
    '''
    items: list[VehicleOut]


class SuggestionKind(str, Enum):
    '''
        Why a move is suggested: a product and lot spread over
        several locations comes together; what expires first goes near the
        loading door and down to the lowest level; a nearly empty level is
        emptied into another.
    '''
    CONSOLIDATE = 'CONSOLIDATE'
    EXPIRY_NEAR_DOOR = 'EXPIRY_NEAR_DOOR'
    NEARLY_EMPTY = 'NEARLY_EMPTY'


class Suggestion(BaseModel):
    '''
        A move the warehouse may make or ignore: a product and lot, how much
        (in units), from where and to where.
    '''
    kind: SuggestionKind
    sku: str
    name: str | None = Field(..., description = 'The product\'s name, when the catalog gives it.')
    supplier: str = Field(..., description = 'The product\'s supplier, by name.')
    lot: str | None
    expiry_date: date | None
    quantity: float
    from_label: str
    from_code: str
    to_label: str
    to_code: str


class SuggestionsResponse(BaseModel):
    '''
        The moves suggested for a warehouse; each location is the origin of
        one at most.
    '''
    warehouse_id: int
    items: list[Suggestion]


class StockLevel(str, Enum):
    '''
        Where a product's available stock stands against its range: at or
        below its minimum, within the warning margin above it, inside the
        range, or above its maximum.
    '''
    BELOW_MIN = 'BELOW_MIN'
    NEAR_MIN = 'NEAR_MIN'
    NORMAL = 'NORMAL'
    ABOVE_MAX = 'ABOVE_MAX'


class ProductLevel(BaseModel):
    '''
        A product of a warehouse, its available stock in units (what it holds
        minus what orders set aside) and its level; no level when the
        catalog gives it no range.
    '''
    sku: str
    name: str | None = Field(..., description = 'The product\'s name, when the catalog gives it.')
    supplier: str
    available: float
    stock_min_uni: float | None
    stock_max_uni: float | None
    level: StockLevel | None


class StockLevelsOut(BaseModel):
    '''
        The stock levels of a warehouse's products. Only a warehouse for sale
        has them: one not for sale, or not matched to VENDER, answers none.
    '''
    warehouse_id: int
    for_sale: bool
    items: list[ProductLevel]
