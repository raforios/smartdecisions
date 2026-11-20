'''
    WMS Schemas: the dispatch orders VENDER sends and how the warehouse
    picks them (`docs/wms/contrato_api.md`, version 4).

    An order is accepted with the lines that can enter: what it asks for is
    set aside in its warehouse as soon as it arrives, the lot VENDER names
    first and then, if that lot is short, the oldest expiry of the others.
    What cannot be set aside is an inventory break:
    one of the two systems or someone failed. The warehouse sees it on the order; VENDER reads it in
    the order's status. The pick is recorded product by product, like a
    shopping list.
'''
from datetime import date, datetime
from enum import Enum
from typing import Annotated, Literal

from pydantic import BaseModel, BeforeValidator, Field

from schemas.wms_inbound import (
    DocumentIn,
    DocumentSummary,
    EitherDateOrNone,
    InboundError,
    LineAsked,
    LineProgress,
    LineRejected
)
from schemas.wms import as_upper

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
    LOCATION_NOT_FOUND = 'LOCATION_NOT_FOUND'
    LOCATION_LACKS_PRODUCT = 'LOCATION_LACKS_PRODUCT'


class OutboundStatus(str, Enum):
    '''
        Where an order stands: received, being picked, picked whole, or
        picked with a shortfall (an inventory break). REJECTED only answers
        an order refused whole or none of whose lines entered: nothing is
        recorded.
    '''
    RECEIVED = 'RECEIVED'
    IN_PROGRESS = 'IN_PROGRESS'
    COMPLETED = 'COMPLETED'
    SHORT = 'SHORT'
    REJECTED = 'REJECTED'


class PartyIn(BaseModel):
    '''
        A customer, by its code and name in VENDER.
    '''
    code: str | None = Field(None, max_length = 40)
    name: str | None = Field(None, max_length = 120)


class OutboundIn(DocumentIn):
    '''
        A dispatch order from VENDER: goods of one supplier out of one
        warehouse. The customer, route, truck and delivery date are kept
        when they come; nothing uses them for now.
    '''
    kind: Annotated[Literal['SALIDA'], BeforeValidator(as_upper)]
    delivery_date: EitherDateOrNone = None
    customer: PartyIn | None = None
    route_code: str | None = Field(None, max_length = 40)
    truck_code: str | None = Field(None, max_length = 40)


class OutboundAccepted(BaseModel):
    '''
        The immediate answer to VENDER.
    '''
    order_id: str | None
    status: OutboundStatus
    lines_received: int
    lines_rejected: list[LineRejected]
    reason: InboundError | None = Field(None, description = (
        'Why it was refused whole; its lines are not checked then.'))


class LotPart(BaseModel):
    '''
        What was set aside of a lot other than the one VENDER asked for, in
        units: its lot was short and another one has it (no inventory break
        while there is stock to serve).
    '''
    lot: str | None
    expiry_date: date | None
    quantity: float


class OutboundLineStatus(LineProgress):
    '''
        One line of an order as VENDER reads it, in units.
    '''
    shortage: float = Field(..., description = 'What is not set aside yet: it waits for stock '
                            'while the order is open, an inventory break once it closes short.')
    other_lots: list[LotPart] = Field(..., description = 'Set aside of another lot.')


class OutboundStatusOut(BaseModel):
    '''
        Where an order stands, as VENDER reads it: never where it came from.
    '''
    order_id: str
    supplier: str
    warehouse_code: str = Field(..., description = 'VENDER\'s code of the warehouse.')
    status: OutboundStatus
    reason: str | None = Field(None, description = 'INVENTORY_BREAK when the order closed short.')
    completed_at: datetime | None
    lines: list[OutboundLineStatus]


class PickLocation(BaseModel):
    '''
        A location a line is picked from, in units.
    '''
    label_id: str
    code: str
    lot: str | None
    expiry_date: date | None
    quantity: float = Field(..., description = 'Set aside here.')
    picked: float


class OutboundLineView(LineAsked):
    '''
        One line of an order as the warehouse picks it: where each part is.
    '''
    line_number: int
    picked: float
    shortage: float
    locations: list[PickLocation]


class OutboundSummary(DocumentSummary):
    '''
        An order as the warehouse lists it, to pick it.
    '''
    order_id: str
    status: OutboundStatus
    inventory_break: bool
    lines: list[OutboundLineView]


class OutboundListResponse(BaseModel):
    '''
        The orders, the latest first.
    '''
    items: list[OutboundSummary]


class PickIn(BaseModel):
    '''
        A product of the order taken out, like a line of a shopping list:
        everything set aside for it unless a smaller quantity is given. The
        warehouse may take it from a location other than those set aside,
        named by its label or its code, when that location holds it free.
    '''
    line_number: int = Field(..., ge = 1)
    quantity: float | None = Field(None, gt = 0, description = 'In units.')
    from_location: str | None = Field(None, min_length = 1, max_length = 36,
                                      description = 'The label or code it was taken from.')
