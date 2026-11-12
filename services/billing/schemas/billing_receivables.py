'''
    The shop's accounts receivable: the sales left to pay later.

    The part of a sale on credit is its CREDIT payment; the account hangs from
    the sale, is split in instalments with their due dates, and each
    instalment is collected at a till, in one or several collections. What is
    still owed is never stored: it comes from the instalments and their
    active collections. A customer's statement is their accounts.
'''
from datetime import date
from enum import Enum

from pydantic import BaseModel, Field

from schemas.billing import PaymentMethod
from schemas.billing_cash import AccountStatus, MovementStatus


class ReceivableError(str, Enum):
    '''
        Why a sale on credit or a collection could not be served.
    '''
    CREDIT_NEEDS_INSTALLMENTS = 'CREDIT_NEEDS_INSTALLMENTS'
    CREDIT_NEEDS_CUSTOMER = 'CREDIT_NEEDS_CUSTOMER'
    INSTALLMENTS_WITHOUT_CREDIT = 'INSTALLMENTS_WITHOUT_CREDIT'
    INSTALLMENTS_DO_NOT_ADD_UP = 'INSTALLMENTS_DO_NOT_ADD_UP'
    INSTALLMENTS_OUT_OF_ORDER = 'INSTALLMENTS_OUT_OF_ORDER'
    INSTALLMENT_DUE_IN_THE_PAST = 'INSTALLMENT_DUE_IN_THE_PAST'
    RECEIVABLE_NOT_FOUND = 'RECEIVABLE_NOT_FOUND'
    RECEIVABLE_NOT_OPEN = 'RECEIVABLE_NOT_OPEN'
    INSTALLMENT_NOT_FOUND = 'INSTALLMENT_NOT_FOUND'
    COLLECTION_EXCEEDS_BALANCE = 'COLLECTION_EXCEEDS_BALANCE'
    COLLECTION_ON_CREDIT = 'COLLECTION_ON_CREDIT'
    COLLECTION_NOT_FOUND = 'COLLECTION_NOT_FOUND'
    SALE_HAS_COLLECTIONS = 'SALE_HAS_COLLECTIONS'
    RETURN_ON_CREDIT_SALE = 'RETURN_ON_CREDIT_SALE'


class CollectionIn(BaseModel):
    '''
        Money collected for one instalment.
    '''
    installment_number: int = Field(..., ge = 1)
    amount: float = Field(..., gt = 0)
    payment_method: PaymentMethod = PaymentMethod.CASH


class CollectionOut(BaseModel):
    '''
        One collection, active or cancelled.
    '''
    collection_id: str
    installment_number: int
    payment_method: PaymentMethod
    amount: float
    status: MovementStatus
    cash_session_id: str | None = None
    collected_by: str | None = None
    created_at: str
    cancelled_at: str | None = None
    cancelled_by: str | None = None


class InstallmentOut(BaseModel):
    '''
        One instalment and what is still owed of it.
    '''
    number: int
    due_date: date
    amount: float
    collected: float
    balance: float
    overdue: bool = Field(..., description = 'Due before today and not fully collected.')


class ReceivableOut(BaseModel):
    '''
        One account receivable, with its instalments and collections.
    '''
    receivable_id: str
    sale_id: str
    sale_number: str
    customer_document: str
    customer_name: str | None = None
    status: AccountStatus
    financed: float = Field(..., description = "The sale's CREDIT payment.")
    collected: float
    balance: float
    installments: list[InstallmentOut]
    collections: list[CollectionOut]
    created_at: str


class ReceivablesResponse(BaseModel):
    '''
        Accounts receivable of the shop; filtered by customer, a statement.
    '''
    items: list[ReceivableOut]
    total: int
    balance: float = Field(..., description = 'What the listed accounts still owe.')
