'''
    WMS Schemas: the products VENDER describes and the receipts it sends
    (`docs/wms/contrato_api.md`, version 2).

    VENDER knows the client (its technical user's token), the city and the
    quantities; it never knows the warehouses. A receipt waits in the city's
    facilities until the warehouse places it.
'''
from datetime import date, datetime
from enum import Enum

from pydantic import BaseModel, Field


class InboundError(str, Enum):
    '''
        Why a receipt or a product was refused.
    '''
    CITY_NOT_FOUND = 'CITY_NOT_FOUND'
    UNKNOWN_UNIT = 'UNKNOWN_UNIT'
    DUPLICATE_REQUEST = 'DUPLICATE_REQUEST'
    IDEMPOTENCY_KEY_REQUIRED = 'IDEMPOTENCY_KEY_REQUIRED'
    REQUEST_NOT_FOUND = 'REQUEST_NOT_FOUND'


class InboundKind(str, Enum):
    '''
        The initial load of a warehouse, or goods that arrive.
    '''
    INITIAL = 'INITIAL'
    RECEIPT = 'RECEIPT'


class InboundStatus(str, Enum):
    '''
        Where a receipt stands.
    '''
    RECEIVED = 'RECEIVED'
    IN_PROGRESS = 'IN_PROGRESS'
    COMPLETED = 'COMPLETED'
    REJECTED = 'REJECTED'


class PresentationIn(BaseModel):
    '''
        One presentation of a product with its outer measures.
    '''
    unit: str = Field(..., min_length = 1, max_length = 20, description = 'UNIDAD, CAJA, SACO…')
    factor: float = Field(..., gt = 0, description = 'How many base units it holds.')
    barcode: str | None = Field(None, max_length = 40)
    length_cm: float = Field(..., gt = 0)
    width_cm: float = Field(..., gt = 0)
    height_cm: float = Field(..., gt = 0)
    weight_kg: float = Field(..., gt = 0)


class ProductIn(BaseModel):
    '''
        A product as VENDER describes it, with all its presentations.
    '''
    sku: str = Field(..., min_length = 1, max_length = 60)
    description: str = Field(..., min_length = 1, max_length = 200)
    category: str | None = Field(None, max_length = 80)
    brand: str | None = Field(None, max_length = 80)
    tracks_lot: bool
    tracks_expiry: bool
    base_unit: str = Field(..., min_length = 1, max_length = 20)
    presentations: list[PresentationIn] = Field(..., min_length = 1, max_length = 10)


class InboundLineIn(BaseModel):
    '''
        One line of a receipt: the product, in which presentation, how
        much, and of which lot.
    '''
    product: ProductIn
    unit: str = Field(..., min_length = 1, max_length = 20)
    quantity: float = Field(..., gt = 0)
    lot: str | None = Field(None, max_length = 60)
    production_date: date | None = None
    expiry_date: date | None = None


class PartyIn(BaseModel):
    '''
        A supplier or a customer as VENDER names it.
    '''
    code: str | None = Field(None, max_length = 40)
    name: str | None = Field(None, max_length = 120)


class InboundIn(BaseModel):
    '''
        A receipt from VENDER: the initial load or goods that arrive.
    '''
    kind: InboundKind
    city: str = Field(..., min_length = 1, max_length = 80)
    reference: str = Field(..., min_length = 1, max_length = 60)
    document_date: date
    supplier: PartyIn | None = None
    lines: list[InboundLineIn] = Field(..., min_length = 1, max_length = 500)


class InboundAccepted(BaseModel):
    '''
        The immediate answer to VENDER.
    '''
    request_id: str
    status: InboundStatus
    lines_received: int


class LineProgress(BaseModel):
    '''
        One line of a receipt or an order, in its presentation, and how much
        of it was done (placed or picked).
    '''
    sku: str
    lot: str | None
    unit: str
    quantity: float
    quantity_done: float


class InboundLineStatus(LineProgress):
    '''
        One line of a receipt and how much of it was placed.
    '''


class InboundStatusOut(BaseModel):
    '''
        Where a receipt stands, as VENDER reads it: never where it went.
    '''
    request_id: str
    reference: str
    status: InboundStatus
    completed_at: datetime | None
    lines: list[InboundLineStatus]


class PresentationOut(PresentationIn):
    '''
        A presentation as stored.
    '''


class ProductOut(BaseModel):
    '''
        A product as stored, with its presentations.
    '''
    product_id: int
    sku: str
    description: str
    category: str | None
    brand: str | None
    tracks_lot: bool
    tracks_expiry: bool
    base_unit: str
    presentations: list[PresentationOut]


class ProductsResponse(BaseModel):
    '''
        The client's products.
    '''
    items: list[ProductOut]


class PlacedPart(BaseModel):
    '''
        Where part of a receipt line went, in the line's presentation.
    '''
    code: str
    label_id: str
    quantity: float


class InboundLineView(InboundLineStatus):
    '''
        One line of a receipt as the warehouse sees it: the product and
        where each part of it was placed. VENDER never reads this.
    '''
    line_number: int
    description: str
    placements: list[PlacedPart]


class InboundSummary(BaseModel):
    '''
        A receipt as the warehouse lists it, to place it.
    '''
    request_id: str
    kind: InboundKind
    city: str
    reference: str
    document_date: date
    supplier_name: str | None
    status: InboundStatus
    received_at: datetime
    lines: list[InboundLineView]


class InboundListResponse(BaseModel):
    '''
        The receipts of a city, the latest first.
    '''
    items: list[InboundSummary]
