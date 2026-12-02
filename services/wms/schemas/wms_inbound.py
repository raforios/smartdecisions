'''
    WMS Schemas: what VENDER describes (its suppliers, its warehouses and
    its catalog of products) and the receipts it sends
    (`docs/wms/contrato_api.md`, version 4).

    The messages come as VENDER writes them (`Id`, `warhouseCode`, `lote`,
    `SUPLIER`…) and are read here into our own names. Suppliers and products
    keep VENDER's id beside their code, so a code changed in VENDER reaches
    the same row. A receipt or an order is of one supplier and one warehouse,
    and names its products by SKU; a line that cannot enter is set aside
    with its reason while the rest enters.
'''
from dataclasses import dataclass
from datetime import date, datetime
from enum import Enum
from typing import Annotated, Any, Literal

from pydantic import AliasChoices, BaseModel, BeforeValidator, Field

from schemas.wms import as_upper

# How DETESIM's system writes a date: 20261112.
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


def _as_text(value: object) -> object:
    '''
        A code as text, trimmed, though VENDER may send it as a number
        (`"code": 1`); an empty one is no code.

        Args:
            value (object): What arrived.
    '''
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return str(int(value)) if float(value).is_integer() else str(value)
    if isinstance(value, str):
        return value.strip() or None
    return value


def _as_coordinate(value: object) -> object:
    '''
        A latitude or longitude, sent as text or number; empty or exactly 0
        is no point (`.claude/rules/datos.md`), never the Gulf of Guinea.

        Args:
            value (object): What arrived.
    '''
    text = _as_text(value)
    if not isinstance(text, str):
        return text
    try:
        return None if float(text) == 0 else float(text)
    except (TypeError, ValueError):
        return text


# A date in either form both systems write (both are accepted).
EitherDate = Annotated[date, BeforeValidator(_either_date)]
# The same, when it may be missing: an empty one is no date.
EitherDateOrNone = Annotated[date | None, BeforeValidator(_either_date)]
# A code, as text whatever VENDER sends.
Code = Annotated[str, BeforeValidator(_as_text), Field(min_length = 1, max_length = 40)]
Sku = Annotated[str, BeforeValidator(_as_text), Field(min_length = 1, max_length = 60)]
Coordinate = Annotated[float | None, BeforeValidator(_as_coordinate)]
VenderId = Annotated[int, Field(ge = 1, validation_alias = AliasChoices('Id', 'id', 'ID',
                                                                     'vender_id'))]
# A count of units or packages; what VENDER leaves out is none.
Count = Annotated[float, Field(ge = 0)]
# VENDER's id of a receipt or an order, as text whatever VENDER sends.
DocumentId = Annotated[str, BeforeValidator(_as_text), Field(
    min_length = 1, max_length = 60, validation_alias = AliasChoices('Id', 'id', 'ID',
                                                                    'vender_id'))]


class InboundError(str, Enum):
    '''
        Why a message, or a line of it, was refused.
    '''
    WAREHOUSE_NOT_FOUND = 'WAREHOUSE_NOT_FOUND'
    WAREHOUSE_NOT_FOR_SALE = 'WAREHOUSE_NOT_FOR_SALE'
    SUPPLIER_NOT_FOUND = 'SUPPLIER_NOT_FOUND'
    PRODUCT_NOT_IN_CATALOG = 'PRODUCT_NOT_IN_CATALOG'
    OTHER_SUPPLIER = 'OTHER_SUPPLIER'
    QUANTITY_REQUIRED = 'QUANTITY_REQUIRED'
    EXPIRY_MISMATCH = 'EXPIRY_MISMATCH'
    ID_REPEATED = 'ID_REPEATED'
    CODE_REPEATED = 'CODE_REPEATED'
    CODE_TAKEN = 'CODE_TAKEN'
    PRODUCT_DATA_INVALID = 'PRODUCT_DATA_INVALID'
    STOCK_RANGE_INVALID = 'STOCK_RANGE_INVALID'
    EMPTY_FILE = 'EMPTY_FILE'
    DUPLICATE_REQUEST = 'DUPLICATE_REQUEST'
    REQUEST_NOT_FOUND = 'REQUEST_NOT_FOUND'
    RESENT_WITH_DIFFERENCES = 'RESENT_WITH_DIFFERENCES'
    STOCK_ALREADY_TAKEN = 'STOCK_ALREADY_TAKEN'
    DOCUMENT_MISMATCH = 'DOCUMENT_MISMATCH'
    CONFIRMATION_REQUIRED = 'CONFIRMATION_REQUIRED'
    REPLACEMENT_REFUSED = 'REPLACEMENT_REFUSED'


