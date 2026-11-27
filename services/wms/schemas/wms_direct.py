'''
    WMS Schemas: the receipts and orders the warehouse registers directly
    when VENDER cannot be reached, and how VENDER reads them and confirms
    each with its own id.

    A direct document is written with the same fields VENDER sends
    (`DocumentBody` and `OutboundBody`), without VENDER's id: it waits
    «pending» until VENDER records it on its side and confirms it here with
    the id it gave it. From then on it is one more of VENDER's documents: if
    VENDER sends it again with that id, it is a resend, never a new one.
'''
from datetime import date, datetime
from enum import Enum
from typing import Annotated

from pydantic import BaseModel, BeforeValidator, Field

from schemas.wms import as_upper
from schemas.wms_inbound import DocumentId


class DirectKind(str, Enum):
    '''
        The kind of a direct document: a receipt or a dispatch order.
    '''
    RECEIPT = 'RECEIPT'
    ORDER = 'ORDER'


# VENDER names the kinds of its documents in its own words (`kind` of its
# messages): a confirmation may name them either way.
_VENDER_KINDS = {'INGRESO': 'RECEIPT', 'SALIDA': 'ORDER'}


def _as_kind(value: object) -> object:
    '''
        A kind as VENDER or the contract writes it, in capitals.

        Args:
            value (object): What arrived.
    '''
    text = as_upper(value)
    return _VENDER_KINDS.get(text, text) if isinstance(text, str) else text


class DirectError(str, Enum):
    '''
        Why a confirmation was refused.
    '''
    DOCUMENT_NOT_FOUND = 'DOCUMENT_NOT_FOUND'
    ALREADY_CONFIRMED = 'ALREADY_CONFIRMED'
    ID_TAKEN = 'ID_TAKEN'


class PendingLine(BaseModel):
    '''
        One line of a direct document, as VENDER would have sent it.
    '''
    line_number: int
    sku: str
    name: str | None = Field(..., description = 'The product\'s name, when the catalog gives it.')
    lot: str | None
    expiry_date: date | None
    units: float
    packages: float


class PendingDocument(BaseModel):
    '''
        A direct document VENDER has not confirmed yet: the warehouse's id of
        it, with what VENDER needs to record it.
    '''
    kind: DirectKind
    document_id: int = Field(..., description = 'The WMS\'s id, which the confirmation names.')
    document_date: date
    supplier: str = Field(..., description = 'VENDER\'s code of the supplier.')
    warehouse_code: str = Field(..., description = 'VENDER\'s code of the warehouse.')
    description: str | None
    delivery_date: date | None
    customer_code: str | None
    customer_name: str | None
    route_code: str | None
    truck_code: str | None
    registered_by: str | None
    registered_at: datetime
    lines: list[PendingLine]


class PendingResponse(BaseModel):
    '''
        The direct documents VENDER has not confirmed, the oldest first.
    '''
    items: list[PendingDocument]


class ConfirmIn(BaseModel):
    '''
        VENDER's confirmation of a direct document: which one, and the id
        VENDER gave it.
    '''
    kind: Annotated[DirectKind, BeforeValidator(_as_kind)]
    document_id: int = Field(..., ge = 1)
    vender_id: DocumentId


class ConfirmOut(BaseModel):
    '''
        A direct document confirmed: from now on it is VENDER's, by its id.
    '''
    kind: DirectKind
    document_id: int
    vender_id: str
