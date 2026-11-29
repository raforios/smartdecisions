'''
    WMS Schemas: the warehouse's indicators between two dates.

    How full the warehouses are, by warehouse and by aisle; the receipts and
    the orders of those days (each receipt from VENDER a truck that unloads,
    each order a truck that loads), how long they took and how much of each
    order went out; the lots expired and about to expire; the
    inconsistencies by reason; and the movements each operator made.
'''
from datetime import date

from pydantic import BaseModel, Field

from schemas.wms import WarehouseStatus
from schemas.wms_inbound import InboundError


class AisleOccupancy(BaseModel):
    '''
        How full an aisle's locations are.
    '''
    aisle_number: int
    locations: int
    occupied: int
    used_volume_pct: float = Field(..., description = 'The average of its locations.')


class WarehouseOccupancy(BaseModel):
    '''
        How full a warehouse's locations are, and each aisle's.
    '''
    warehouse_id: int
    code: str
    name: str
    status: WarehouseStatus
    locations: int
    occupied: int
    used_volume_pct: float = Field(..., description = 'The average of its locations.')
    aisles: list[AisleOccupancy]


class DayCount(BaseModel):
    '''
        The documents of one day, by VENDER's date: trucks, the units sent or
        asked, and the units done (placed or taken out).
    '''
    day: date
    documents: int
    units: float
    done: float


class ReceiptIndicators(BaseModel):
    '''
        The receipts of the days: each one a truck that unloads. The initial
        load is not counted: it registers what already stood.
    '''
    documents: int
    units: float = Field(..., description = 'What VENDER sent, in units.')
    placed: float
    completed: int
    waiting: int = Field(..., description = 'Not placed whole yet.')
    average_hours: float | None = Field(..., description = 'From arrival to placed whole.')
    by_day: list[DayCount]


class OrderIndicators(BaseModel):
    '''
        The orders of the days: each one a truck that loads.
    '''
    documents: int
    units: float = Field(..., description = 'What VENDER asked, in units.')
    taken: float
    fill_rate_pct: float | None = Field(..., description = 'Taken out over asked.')
    completed: int
    short: int = Field(..., description = 'Closed with something missing.')
    average_hours: float | None = Field(..., description = 'From arrival to taken out whole.')
    by_day: list[DayCount]


class ExpiringLot(BaseModel):
    '''
        A lot held in a warehouse that expired or is about to.
    '''
    warehouse_code: str
    sku: str
    name: str | None
    lot: str
    expiry_date: date
    days_left: int = Field(..., description = 'Negative once expired.')
    quantity: float


class ReasonCount(BaseModel):
    '''
        How many inconsistencies of one reason.
    '''
    reason: InboundError
    count: int


class OperatorMoves(BaseModel):
    '''
        The movements an operator made: placing, picking and moving.
    '''
    user: str
    movements: int
    days: int = Field(..., description = 'Days with at least one movement.')
    per_day: float


class Indicators(BaseModel):
    '''
        The warehouse's indicators between two dates. How full and what
        expires is as of now; the rest, of those days.
    '''
    date_from: date
    date_to: date
    expiry_warning_days: int
    occupancy: list[WarehouseOccupancy]
    receipts: ReceiptIndicators
    orders: OrderIndicators
    expired: list[ExpiringLot]
    expiring: list[ExpiringLot]
    inconsistencies: list[ReasonCount]
    operators: list[OperatorMoves]