class InboundStatus(str, Enum):
    '''
        Where a receipt stands: waiting for its warehouse to be in use,
        placed in part and waiting for room, or placed whole. REJECTED only
        answers a receipt refused whole or none of whose lines entered.
    '''
    RECEIVED = 'RECEIVED'
    IN_PROGRESS = 'IN_PROGRESS'
    COMPLETED = 'COMPLETED'
    REJECTED = 'REJECTED'


class LineRejected(BaseModel):
    '''
        A line, product, supplier or warehouse of a message that did not
        enter, and why.
    '''
    line_number: int = Field(..., description = 'Its place in the message, from 1.')
    code: str = Field(..., description = 'Its SKU or code, as it came.')
    reason: InboundError


class SupplierItemIn(BaseModel):
    '''
        A supplier as VENDER keeps it.
    '''
    vender_id: VenderId
    code: Code
    name: str = Field(..., min_length = 1, max_length = 120)


class SuppliersIn(BaseModel):
    '''
        VENDER's suppliers. `SUPLIER` is how VENDER writes the kind.
    '''
    kind: Annotated[Literal['SUPPLIER', 'SUPLIER'], BeforeValidator(as_upper)]
    items: list[SupplierItemIn] = Field(..., min_length = 1, max_length = 5000)


class VenderWarehouseItemIn(BaseModel):
    '''
        A warehouse as VENDER keeps it: `sale` false is one no order is
        served from (prizes, exchanges, expired…).
    '''
    vender_id: VenderId
    code: Code
    description: str = Field(..., min_length = 1, max_length = 120)
    lat: Coordinate = Field(None, ge = -90, le = 90)
    lng: Coordinate = Field(None, ge = -180, le = 180,
                            validation_alias = AliasChoices('lon', 'lng'))
    sale: bool


class VenderWarehousesIn(BaseModel):
    '''
        VENDER's warehouses.
    '''
    kind: Annotated[Literal['WAREHOUSE'], BeforeValidator(as_upper)]
    items: list[VenderWarehouseItemIn] = Field(..., min_length = 1, max_length = 1000)


class MastersAccepted(BaseModel):
    '''
        What a list of suppliers or warehouses did: how many were created
        and updated, and those set aside with their reason.
    '''
    created: int
    updated: int
    rejected: list[LineRejected]


def _measure(*names: str) -> Any:
    '''
        A measure of a presentation, read under any of the names VENDER uses.

        Args:
            names (str): The names, ours first.
    '''
    return Field(..., gt = 0, validation_alias = AliasChoices(*names))


class CatalogItemIn(BaseModel):
    '''
        A product of the catalog: its supplier by code, how many units its
        package holds, and the outer measures of the unit and the package
        (the same when `factor` is 1). VENDER sends the unit's both as
        `length_cm_uni` and as `length_cm`.
    '''
    vender_id: VenderId
    sku: Sku
    name: Annotated[str | None, BeforeValidator(_as_text)] = Field(
        None, max_length = 160, description = 'Kept as it was when not given.')
    supplier: Code
    factor: int = Field(..., ge = 1)
    barcode: Annotated[str | None, BeforeValidator(_as_text)] = Field(None, max_length = 40)
    length_cm_uni: float = _measure('length_cm_uni', 'length_cm')
    width_cm_uni: float = _measure('width_cm_uni', 'width_cm')
    height_cm_uni: float = _measure('height_cm_uni', 'height_cm')
    weight_kg_uni: float = _measure('weight_kg_uni', 'weight_kg')
    length_cm_pack: float = _measure('length_cm_pack')
    width_cm_pack: float = _measure('width_cm_pack')
    height_cm_pack: float = _measure('height_cm_pack')
    weight_kg_pack: float = _measure('weight_kg_pack')
    stock_min_uni: float | None = Field(None, ge = 0, validation_alias = AliasChoices(
        'stockMinUni', 'stock_min_uni'), description = 'The least stock to keep, in units.')
    stock_max_uni: float | None = Field(None, ge = 0, validation_alias = AliasChoices(
        'stockMaxUni', 'stock_max_uni'), description = 'The most stock to keep, in units.')


class CatalogIn(BaseModel):
    '''
        The client's catalog, always whole: what it no longer has is
        withdrawn.
    '''
    kind: Annotated[Literal['CATALOG'], BeforeValidator(as_upper)]
    items: list[CatalogItemIn] = Field(..., min_length = 1, max_length = 20000)


class CatalogFileIn(BaseModel):
    '''
        The catalog in the template the client filled, already uploaded to
        FILES: the endpoint receives its key, reads it and removes it.
    '''
    file_key: str = Field(..., min_length = 1, max_length = 300)


