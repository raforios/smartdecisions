'''
    Pharmacy billing: the inventory's codes — why stock moved, why it was
    adjusted, and where a purchase order stands.
'''
from enum import Enum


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
        Why stock was adjusted by hand.
    '''
    INITIAL_LOAD = 'INITIAL_LOAD'
    COUNT = 'COUNT'
    DAMAGE = 'DAMAGE'
    EXPIRED = 'EXPIRED'
    OTHER = 'OTHER'


class PurchaseOrderOrigin(str, Enum):
    '''
        Who created a purchase order: the minimum stock, or a person.
    '''
    AUTOMATIC = 'AUTOMATIC'
    MANUAL = 'MANUAL'


class PurchaseOrderStatus(str, Enum):
    '''
        A draft is adjusted and confirmed; what was received comes from its
        lots, so it is not a state.
    '''
    DRAFT = 'DRAFT'
    CONFIRMED = 'CONFIRMED'
    CANCELLED = 'CANCELLED'
