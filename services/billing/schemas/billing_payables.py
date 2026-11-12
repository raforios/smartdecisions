'''
    The shop's accounts payable: the purchases on credit.

    The account hangs from the purchase, split in instalments with their due
    dates; each payment of an instalment is an expense. What is still owed is
    never stored: it comes from the instalments and their active expenses.
'''
from datetime import date
from enum import Enum

from pydantic import BaseModel, Field

from schemas.billing_cash import AccountStatus


class PayableError(str, Enum):
    '''
        Why an account payable could not be served.
    '''
    PAYABLE_NOT_FOUND = 'PAYABLE_NOT_FOUND'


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
