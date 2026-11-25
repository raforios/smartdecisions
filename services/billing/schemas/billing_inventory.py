'''
    Pharmacy billing: the inventory's codes — why stock moved, why it was
    adjusted, and where a purchase order stands — and the stock card's
    requests: adjustments (the initial inventory among them), transfers
    between branches and the reading of the card.
'''
from datetime import date, datetime
from enum import Enum

from pydantic import BaseModel, Field


class MovementType(str, Enum):
    '''
        Why a lot moved in a branch: each kind and the reversal of it.
    '''
    INITIAL = 'INITIAL'
    PURCHASE = 'PURCHASE'
    PURCHASE_REVERSAL = 'PURCHASE_REVERSAL'
    SALE = 'SALE'
    SALE_REVERSAL = 'SALE_REVERSAL'
    RETURN = 'RETURN'
    RETURN_REVERSAL = 'RETURN_REVERSAL'
    ADJUSTMENT = 'ADJUSTMENT'
    TRANSFER_OUT = 'TRANSFER_OUT'
    TRANSFER_IN = 'TRANSFER_IN'


class AdjustmentReason(str, Enum):
    '''
        Why stock was adjusted by hand. DEFECT is the exchange the shop owes
        for a faulty product: no document goes to the SIN and no money
        moves; the faulty unit comes back and is written off, and the new one
        leaves.
    '''
    INITIAL_LOAD = 'INITIAL_LOAD'
    COUNT = 'COUNT'
    DAMAGE = 'DAMAGE'
    EXPIRED = 'EXPIRED'
    DEFECT = 'DEFECT'
    OTHER = 'OTHER'


class PurchaseOrderOrigin(str, Enum):
    '''
        Who created a purchase order: the minimum stock, or a person.
    '''
    AUTOMATIC = 'AUTOMATIC'
    MANUAL = 'MANUAL'


class PurchaseOrderStatus(str, Enum):
    '''
        A draft is adjusted and confirmed with its delivery and payment plan,
        and closes once everything it asked for arrived. What each line
        received comes from its lots.
    '''
    DRAFT = 'DRAFT'
    CONFIRMED = 'CONFIRMED'
    CLOSED = 'CLOSED'
    CANCELLED = 'CANCELLED'


class InventoryError(str, Enum):
    '''
        Why an inventory request could not be served.
    '''
    INITIAL_LINE_INCOMPLETE = 'INITIAL_LINE_INCOMPLETE'
    ADJUSTMENT_LINE_WITHOUT_LOT = 'ADJUSTMENT_LINE_WITHOUT_LOT'
    TRANSFER_SAME_BRANCH = 'TRANSFER_SAME_BRANCH'


class AdjustmentLineIn(BaseModel):
    '''
        One line of an adjustment. In the initial inventory it creates a lot
        (cost, price, code and expiry, a positive quantity); otherwise it
        moves units of an existing lot, up (+) or down (-).
    '''
    sku: str = Field(..., min_length = 1, max_length = 40)
    quantity: float = Field(..., description = 'Units: + enter, - leave; never 0.')
    lot_id: int | None = Field(None, ge = 1, description = 'The lot moved; not in the initial '
                                                           'inventory.')
    unit_cost: float | None = Field(None, ge = 0)
    sale_price: float | None = Field(None, gt = 0)
    lot_code: str | None = Field(None, max_length = 60)
    expiry_date: date | None = None


class AdjustmentIn(BaseModel):
    '''
        Stock changed by hand in a branch, and why.
    '''
    branch_id: int = Field(..., ge = 1)
    reason: AdjustmentReason
    note: str | None = Field(None, max_length = 500)
    lines: list[AdjustmentLineIn] = Field(..., min_length = 1)


class MovementOut(BaseModel):
    '''
        One entry of the stock card.
    '''
    id: int
    branch_id: int
    lot_id: int
    lot_code: str | None = None
    sku: str
    movement_type: MovementType
    quantity: float
    adjustment_id: int | None = None
    transfer_id: int | None = None
    created_by: str | None = None
    created_at: datetime


class AdjustmentOut(BaseModel):
    '''
        An adjustment as stored, with the movements it made.
    '''
    id: int
    branch_id: int
    reason: AdjustmentReason
    note: str | None = None
    created_by: str | None = None
    created_at: datetime
    movements: list[MovementOut]


class TransferLineIn(BaseModel):
    '''
        Units of one lot sent to the other branch.
    '''
    lot_id: int = Field(..., ge = 1)
    quantity: float = Field(..., gt = 0)


class TransferIn(BaseModel):
    '''
        Units sent from one branch of the shop to another, out and in at once.
    '''
    from_branch_id: int = Field(..., ge = 1)
    to_branch_id: int = Field(..., ge = 1)
    note: str | None = Field(None, max_length = 500)
    lines: list[TransferLineIn] = Field(..., min_length = 1)


class TransferOut(BaseModel):
    '''
        A transfer as stored, with the movements out and in.
    '''
    id: int
    from_branch_id: int
    to_branch_id: int
    note: str | None = None
    created_by: str | None = None
    created_at: datetime
    movements: list[MovementOut]


class MovementQuery(BaseModel):
    '''
        Which entries of the stock card to read; none of them, all.
    '''
    sku: str | None = Field(None, max_length = 40)
    branch_id: int | None = Field(None, ge = 1)
    date_from: date | None = None
    date_to: date | None = None


class MovementsResponse(BaseModel):
    '''
        Entries of the stock card, oldest first.
    '''
    items: list[MovementOut]
    total: int
