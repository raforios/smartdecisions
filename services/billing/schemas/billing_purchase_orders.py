'''
    The shop's purchase orders.

    An order is born as a draft — by itself when a product falls below its
    minimum stock, or by hand — is adjusted (supplier, products, quantities)
    and confirmed, and is received in parts. What was received and what is
    pending come from the lots that point to its lines; they are not stored.
'''
from datetime import datetime
from enum import Enum

from pydantic import BaseModel, Field

from schemas.billing_inventory import PurchaseOrderOrigin, PurchaseOrderStatus


class PurchaseOrderError(str, Enum):
    '''
        Why a purchase order could not be served.
    '''
    ORDER_NOT_FOUND = 'ORDER_NOT_FOUND'
    ORDER_NOT_DRAFT = 'ORDER_NOT_DRAFT'
    ORDER_NOT_CONFIRMED = 'ORDER_NOT_CONFIRMED'
    ORDER_ALREADY_CANCELLED = 'ORDER_ALREADY_CANCELLED'
    ORDER_NEEDS_SUPPLIER = 'ORDER_NEEDS_SUPPLIER'
    ORDER_PRODUCT_REPEATED = 'ORDER_PRODUCT_REPEATED'
    ORDER_SUPPLIER_MISMATCH = 'ORDER_SUPPLIER_MISMATCH'
    ORDER_LINE_NOT_FOUND = 'ORDER_LINE_NOT_FOUND'
    ORDER_LINE_EXCEEDED = 'ORDER_LINE_EXCEEDED'


class OrderLineIn(BaseModel):
    '''
        What an order asks for of one product.
    '''
    sku: str = Field(..., min_length = 1, max_length = 40)
    quantity: float = Field(..., gt = 0)
    expected_unit_cost: float | None = Field(None, ge = 0)


class PurchaseOrderIn(BaseModel):
    '''
        An order by hand, or the adjustment of a draft.
    '''
    supplier_id: int | None = Field(None, description = 'Required to confirm.')
    notes: str | None = Field(None, max_length = 500)
    lines: list[OrderLineIn] = Field(..., min_length = 1)


class OrderLineOut(BaseModel):
    '''
        One line of an order, with what was received and what is pending.
    '''
    line_id: str
    sku: str
    description: str
    quantity: float
    received: float
    pending: float
    expected_unit_cost: float | None = None


class PurchaseOrderOut(BaseModel):
    '''
        One purchase order.
    '''
    order_id: str
    number: str
    branch_id: int
    supplier_id: int | None = None
    supplier_name: str | None = None
    origin: PurchaseOrderOrigin
    status: PurchaseOrderStatus
    notes: str | None = None
    lines: list[OrderLineOut]
    fully_received: bool
    created_by: str | None = None
    created_at: datetime
    confirmed_by: str | None = None
    confirmed_at: datetime | None = None


class PurchaseOrdersResponse(BaseModel):
    '''
        Purchase orders of the shop.
    '''
    items: list[PurchaseOrderOut]
    total: int
