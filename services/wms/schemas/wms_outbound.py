'''
    WMS Schemas: the dispatch orders VENDER sends and the guide the
    warehouse takes them out with (`docs/wms/contrato_api.md`, version 4).

    An order is accepted with the lines that can enter. VENDER already moved
    the stock, so what it asks for is taken out of its warehouse as soon as
    it arrives, the lot VENDER names first and then, if that lot is short,
    the oldest expiry of the others; the warehouse only follows the guide.
    What is not in stock yet waits while a receipt still brings it; an order
    that closes short is an inventory break, which the warehouse sees on the
    order and VENDER reads in its status.
'''
from datetime import date, datetime
from enum import Enum
from typing import Annotated, Literal

from pydantic import BaseModel, BeforeValidator, Field

from schemas.wms_inbound import (
    DocumentBody,
    DocumentId,
    DocumentSummary,
    EitherDateOrNone,
    InboundError,
    LineAsked,
    LineDifference,
    LineProgress,
    LineRejected
)
from schemas.wms import as_upper

# The reason VENDER reads when an order could not be served whole.
INVENTORY_BREAK = 'INVENTORY_BREAK'


class OutboundError(str, Enum):
    '''
        Why an order was not found.
    '''
    ORDER_NOT_FOUND = 'ORDER_NOT_FOUND'


class OutboundStatus(str, Enum):
    '''
        Where an order stands: waiting for its warehouse to be in use,
        taken out in part and waiting for a receipt that still brings the
        rest, taken out whole, or closed with a shortfall (an inventory
        break). REJECTED only answers an order refused whole or none of
        whose lines entered: nothing is recorded.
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


class OutboundBody(DocumentBody):
    '''
        A dispatch order: goods of one supplier out of one warehouse. The
        customer, route, truck and delivery date are kept when they come;
        nothing uses them for now.
    '''
    delivery_date: EitherDateOrNone = None
    customer: PartyIn | None = None
    route_code: str | None = Field(None, max_length = 40)
    truck_code: str | None = Field(None, max_length = 40)


class OutboundIn(OutboundBody):
    '''
        A dispatch order as VENDER sends it, with its id.
    '''
    vender_id: DocumentId
    kind: Annotated[Literal['SALIDA'], BeforeValidator(as_upper)]


class OutboundAccepted(BaseModel):
    '''
        The immediate answer to VENDER. An order is taken out as it arrives,
        so a resend of the same id is never applied: with other quantities
        it is refused and its differences are kept as an inconsistency.
    '''
    order_id: str | None
    status: OutboundStatus
    lines_received: int
    lines_rejected: list[LineRejected]
    reason: InboundError | None = Field(None, description = (
        'Why it was refused whole; its lines are not checked then.'))
    differences: list[LineDifference] = Field([], description = (
        'What a resend with other quantities would have changed.'))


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
    shortage: float = Field(..., description = 'What is not taken out yet: it waits for stock '
                            'while the order is open, an inventory break once it closes short.')
    other_lots: list[LotPart] = Field(..., description = 'Taken out of another lot.')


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
        A location the guide takes part of a line from, in units; while the
        initial load is walked, part may come from what is still to place,
        with no location (`to_place`, empty label and code).
    '''
    label_id: str
    code: str
    lot: str | None
    expiry_date: date | None
    quantity: float = Field(..., description = 'Taken from here.')
    to_place: bool = Field(False, description = 'From the initial load, not found yet.')


class OutboundLineView(LineAsked):
    '''
        One line of an order as the guide shows it: where each part comes from.
    '''
    line_number: int
    picked: float = Field(..., description = 'Taken out, in units.')
    shortage: float
    locations: list[PickLocation]


class OutboundSummary(DocumentSummary):
    '''
        An order as the warehouse lists it: its guide.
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
