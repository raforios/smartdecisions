'''
    WMS Schemas: the dispatch orders VENDER sends and how the warehouse
    picks them (`docs/wms/contrato_api.md`).

    An order is always accepted: what it asks for is set aside in its
    locations, oldest expiry first, as soon as it arrives. What cannot be set
    aside is an inventory break (Rafael, 13-nov-2026): one of the two systems
    or someone failed. The warehouse sees it on the order; VENDER reads it in
    the order's status. The pick is recorded product by product, like a
    shopping list.
'''
from datetime import date, datetime
from enum import Enum

from pydantic import BaseModel, Field

from schemas.wms_inbound import EitherDate, EitherDateOrNone, LineProgress, LineRejected, PartyIn

# The reason VENDER reads when an order could not be served whole.
INVENTORY_BREAK = 'INVENTORY_BREAK'


class OutboundError(str, Enum):
    '''
        Why a pick was refused.
    '''
    ORDER_NOT_FOUND = 'ORDER_NOT_FOUND'
    ORDER_LINE_NOT_FOUND = 'ORDER_LINE_NOT_FOUND'
    ORDER_CLOSED = 'ORDER_CLOSED'
    PICK_EXCEEDS_RESERVED = 'PICK_EXCEEDS_RESERVED'


class OutboundStatus(str, Enum):
    '''
        Where an order stands: received, being picked, picked whole, or
        picked with a shortfall (an inventory break). REJECTED only answers
        an order none of whose lines entered: nothing is recorded.
    '''
    RECEIVED = 'RECEIVED'
    IN_PROGRESS = 'IN_PROGRESS'
    COMPLETED = 'COMPLETED'
    SHORT = 'SHORT'
    REJECTED = 'REJECTED'


class OutboundLineIn(BaseModel):
    '''
        One line of an order: the product by its SKU, in which presentation,
        how much, and the lot when VENDER names one.
    '''
    sku: str = Field(..., min_length = 1, max_length = 60)
    unit: str = Field(..., min_length = 1, max_length = 20)
    quantity: float = Field(..., gt = 0)
    lot: str | None = Field(None, max_length = 60)


class OutboundIn(BaseModel):
    '''
        A dispatch order from VENDER.
    '''
    city: str = Field(..., min_length = 1, max_length = 80)
    order_number: str = Field(..., min_length = 1, max_length = 60)
    document_date: EitherDate
    delivery_date: EitherDateOrNone = None
    customer: PartyIn | None = None
    route_code: str | None = Field(None, max_length = 40)
    truck_code: str | None = Field(None, max_length = 40)
    lines: list[OutboundLineIn] = Field(..., min_length = 1, max_length = 500)


class OutboundAccepted(BaseModel):
    '''
        The immediate answer to VENDER.
    '''
    order_id: str | None
    status: OutboundStatus
    lines_received: int
    lines_rejected: list[LineRejected]


class OutboundLineStatus(LineProgress):
    '''
        One line of an order as VENDER reads it, in its presentation.
    '''
    shortage: float = Field(..., description = 'What could not be set aside: an inventory break.')


class OutboundStatusOut(BaseModel):
    '''
        Where an order stands, as VENDER reads it: never where it came from.
    '''
    order_id: str
    order_number: str
    status: OutboundStatus
    reason: str | None = Field(None, description = 'INVENTORY_BREAK when a line fell short.')
    completed_at: datetime | None
    lines: list[OutboundLineStatus]


class PickLocation(BaseModel):
    '''
        A location a line is picked from, in the line's presentation.
    '''
    label_id: str
    code: str
    lot: str | None
    expiry_date: date | None
    quantity: float = Field(..., description = 'Set aside here.')
    picked: float


class OutboundLineView(BaseModel):
    '''
        One line of an order as the warehouse picks it: where each part is.
    '''
    line_number: int
    sku: str
    description: str | None
    unit: str
    quantity: float
    lot: str | None
    picked: float
    shortage: float
    locations: list[PickLocation]


class OutboundSummary(BaseModel):
    '''
        An order as the warehouse lists it, to pick it.
    '''
    order_id: str
    order_number: str
    city: str
    customer_name: str | None
    route_code: str | None
    truck_code: str | None
    delivery_date: date | None
    status: OutboundStatus
    inventory_break: bool
    received_at: datetime
    lines: list[OutboundLineView]


class OutboundListResponse(BaseModel):
    '''
        The orders of a city, the latest first.
    '''
    items: list[OutboundSummary]


class PickIn(BaseModel):
    '''
        A product of the order taken out, like a line of a shopping list:
        everything set aside for it unless a smaller quantity is given.
    '''
    line_number: int = Field(..., ge = 1)
    quantity: float | None = Field(None, gt = 0, description = 'In the line\'s presentation.')
