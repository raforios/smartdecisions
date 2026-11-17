'''
    WMS Schemas: the client's catalog of products and the receipts VENDER
    sends (`docs/wms/contrato_api.md`, version 3).

    The catalog comes first, whole, and then only its changes (Rafael,
    17-nov-2026); a receipt or an order names its products by SKU, and a
    line whose product is not in the catalog is set aside with its reason
    while the rest enters. VENDER knows the client (its technical user's
    token), the city and the quantities; it never knows the warehouses. A
    receipt waits in the city's facilities until the warehouse places it.
'''
from dataclasses import dataclass
from datetime import date, datetime
from enum import Enum
from typing import Annotated

from pydantic import BaseModel, BeforeValidator, Field

# How DETESIM's system writes a date: 20261112 (Rafael, 16-nov-2026).
COMPACT_DATE_LENGTH = 8


def _either_date(value: object) -> object:
    '''
        Takes a date as DETESIM's system writes it (`20261112`) or as the
        contract always did (`2026-11-12`); an empty one is no date.

        Args:
            value (object): What arrived.
    '''
    if not isinstance(value, str):
        return value
    text = value.strip()
    if not text:
        return None
    if len(text) == COMPACT_DATE_LENGTH and text.isdigit():
        return f'{text[:4]}-{text[4:6]}-{text[6:]}'
    return text


# A date in either form both systems write (Rafael, 17-nov-2026: both are accepted).
EitherDate = Annotated[date, BeforeValidator(_either_date)]
# The same, when it may be missing: an empty one is no date.
EitherDateOrNone = Annotated[date | None, BeforeValidator(_either_date)]


class InboundError(str, Enum):
    '''
        Why a receipt or a product was refused.
    '''
    CITY_NOT_FOUND = 'CITY_NOT_FOUND'
    UNKNOWN_UNIT = 'UNKNOWN_UNIT'
    PRODUCT_NOT_IN_CATALOG = 'PRODUCT_NOT_IN_CATALOG'
    LOT_REQUIRED = 'LOT_REQUIRED'
    EXPIRY_REQUIRED = 'EXPIRY_REQUIRED'
    PRODUCT_DATA_REQUIRED = 'PRODUCT_DATA_REQUIRED'
    SKU_REPEATED = 'SKU_REPEATED'
    PRODUCT_NOT_FOUND = 'PRODUCT_NOT_FOUND'
    PRODUCT_DATA_INVALID = 'PRODUCT_DATA_INVALID'
    EMPTY_FILE = 'EMPTY_FILE'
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


class CatalogItemIn(BaseModel):
    '''
        A product of the catalog with all its presentations, or its
        withdrawal (`active` false: only the SKU is needed). The base unit is
        the presentation of factor 1. A product withdrawn is never deleted:
        what it left in stock is still dispatched.
    '''
    sku: str = Field(..., min_length = 1, max_length = 60)
    active: bool = Field(True, description = 'False withdraws it from the catalog.')
    description: str | None = Field(None, min_length = 1, max_length = 200)
    category: str | None = Field(None, max_length = 80)
    brand: str | None = Field(None, max_length = 80)
    tracks_lot: bool | None = None
    tracks_expiry: bool | None = None
    presentations: list[PresentationIn] = Field([], max_length = 10)


class CatalogIn(BaseModel):
    '''
        The client's catalog: the first time whole, then only what changes
        (new products, withdrawals and corrections).
    '''
    document_date: EitherDate
    items: list[CatalogItemIn] = Field(..., min_length = 1, max_length = 5000)


class CatalogFileIn(BaseModel):
    '''
        A catalog the client filled in the template and uploaded through
        FILES: the endpoint receives its key, reads it and removes it.
    '''
    file_key: str = Field(..., min_length = 1, max_length = 300)
    document_date: EitherDate


@dataclass(frozen = True)
class CatalogColumn:
    '''
        A column of the catalog template: the API field and the Spanish
        header the client reads.
    '''
    field: str
    header: str


# The template: one row per presentation, the product's data repeated on each
# (a withdrawal is one row with its code and «No» under «Activo»). The single
# definition of its columns; the reader and the template are derived from it.
CATALOG_COLUMNS: tuple[CatalogColumn, ...] = (
    CatalogColumn('sku', 'Código'),
    CatalogColumn('description', 'Descripción'),
    CatalogColumn('category', 'Categoría'),
    CatalogColumn('brand', 'Marca'),
    CatalogColumn('tracks_lot', 'Controla lote'),
    CatalogColumn('tracks_expiry', 'Controla vencimiento'),
    CatalogColumn('active', 'Activo'),
    CatalogColumn('unit', 'Presentación'),
    CatalogColumn('factor', 'Factor'),
    CatalogColumn('barcode', 'Código de barras'),
    CatalogColumn('length_cm', 'Largo (cm)'),
    CatalogColumn('width_cm', 'Ancho (cm)'),
    CatalogColumn('height_cm', 'Alto (cm)'),
    CatalogColumn('weight_kg', 'Peso (kg)')
)
CATALOG_HEADER_TO_FIELD: dict[str, str] = {column.header: column.field
                                           for column in CATALOG_COLUMNS}
# The words the client writes under «Controla lote», «Controla vencimiento» and «Activo».
YES_NO_LABELS: dict[str, bool] = {'sí': True, 'si': True, 'no': False}


class LineRejected(BaseModel):
    '''
        A line or a product set aside, with its reason; the rest entered.
    '''
    line_number: int = Field(..., description = 'Its place in the message, from 1.')
    sku: str
    reason: InboundError


class CatalogAccepted(BaseModel):
    '''
        What the catalog took from a message.
    '''
    created: int
    updated: int
    withdrawn: int
    rejected: list[LineRejected]


class InboundLineIn(BaseModel):
    '''
        One line of a receipt: the product by its SKU, in which presentation,
        how much, and of which lot. Lot and expiry are required for the
        products that track them.
    '''
    sku: str = Field(..., min_length = 1, max_length = 60)
    unit: str = Field(..., min_length = 1, max_length = 20)
    quantity: float = Field(..., gt = 0)
    lot: str | None = Field(None, max_length = 60)
    production_date: EitherDateOrNone = None
    expiry_date: EitherDateOrNone = None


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
    document_date: EitherDate
    supplier: PartyIn | None = None
    lines: list[InboundLineIn] = Field(..., min_length = 1, max_length = 500)


class InboundAccepted(BaseModel):
    '''
        The immediate answer to VENDER: the lines that entered and those set
        aside. With none entering nothing is recorded (REJECTED, no id).
    '''
    request_id: str | None
    status: InboundStatus
    lines_received: int
    lines_rejected: list[LineRejected]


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
    active: bool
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
