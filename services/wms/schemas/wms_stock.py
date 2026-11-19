'''
    WMS Schemas: what each location holds and how a receipt is placed.

    Stock is never stored as a number: it is what the movements brought into
    a location minus what they took out. A location holds as many products
    and lots as the warehouse decides. How many more units of a product fit
    comes from the level's measures, what it already holds and its weight
    limit.
'''
from datetime import date, datetime
from enum import Enum

from pydantic import BaseModel, Field


class StockError(str, Enum):
    '''
        Why a placement was refused.
    '''
    LINE_NOT_FOUND = 'LINE_NOT_FOUND'
    LOCATION_NOT_FOUND = 'LOCATION_NOT_FOUND'
    REQUEST_CLOSED = 'REQUEST_CLOSED'
    EXCEEDS_PENDING = 'EXCEEDS_PENDING'
    EXCEEDS_CAPACITY = 'EXCEEDS_CAPACITY'


class MovementKind(str, Enum):
    '''
        What a movement did: placed what arrived, moved it, took it out, or
        corrected a count.
    '''
    PUTAWAY = 'PUTAWAY'
    RELOCATE = 'RELOCATE'
    PICK = 'PICK'
    ADJUST = 'ADJUST'


class LocationFit(BaseModel):
    '''
        A location and how much more of a line fits in it.
    '''
    label_id: str
    code: str
    warehouse_id: int
    fits: int = Field(..., description = 'In units.')
    holds_product: bool = Field(..., description = 'Whether it already holds this product.')


class Allocation(BaseModel):
    '''
        How much of a line goes to a location, in units.
    '''
    label_id: str = Field(..., min_length = 1, max_length = 36)
    quantity: float = Field(..., gt = 0)


class PlacementProposal(BaseModel):
    '''
        What the system proposes for a line: how much of it fits where it
        was dropped, and where the rest would go, nearest first. The
        warehouse decides.
    '''
    line_number: int
    pending: float = Field(..., description = 'Still to place, in units.')
    chosen: LocationFit | None
    fits_all: bool = Field(..., description = 'Whether the chosen location takes all of it.')
    proposal: list[Allocation] = Field(..., description = 'The chosen one first, then the nearest.')
    unplaced: float = Field(..., description = 'What the proposal could not find room for.')


class PlacementIn(BaseModel):
    '''
        Where the warehouse placed part or all of a line.
    '''
    line_number: int = Field(..., ge = 1)
    allocations: list[Allocation] = Field(..., min_length = 1, max_length = 50)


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


class LocationStock(BaseModel):
    '''
        What a location holds and how full it is by volume.
    '''
    label_id: str
    code: str
    element_id: int
    level: int
    used_volume_pct: float
    items: list[StockItem]


class WarehouseStockOut(BaseModel):
    '''
        The locations of a warehouse that hold something.
    '''
    warehouse_id: int
    locations: list[LocationStock]


class MoveError(str, Enum):
    '''
        Why a move between locations was refused.
    '''
    SAME_LOCATION = 'SAME_LOCATION'
    STOCK_NOT_HERE = 'STOCK_NOT_HERE'
    STOCK_RESERVED = 'STOCK_RESERVED'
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
        several locations comes together; what expires first comes down to
        the lowest level; a nearly empty level is emptied into another.
    '''
    CONSOLIDATE = 'CONSOLIDATE'
    EXPIRY_LOW = 'EXPIRY_LOW'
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
