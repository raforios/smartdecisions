'''
    The shop's accounts payable: the purchases on credit.

    The account hangs from the purchase, split in instalments with their due
    dates; each payment of an instalment is an expense. What is still owed is
    never stored: it comes from the instalments and their active expenses.
'''
from datetime import date
from enum import Enum

from pydantic import BaseModel, Field

from schemas.billing import PaymentMethod
from schemas.billing_cash import AccountStatus, ExpenseOut


class PayableError(str, Enum):
    '''
        Why an account payable could not be served.
    '''
    PAYABLE_NOT_FOUND = 'PAYABLE_NOT_FOUND'
    PAYABLE_NOT_OPEN = 'PAYABLE_NOT_OPEN'
    INSTALLMENT_NOT_FOUND = 'INSTALLMENT_NOT_FOUND'
    PAYMENT_EXCEEDS_BALANCE = 'PAYMENT_EXCEEDS_BALANCE'


class PayablePaymentIn(BaseModel):
    '''
        A payment of one instalment: an expense of the shop.
    '''
    installment_number: int = Field(..., ge = 1)
    amount: float = Field(..., gt = 0)
    category_id: int = Field(..., ge = 1, description = 'The type of expense, a supplier payment.')
    payment_method: PaymentMethod = Field(
        PaymentMethod.CASH, description = (
            "Cash by default, from the payer's open till; any other way needs the till open too. "
            'Never CREDIT.')
    )
    document_number: str | None = Field(
        None, max_length = 60, description = "The supplier's receipt."
    )


class PayableInstallmentOut(BaseModel):
    '''
        One instalment and what is still owed of it.
    '''
    number: int
    due_date: date
    amount: float
    paid: float
    balance: float
    overdue: bool = Field(..., description = 'Due before today and not fully paid.')
    payments: list[ExpenseOut] = Field(
        default_factory = list, description = 'The expenses that paid it, cancelled included.'
    )


class PayableOut(BaseModel):
    '''
        One account payable, with its instalments.
    '''
    payable_id: str
    purchase_id: str
    purchase_number: str
    supplier_id: int
    supplier_name: str
    status: AccountStatus
    amount: float = Field(..., description = "The purchase's total, in instalments.")
    paid: float
    balance: float
    installments: list[PayableInstallmentOut]
    created_at: str


class PayablesResponse(BaseModel):
    '''
        Accounts payable of the shop; filtered by supplier, what is owed to it.
    '''
    items: list[PayableOut]
    total: int
    balance: float = Field(..., description = 'What the listed accounts still owe.')
