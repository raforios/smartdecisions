'''
    WMS Schemas: the report of receipts and dispatch orders between two
    dates, to compare with VENDER.

    The same documents answer by document, with their lines, and by product,
    with their totals; both in units, what VENDER sent next to what the
    warehouse did (placed or taken out). The inconsistencies of those days
    come with it: the resends the WMS did not apply, with their differences.
'''
from datetime import date, datetime
from enum import Enum

from pydantic import BaseModel, Field

from schemas.wms_direct import DirectKind
from schemas.wms_inbound import InboundError, LineDifference


class ReportError(str, Enum):
    '''
        Why a report was refused.
    '''
    DATES_REVERSED = 'DATES_REVERSED'


class ReportQuery(BaseModel):
    '''
        What a report asks for: the days, by VENDER's date, and the warehouse
        when only one.
    '''
    date_from: date
    date_to: date
    warehouse_id: int | None = Field(None, ge = 1)


class ReportLine(BaseModel):
    '''
        One line of a document in the report, in units.
    '''
    line_number: int
    sku: str
    name: str | None
    lot: str | None
    quantity: float = Field(..., description = 'What VENDER sent, in units.')
    quantity_done: float = Field(..., description = 'Placed (receipt) or taken out (order).')


class ReportDocument(BaseModel):
    '''
        A receipt or an order of the report, by VENDER's date.
    '''
    kind: DirectKind
    document_id: int
    vender_id: str | None
    direct: bool = Field(..., description = 'Registered in the WMS, not sent by VENDER.')
    initial_load: bool
    document_date: date
    warehouse_id: int | None
    vender_warehouse_code: str
    supplier_name: str
    customer_name: str | None
    status: str
    received_at: datetime
    lines: list[ReportLine]


class ReportProduct(BaseModel):
    '''
        A product's totals over the report's documents, in units.
    '''
    sku: str
    name: str | None
    received: float = Field(..., description = 'What the receipts brought.')
    placed: float
    ordered: float = Field(..., description = 'What the orders asked.')
    taken: float


class ReportInconsistency(BaseModel):
    '''
        A resend the WMS did not apply, with its differences.
    '''
    kind: DirectKind
    document_id: int
    vender_id: str | None
    reason: InboundError
    received_by: str | None
    received_at: datetime
    differences: list[LineDifference]


class MovementsReport(BaseModel):
    '''
        The receipts and orders between two dates, by document and by
        product, and the inconsistencies of those days.
    '''
    date_from: date
    date_to: date
    documents: list[ReportDocument]
    products: list[ReportProduct]
    inconsistencies: list[ReportInconsistency]