@dataclass(frozen = True)
class CatalogColumn:
    '''
        A column of the catalog template: the API field and the Spanish
        header the client reads.
    '''
    field: str
    header: str


# The template: one row per product, the whole catalog. The single definition
# of its columns; the reader and the template are derived from it.
CATALOG_COLUMNS: tuple[CatalogColumn, ...] = (
    CatalogColumn('vender_id', 'Id VENDER'),
    CatalogColumn('sku', 'SKU'),
    CatalogColumn('name', 'Nombre'),
    CatalogColumn('supplier', 'Proveedor'),
    CatalogColumn('factor', 'Factor'),
    CatalogColumn('barcode', 'Código de barras'),
    CatalogColumn('length_cm_uni', 'Largo unidad (cm)'),
    CatalogColumn('width_cm_uni', 'Ancho unidad (cm)'),
    CatalogColumn('height_cm_uni', 'Alto unidad (cm)'),
    CatalogColumn('weight_kg_uni', 'Peso unidad (kg)'),
    CatalogColumn('length_cm_pack', 'Largo paquete (cm)'),
    CatalogColumn('width_cm_pack', 'Ancho paquete (cm)'),
    CatalogColumn('height_cm_pack', 'Alto paquete (cm)'),
    CatalogColumn('weight_kg_pack', 'Peso paquete (kg)'),
    CatalogColumn('stock_min_uni', 'Stock mínimo (u.)'),
    CatalogColumn('stock_max_uni', 'Stock máximo (u.)')
)
CATALOG_HEADER_TO_FIELD: dict[str, str] = {column.header: column.field
                                           for column in CATALOG_COLUMNS}


class CatalogAccepted(BaseModel):
    '''
        What the catalog did.
    '''
    created: int
    updated: int
    withdrawn: int
    rejected: list[LineRejected]


class DocumentLineIn(BaseModel):
    '''
        One line of a receipt or an order: the product by its SKU, how many
        units and packages, its lot and the lot's expiry.
    '''
    sku: Sku
    units: Count = 0
    packages: Count = 0
    lot: Annotated[str | None, BeforeValidator(_as_text)] = Field(
        None, max_length = 60, validation_alias = AliasChoices('lote', 'lot'))
    expiry_date: EitherDateOrNone = Field(
        None, validation_alias = AliasChoices('expiration', 'expiry_date'))


class DocumentBody(BaseModel):
    '''
        What a receipt and an order share, whether VENDER sends it or the
        warehouse registers it directly: the date, the supplier and the
        warehouse by VENDER's codes, a description and the lines.
    '''
    document_date: EitherDate
    supplier: Code
    warehouse_code: Code = Field(..., validation_alias = AliasChoices(
        'warhouseCode', 'warehouseCode', 'warehouse_code'))
    description: str | None = Field(None, max_length = 500)
    items: list[DocumentLineIn] = Field(..., min_length = 1, max_length = 500)


class DocumentIn(DocumentBody):
    '''
        A receipt or an order as VENDER sends it: with VENDER's id of the
        document, unique per kind, which tells a resend from a new one.
    '''
    vender_id: DocumentId


@dataclass(frozen = True)
class DocumentMark:
    '''
        How a document is recorded: VENDER's id (none for a direct one until
        VENDER confirms it), whether it is the initial load, and whether the
        warehouse registered it directly.
    '''
    vender_id: str | None
    initial_load: bool = False
    direct: bool = False


class InboundIn(DocumentIn):
    '''
        A receipt from VENDER: goods of one supplier into one warehouse.
        `initial_load` marks what a warehouse that already works holds: it
        is not placed by itself, the walk registers where it stands.
    '''
    kind: Annotated[Literal['INGRESO'], BeforeValidator(as_upper)]
    initial_load: bool = Field(False, validation_alias = AliasChoices(
        'initial_load', 'initialLoad'))


class LineDifference(BaseModel):
    '''
        A product and lot whose quantity a resend changed, in units: what
        the document had and what the resend brings.
    '''
    sku: str
    lot: str | None
    quantity_recorded: float
    quantity_sent: float


class InboundAccepted(BaseModel):
    '''
        The immediate answer to VENDER: the lines that entered and those set
        aside, with the receipt's id to ask for its status; REJECTED with the
        reason when it was refused whole. A resend of the same id with other
        quantities replaces the receipt and says what changed.
    '''
    request_id: str | None
    status: InboundStatus
    lines_received: int
    lines_rejected: list[LineRejected]
    reason: InboundError | None = Field(None, description = (
        'Why it was refused whole; its lines are not checked then.'))
    replaced: bool = Field(False, description = 'A resend that replaced the receipt.')
    differences: list[LineDifference] = Field([], description = (
        'What a resend changed, or what it would have changed when refused.'))


