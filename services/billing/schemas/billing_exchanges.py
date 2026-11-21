'''
    Exchanges of a sale: the buyer gives back products and takes others of
    the same value or more, paying the difference.

    The sale is replaced: it is cancelled — its invoice at the SIN, with the
    cancellation that already exists — and a new sale is issued with what the
    buyer leaves with, paid with what the first one paid plus the
    difference, at once and never in instalments. Without an invoice it is
    only stock and till. A sale with a part on credit is never exchanged.
'''
from enum import Enum

from pydantic import BaseModel, Field

from schemas.billing import PaymentMethod, SaleLineIn


class ExchangeError(str, Enum):
    '''
        Why an exchange was refused.
    '''
    EXCHANGES_DISABLED = 'EXCHANGES_DISABLED'
    EXCHANGE_WINDOW_PASSED = 'EXCHANGE_WINDOW_PASSED'
    EXCHANGE_ON_CREDIT_SALE = 'EXCHANGE_ON_CREDIT_SALE'
    EXCHANGE_FOR_LESS = 'EXCHANGE_FOR_LESS'
    EXCHANGE_DIFFERENCE_ON_CREDIT = 'EXCHANGE_DIFFERENCE_ON_CREDIT'


class SaleExchangeIn(BaseModel):
    '''
        What the buyer leaves with, and how the difference is paid.
    '''
    lines: list[SaleLineIn] = Field(
        ..., min_length = 1,
        description = 'Everything the buyer takes home, kept products included.'
    )
    payment_method: PaymentMethod = Field(
        PaymentMethod.CASH, description = 'How the difference is paid, at once; never CREDIT.'
    )
    card_number: str | None = Field(None, max_length = 30)
    reason_code: int | None = Field(
        None, description = 'CANCELLATION_REASONS code of the invoice replaced; required for one.'
    )


class SaleExchange(BaseModel):
    '''
        Which sale is exchanged and how.
    '''
    sale_id: str = Field(..., min_length = 1, max_length = 120)
    body: SaleExchangeIn
