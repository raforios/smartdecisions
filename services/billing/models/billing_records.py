'''
    Billing: the records the services work with. A sale travels as a record
    (`services/billing_sale_records.py` reads and writes it on the relational
    tables) and a new lot as `LotItem`. Every sale record carries the shop
    (`owner`) and its own key (`sale_id`).
'''
from typing import Any

from pydantic import BaseModel, Field

OWNER_KEY = 'owner'
SALE_SORT_KEY = 'sale_id'


class LotItem(BaseModel):
    '''
        One batch of one SKU, with the cost it came in at and the price it
        sells at. Both belong to the batch: the laboratory sets them per
        purchase, so the same product on the same shelf can carry two prices.
    '''
    sku: str
    unit_cost: float
    sale_price: float
    quantity_received: float
    lot_code: str | None = None
    expiry_date: str | None = None
    purchase_id: str | None = None
    purchase_order_line_id: int | None = None



class SaleItem(BaseModel):
    '''
        A sale note. The lines carry their allocations — which lot each unit
        left — so cancelling the note returns exactly those units to exactly
        those batches, and the margin is measured against what they cost.
    '''
    owner: str
    sale_id: str
    number: str
    status: str
    payment_method: str
    lines: list[dict[str, Any]]
    subtotal: float
    discount: float
    total: float
    cost: float
    created_by: str
    created_at: str
    buyer: dict[str, Any] = Field(default_factory = dict)
    notes: str | None = None
    # Already masked when it gets here. The full number is never written: the
    # norm requires the middle digits zeroed, and a number we do not hold is a
    # number that cannot leak.
    card_number: str | None = None
    cancelled_at: str | None = None
    cancelled_by: str | None = None
    # The till the sale went into. Empty on notes issued before tills existed.
    cash_session_id: str | None = None
    # The invoice the sale became, when the shop invoices. Empty on an
    # internal note.
    invoice: dict[str, Any] | None = None
    # The invoice's XML, as it went to the SIN or waits for its package.
    invoice_xml: str | None = None
    # The parts of a combined payment; one part for the whole total otherwise.
    payments: list[dict[str, Any]] = Field(default_factory = list)
    # The Notas de Crédito-Débito that returned part of it, each with its XML
    # (`billing_returns.py`).
    credit_notes: list[dict[str, Any]] = Field(default_factory = list)
    # The instalments of the part on credit, as the sale came with them.
    installments: list[dict[str, Any]] | None = None