class LineAsked(BaseModel):
    '''
        A line of a receipt or an order as VENDER sent it, and in units: the
        packages times the product's factor plus the units.
    '''
    sku: str
    name: str | None = Field(..., description = 'The product\'s name, when the catalog gives it.')
    lot: str | None
    units: float
    packages: float
    quantity: float = Field(..., description = 'In units.')


class LineProgress(LineAsked):
    '''
        A line of a receipt or an order and how far it went, in units.
    '''
    quantity_done: float = Field(..., description = 'In units.')


class ReplacementStatus(str, Enum):
    '''
        Where a replacement stands: waiting for the warehouse, applied to the
        receipt, or refused.
    '''
    PENDING = 'PENDING'
    APPLIED = 'APPLIED'
    REFUSED = 'REFUSED'


class ReplacementView(BaseModel):
    '''
        The last replacement of a receipt, as VENDER reads it in its status:
        where it stands and the differences it brings, by product and lot.
    '''
    status: ReplacementStatus
    sent_at: datetime
    decided_at: datetime | None
    differences: list[LineDifference]


class InboundStatusOut(BaseModel):
    '''
        Where a receipt stands, as VENDER reads it: never where it went.
    '''
    request_id: str
    supplier: str
    warehouse_code: str = Field(..., description = 'VENDER\'s code of the warehouse.')
    status: InboundStatus
    completed_at: datetime | None
    lines: list[LineProgress]
    replacement: ReplacementView | None = Field(None, description = (
        'The last resend with other quantities: PENDING until the warehouse confirms it, '
        'then APPLIED or REFUSED.'))


class ProductOut(BaseModel):
    '''
        A product of the client, with its supplier and its two presentations.
    '''
    product_id: int
    vender_id: int
    sku: str
    name: str | None = Field(..., description = 'The product\'s name, when the catalog gives it.')
    supplier_code: str
    supplier_name: str
    factor: int
    barcode: str | None
    length_cm_uni: float
    width_cm_uni: float
    height_cm_uni: float
    weight_kg_uni: float
    length_cm_pack: float
    width_cm_pack: float
    height_cm_pack: float
    weight_kg_pack: float
    stock_min_uni: float | None
    stock_max_uni: float | None
    active: bool


class ProductsResponse(BaseModel):
    '''
        The client's catalog.
    '''
    items: list[ProductOut]


class SupplierOut(BaseModel):
    '''
        A supplier of the client.
    '''
    supplier_id: int
    vender_id: int
    code: str
    name: str


class SuppliersResponse(BaseModel):
    '''
        The client's suppliers, by code.
    '''
    items: list[SupplierOut]


class VenderWarehouseOut(BaseModel):
    '''
        A warehouse of VENDER and the warehouse of the layout matched to it,
        if any.
    '''
    vender_warehouse_id: int
    vender_id: int
    code: str
    description: str
    lat: float | None
    lng: float | None
    sale: bool
    warehouse_id: int | None
    warehouse_code: str | None


class VenderWarehousesResponse(BaseModel):
    '''
        VENDER's warehouses of the client, by code.
    '''
    items: list[VenderWarehouseOut]


class PlacedPart(BaseModel):
    '''
        Where part of a receipt line went, in units.
    '''
    code: str
    label_id: str
    quantity: float


class InboundLineView(LineProgress):
    '''
        One line of a receipt as the warehouse sees it: where each part of
        it was placed. VENDER never reads this.
    '''
    line_number: int
    placements: list[PlacedPart]


class DocumentSummary(BaseModel):
    '''
        What the warehouse's lists of receipts and orders show of each: the
        warehouse of the layout once it ran there, and always VENDER's, with
        VENDER's id of the document (none on documents from before it).
    '''
    vender_id: str | None
    warehouse_id: int | None
    warehouse_code: str | None
    vender_warehouse_code: str
    vender_warehouse_name: str
    supplier_name: str
    document_date: date
    description: str | None
    received_at: datetime


class InboundSummary(DocumentSummary):
    '''
        A receipt as the warehouse lists it, to place it.
    '''
    request_id: str
    status: InboundStatus
    initial_load: bool = Field(False, description = 'What a warehouse that already works '
                                                    'holds: the walk places it, not the WMS.')
    lines: list[InboundLineView]


class InboundListResponse(BaseModel):
    '''
        The receipts, the latest first.
    '''
    items: list[InboundSummary]
