'''
    The shop's accounts payable: what its purchases owe their suppliers.

    A confirmed purchase order carries its payment plan, and each planned
    payment is a voucher: one for a purchase on the spot, one per instalment
    on credit. On the spot it is paid on receipt; on credit its vouchers come
    into force when the order closes, and are paid one by one with the
    supplier's invoice or receipt number. A delivery without an order brings
    its plan with it. What is still owed is never stored: it comes from the
    vouchers not yet paid.
'''
from datetime import date
from enum import Enum

from pydantic import BaseModel, Field

from schemas.billing import PaymentMethod
from schemas.billing_cash import AccountStatus, VoucherOut


class PayableError(str, Enum):
    '''
        Why an account payable or one of its vouchers could not be served.
    '''
    PAYABLE_NOT_FOUND = 'PAYABLE_NOT_FOUND'
    VOUCHER_NOT_FOUND = 'VOUCHER_NOT_FOUND'
    VOUCHER_NOT_DUE = 'VOUCHER_NOT_DUE'
    VOUCHER_ON_CREDIT = 'VOUCHER_ON_CREDIT'
    VOUCHER_NEEDS_DOCUMENT = 'VOUCHER_NEEDS_DOCUMENT'
    PAYMENTS_DUE = 'PAYMENTS_DUE'


class VoucherRef(BaseModel):
    '''
        One voucher: its account and its number in it.
    '''
    payable_id: str = Field(..., min_length = 1, max_length = 20)
    number: int = Field(..., ge = 1)


class VoucherPaymentIn(BaseModel):
    '''
        Paying a voucher whole, and closing it with the supplier's document.
    '''
    payment_method: PaymentMethod = Field(
        PaymentMethod.CASH, description = (
            "Cash by default, from the payer's open till; any other way needs the till open too. "
            'Never CREDIT.')
    )
    document_number: str = Field(
        ..., min_length = 1, max_length = 60, description = "The supplier's invoice or receipt."
    )


class VoucherPayment(BaseModel):
    '''
        One voucher and how it was paid.
    '''
    voucher: VoucherRef
    payment: VoucherPaymentIn


class PayableOut(BaseModel):
    '''
        One account payable, with its vouchers.
    '''
    payable_id: str
    purchase_order_id: str | None = Field(None, description = 'The order it was planned with.')
    purchase_id: str | None = Field(None, description = 'The delivery it came with, without order.')
    supplier_id: int | None = Field(None, description = 'Empty while its order has none.')
    supplier_name: str | None = None
    on_credit: bool
    status: AccountStatus
    amount: float = Field(..., description = 'What its vouchers add up to, cancelled excluded.')
    paid: float
    balance: float = Field(..., description = 'What its vouchers in force still owe.')
    vouchers: list[VoucherOut]
    created_at: str


class PayablesResponse(BaseModel):
    '''
        Accounts payable of the shop; filtered by supplier, what is owed to it.
    '''
    items: list[PayableOut]
    total: int
    balance: float = Field(..., description = 'What the listed accounts still owe.')


class DueVouchersResponse(BaseModel):
    '''
        The vouchers in force due today or earlier and not paid: the alert at
        the opening of a till.
    '''
    items: list[VoucherOut]
    total: float
    blocking: bool = Field(..., description = 'Some are DUE: no till opens until they leave it.')
    as_of: date
