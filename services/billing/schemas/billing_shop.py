'''
    Pharmacy billing: the shop, how it invoices, and its branches and points
    of sale — step 1 of the shop's flow (SMARTBILLING.md, decisions).
'''
from datetime import datetime, time as time_type
from enum import Enum

from pydantic import BaseModel, Field

from schemas.billing import TicketWidth
from schemas.billing_siat import InvoiceModality


class ShopError(str, Enum):
    '''
        Why a request about the shop or its branches could not be served.
    '''
    SHOP_NOT_FOUND = 'SHOP_NOT_FOUND'
    BRANCH_NOT_FOUND = 'BRANCH_NOT_FOUND'
    BRANCH_ALREADY_EXISTS = 'BRANCH_ALREADY_EXISTS'
    POINT_OF_SALE_NOT_FOUND = 'POINT_OF_SALE_NOT_FOUND'
    POINT_OF_SALE_ALREADY_EXISTS = 'POINT_OF_SALE_ALREADY_EXISTS'
    RETURN_WINDOW_INVALID = 'RETURN_WINDOW_INVALID'


class ShopIn(BaseModel):
    '''
        The shop's own data and the parameters it chooses.
    '''
    trade_name: str = Field(..., min_length = 1, max_length = 200)
    sale_series: str = Field('A', min_length = 1, max_length = 8)
    purchase_series: str = Field('C', min_length = 1, max_length = 8)
    order_series: str = Field('OC', min_length = 1, max_length = 8,
                              description = 'Series of the purchase orders.')
    expense_series: str = Field('E', min_length = 1, max_length = 8,
                                description = 'Series of the expense vouchers.')
    discounts_enabled: bool = False
    send_to_smartdecisions: bool = Field(
        False, description = 'Every sale, product and movement also reaches SmartDecisions.'
    )
    cash_alert_time: time_type | None = Field(
        None, description = 'Local time after which a till still open is flagged.'
    )
    returns_enabled: bool = Field(False, description = 'The shop takes returns.')
    exchanges_enabled: bool = Field(False, description = 'The shop exchanges products.')
    return_window_hours: int | None = Field(
        None, description = ('Hours after the sale for both, one of BILLING_RETURN_WINDOW_HOURS; '
                             'required when either is on.')
    )


class ShopOut(ShopIn):
    '''
        The shop as stored, with the number its next documents will take.
    '''
    id: int
    next_sale_number: int
    next_purchase_number: int
    next_order_number: int
    next_expense_number: int
    created_at: datetime
    updated_at: datetime | None = None


class InvoiceSettingsIn(BaseModel):
    '''
        How the shop invoices. Whether a given sale is invoiced is the
        buyer's choice; `invoicing_enabled` says whether the shop may.
    '''
    invoicing_enabled: bool = False
    modality: InvoiceModality | None = None
    nit: str | None = Field(None, max_length = 20)
    business_name: str | None = Field(None, max_length = 200,
                                      description = 'Razón social printed on the invoice.')
    buyer_required: bool = Field(False, description = 'Every sale names its buyer.')
    ticket_width: TicketWidth = TicketWidth.MM_80
    ticket_footer: str | None = Field(None, max_length = 200)


class InvoiceSettingsOut(InvoiceSettingsIn):
    '''
        The invoicing settings as stored.
    '''
    updated_at: datetime | None = None
    updated_by: str | None = None


class PointOfSaleIn(BaseModel):
    '''
        A point of sale of a branch, by the number the SIN gives it.
    '''
    sin_code: int = Field(..., ge = 0, description = '0 when the branch has none apart.')


class PointOfSalePatch(BaseModel):
    '''
        What changes on a point of sale: only whether it is in use. Its
        number goes into every CUF, so it is never edited.
    '''
    is_active: bool


class PointOfSaleNew(PointOfSaleIn):
    '''
        A point of sale for one branch of the shop.
    '''
    branch_id: int


class PointOfSaleEdit(PointOfSalePatch):
    '''
        Which point of sale changes, and how.
    '''
    point_id: int


class PointOfSaleOut(PointOfSaleIn):
    '''
        A point of sale as stored.
    '''
    id: int
    branch_id: int
    is_active: bool
    cuis_valid_until: datetime | None = None


class BranchIn(BaseModel):
    '''
        A branch, by the number the SIN gives it: 0 is the head office.
    '''
    sin_code: int = Field(..., ge = 0)
    name: str = Field(..., min_length = 1, max_length = 120)
    address: str | None = Field(None, max_length = 300)
    municipality: str | None = Field(None, max_length = 120,
                                     description = 'Printed on the invoice; required to invoice.')
    phone: str | None = Field(None, max_length = 40)


class BranchPatch(BaseModel):
    '''
        What changes on a branch. Its number goes into every CUF, so it is
        never edited.
    '''
    name: str | None = Field(None, min_length = 1, max_length = 120)
    address: str | None = Field(None, max_length = 300)
    municipality: str | None = Field(None, max_length = 120)
    phone: str | None = Field(None, max_length = 40)
    is_active: bool | None = None


class BranchEdit(BranchPatch):
    '''
        Which branch changes, and how.
    '''
    branch_id: int


class BranchOut(BranchIn):
    '''
        A branch as stored, with its points of sale.
    '''
    id: int
    is_active: bool
    points_of_sale: list[PointOfSaleOut]


class BranchesResponse(BaseModel):
    '''
        The shop's branches.
    '''
    items: list[BranchOut]
    total: int
