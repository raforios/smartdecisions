'''
    The shop's purchase orders.

    An order is born as a draft — by itself when a product falls below its
    minimum stock, or by hand with any product of the catalogue — and is
    adjusted (supplier, products, quantities). Once agreed with the supplier
    it gets its delivery date and its payment plan — one payment on the spot,
    or instalments on credit — and is confirmed: each planned payment becomes
    a voucher of its account payable. It is received in parts and closes once
    everything arrived. What was received and what is pending come from the
    lots that point to its lines; they are not stored.
'''
from datetime import date, datetime
from enum import Enum

from pydantic import BaseModel, Field

from schemas.billing import InstallmentIn
from schemas.billing_cash import VoucherOut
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
    ORDER_NEEDS_DELIVERY_DATE = 'ORDER_NEEDS_DELIVERY_DATE'
    ORDER_NEEDS_PAYMENTS = 'ORDER_NEEDS_PAYMENTS'
    ORDER_SINGLE_PAYMENT_ON_DELIVERY = 'ORDER_SINGLE_PAYMENT_ON_DELIVERY'
    ORDER_PAYMENT_BEFORE_DELIVERY = 'ORDER_PAYMENT_BEFORE_DELIVERY'
    ORDER_PARTLY_RECEIVED_ON_CREDIT = 'ORDER_PARTLY_RECEIVED_ON_CREDIT'
    ORDER_PAYMENT_MISMATCH = 'ORDER_PAYMENT_MISMATCH'
    ORDER_HAS_ITS_PLAN = 'ORDER_HAS_ITS_PLAN'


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
    delivery_date: date | None = Field(None, description = 'Agreed with the supplier; to confirm.')
    on_credit: bool = Field(False, description = 'Paid in instalments; otherwise on delivery.')
    payments: list[InstallmentIn] = Field(
        default_factory = list, description = (
            'The plan, required to confirm: on the spot, one payment due on the delivery date; '
            'on credit, the instalments in order, none before delivery.')
    )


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
    delivery_date: date | None = None
    on_credit: bool
    payable_id: str | None = Field(None, description = 'Its account payable, once planned.')
    vouchers: list[VoucherOut] = Field(
        default_factory = list, description = 'The planned payments, SCHEDULED until in force.'
    )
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
