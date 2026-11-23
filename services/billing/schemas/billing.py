'''
    Pharmacy billing: DTOs and error codes.

    The product a pharmacy buys: a catalogue of SKUs, lots received from a
    laboratory or importer, and the two documents that move stock — the nota de
    compra that brings units in and the nota de venta that takes them out.

    Everything here is multi-tenant: the owner is the pharmacy, taken from the
    token, and it is part of every key rather than a filter applied afterwards.

    The backend answers with data and codes; the wording belongs to the
    frontend and to the interpretation layer.
'''
from datetime import date, datetime, time as time_type
from enum import Enum
from typing import Final

from pydantic import BaseModel, Field

from schemas.billing_siat import SaleInvoice


# The SIAT numbers its catalogues; only the codes BILLING issues today are
# here, and the rest are added when a trade that needs them is sold to. They
# live with the DTOs because they are contract, not behaviour: the algorithms
# in services/billing_siat.py read them, never the other way round.
MODALITY_ELECTRONIC_ONLINE = 1
MODALITY_COMPUTERIZED_ONLINE = 2

EMISSION_ONLINE = 1
EMISSION_OFFLINE = 2

INVOICE_WITH_TAX_CREDIT = 1
INVOICE_WITHOUT_TAX_CREDIT = 2

SECTOR_DOCUMENT_PURCHASE_SALE = 1


class CufInput(BaseModel):
    '''
        What identifies one invoice uniquely before the SIN.

        The nine fields are the CUF itself: the norm names them and fixes the
        order in which they concatenate, so they are stated here exactly as the
        norm states them. The last four default to what this product issues
        today; the first five belong to the individual document.
    '''
    nit: str = Field(..., max_length = 13, description = 'Issuer\'s NIT.')
    issued_at: datetime = Field(
        ..., description = 'Exact moment of issue, with milliseconds.'
    )
    invoice_number: int = Field(..., ge = 0, description = 'Invoice sequence number.')
    branch: int = Field(0, ge = 0, description = 'Branch; 0 is the head office.')
    point_of_sale: int = Field(
        0, ge = 0, description = 'Point of sale; 0 when it does not apply.'
    )
    modality: int = Field(
        MODALITY_COMPUTERIZED_ONLINE,
        description = '1 electronic online, 2 computerized online.'
    )
    emission_type: int = Field(EMISSION_ONLINE, description = '1 online, 2 offline.')
    invoice_type: int = Field(
        INVOICE_WITH_TAX_CREDIT, description = '1 with tax credit, 2 without.'
    )
    sector_document: int = Field(
        SECTOR_DOCUMENT_PURCHASE_SALE,
        description = 'Sector document type; 1 is purchase-sale.'
    )


class BillingError(str, Enum):
    '''
        Why a pharmacy request could not be served.
    '''
    SKU_ALREADY_EXISTS = 'SKU_ALREADY_EXISTS'
    PRODUCT_NOT_FOUND = 'PRODUCT_NOT_FOUND'
    PRODUCT_INACTIVE = 'PRODUCT_INACTIVE'
    LOT_NOT_FOUND = 'LOT_NOT_FOUND'
    DUPLICATE_LINE = 'DUPLICATE_LINE'
    INSUFFICIENT_STOCK = 'INSUFFICIENT_STOCK'
    DISCOUNTS_DISABLED = 'DISCOUNTS_DISABLED'
    DISCOUNT_ABOVE_LINE = 'DISCOUNT_ABOVE_LINE'
    SALE_NOT_FOUND = 'SALE_NOT_FOUND'
    SALE_ALREADY_CANCELLED = 'SALE_ALREADY_CANCELLED'
    PURCHASE_NOT_FOUND = 'PURCHASE_NOT_FOUND'
    SETTINGS_NOT_FOUND = 'SETTINGS_NOT_FOUND'
    BUYER_REQUIRED = 'BUYER_REQUIRED'
    CARD_WITHOUT_CARD_PAYMENT = 'CARD_WITHOUT_CARD_PAYMENT'
    INVALID_CARD_NUMBER = 'INVALID_CARD_NUMBER'
    PRODUCT_NOT_HOMOLOGATED = 'PRODUCT_NOT_HOMOLOGATED'
    TOO_MANY_LINES = 'TOO_MANY_LINES'
    SIAT_UNREACHABLE = 'SIAT_UNREACHABLE'
    SIAT_WSDL_MISSING = 'SIAT_WSDL_MISSING'
    SIAT_REFUSED = 'SIAT_REFUSED'
    SIAT_ISSUER_INCOMPLETE = 'SIAT_ISSUER_INCOMPLETE'
    CATALOG_NOT_SYNCED = 'CATALOG_NOT_SYNCED'
    LEGEND_NOT_FOUND = 'LEGEND_NOT_FOUND'
    CANCELLATION_REASON_REQUIRED = 'CANCELLATION_REASON_REQUIRED'
    SALE_NOT_INVOICED = 'SALE_NOT_INVOICED'
    INVOICE_NOT_REJECTED = 'INVOICE_NOT_REJECTED'
    CUSTOMER_NOT_FOUND = 'CUSTOMER_NOT_FOUND'
    INVOICE_NOT_YET_AT_SIN = 'INVOICE_NOT_YET_AT_SIN'
    CANCELLATION_DEADLINE_PASSED = 'CANCELLATION_DEADLINE_PASSED'
    BUYER_WITHOUT_EMAIL = 'BUYER_WITHOUT_EMAIL'
    MAIL_NOT_SENT = 'MAIL_NOT_SENT'
    PAYMENTS_DO_NOT_ADD_UP = 'PAYMENTS_DO_NOT_ADD_UP'
    PAYMENT_REPEATED = 'PAYMENT_REPEATED'
    PAYMENT_COMBINATION_UNKNOWN = 'PAYMENT_COMBINATION_UNKNOWN'
    BUYER_DOCUMENT_NOT_NUMERIC = 'BUYER_DOCUMENT_NOT_NUMERIC'
    CASH_SESSION_ALREADY_OPEN = 'CASH_SESSION_ALREADY_OPEN'
    CASH_SESSION_REQUIRED = 'CASH_SESSION_REQUIRED'
    CASH_SESSION_CLOSED = 'CASH_SESSION_CLOSED'
    CASH_SESSION_EXPIRED = 'CASH_SESSION_EXPIRED'
    CASH_SESSION_NOT_FOUND = 'CASH_SESSION_NOT_FOUND'
    CLOSING_NOTE_REQUIRED = 'CLOSING_NOTE_REQUIRED'
    EXPENSE_EXCEEDS_CASH = 'EXPENSE_EXCEEDS_CASH'
    EXPENSE_NOT_FOUND = 'EXPENSE_NOT_FOUND'


class ParameterType(str, Enum):
    '''
        How a business value of docs/parametros.md is read.
    '''
    NUMBER = 'NUMBER'
    TEXT = 'TEXT'
    LIST = 'LIST'


class PaymentMethod(str, Enum):
    '''
        How the buyer paid. English codes; the portal names them in Spanish
        (CLAUDE.md §1).

        Debit and credit are told apart for the shop's own reports; for the
        SIN both are a card. CREDIT is the part of a sale left to pay later:
        nothing enters the till, and the sale opens an account receivable in
        instalments (`billing_receivables.py`). A QR payment is told apart the same way: bank to
        bank is a transfer, from an app to the shop's account (or back) is a
        mobile wallet.
    '''
    CASH = 'CASH'
    BANK_TRANSFER = 'BANK_TRANSFER'
    MOBILE_WALLET = 'MOBILE_WALLET'
    DEBIT_CARD = 'DEBIT_CARD'
    CREDIT_CARD = 'CREDIT_CARD'
    CREDIT = 'CREDIT'


CARD_METHODS: Final[frozenset] = frozenset({PaymentMethod.DEBIT_CARD, PaymentMethod.CREDIT_CARD})


class Payment(BaseModel):
    '''
        One part of what the buyer paid: a sale may combine methods.
    '''
    method: PaymentMethod
    amount: float = Field(..., gt = 0)


# What each of them is called in the SIN's `codigoMetodoPago` parameter, as a
# single method; a combination is looked up by these in the synchronised
# catalogue. There is no QR method: it would travel as OTROS, which the SIN
# does not combine with anything, so transfer and wallet stand for it.
SIN_PAYMENT_CASH: int = 1
SIN_PAYMENT_CARD: int = 2
SIN_PAYMENT_TRANSFER: int = 7
SIN_PAYMENT_WALLET: int = 32
# «PAGO POSTERIOR» in the SIN's catalogue: the part of a sale on credit.
SIN_PAYMENT_LATER: int = 6

SIN_PAYMENT_CODES: dict = {
    PaymentMethod.CASH: SIN_PAYMENT_CASH,
    PaymentMethod.DEBIT_CARD: SIN_PAYMENT_CARD,
    PaymentMethod.CREDIT_CARD: SIN_PAYMENT_CARD,
    PaymentMethod.BANK_TRANSFER: SIN_PAYMENT_TRANSFER,
    PaymentMethod.MOBILE_WALLET: SIN_PAYMENT_WALLET,
    PaymentMethod.CREDIT: SIN_PAYMENT_LATER
}


class SaleStatus(str, Enum):
    '''
        A sale note is issued once and may later be cancelled, which returns
        the units to the lots they came from. It is never edited: the printed
        paper is already in the buyer's hands.
    '''
    ISSUED = 'ISSUED'
    CANCELLED = 'CANCELLED'


class TicketWidth(str, Enum):
    '''
        Thermal paper the pharmacy prints on. Both are common at a counter.
    '''
    MM_58 = 'MM_58'
    MM_80 = 'MM_80'


# --- catalogue ---------------------------------------------------------------

class ProductUnit(str, Enum):
    '''
        The units a product is sold in: a closed catalogue, the same codes
        SmartDecisions keeps, so a product travels to its master as it is.
    '''
    UNIT = 'UNIT'
    PACK = 'PACK'
    BOX = 'BOX'
    DOZEN = 'DOZEN'
    KILOGRAM = 'KILOGRAM'
    GRAM = 'GRAM'
    LITER = 'LITER'
    MILLILITER = 'MILLILITER'
    METER = 'METER'
    SERVICE = 'SERVICE'


class ProductIn(BaseModel):
    '''
        A SKU as the pharmacy registers it.
    '''
    sku: str = Field(..., min_length = 1, max_length = 40)
    description: str = Field(..., min_length = 1, max_length = 300)
    manufacturer_id: int = Field(..., ge = 1, description = 'The laboratory: a registered '
                                 'supplier whose type can manufacture.')
    unit: ProductUnit = ProductUnit.UNIT
    # What the shop groups it under: SmartDecisions' analyses by category read it.
    category: str | None = Field(None, min_length = 1, max_length = 100)
    barcode: str | None = Field(None, max_length = 60)
    min_stock: float = Field(0, ge = 0)
    suggested_price: float | None = Field(
        None, ge = 0, description = "The distributor's or supplier's suggested price."
    )
    requires_prescription: bool = False
    is_active: bool = True
    # Homologation before the SIN. Without these three codes the electronic
    # invoice is rejected, so they are asked for from the start even though
    # nothing is sent yet: asking later would mean walking a whole catalogue
    # product by product.
    sin_activity_code: str | None = Field(
        None, max_length = 20, description = 'Actividad económica del emisor (ej. 451010).'
    )
    sin_product_code: str | None = Field(
        None, max_length = 20, description = 'Código de producto/servicio del SIN.'
    )
    sin_unit_code: int | None = Field(
        None, ge = 1, le = 200, description = 'Unidad de medida del catálogo del SIN.'
    )


class ProductPatch(BaseModel):
    '''
        What may change about a SKU after it was registered. The SKU itself
        never does: it is the key the lots and the sold lines point at.
    '''
    description: str | None = Field(None, min_length = 1, max_length = 300)
    manufacturer_id: int | None = Field(None, ge = 1)
    unit: ProductUnit | None = None
    category: str | None = Field(None, min_length = 1, max_length = 100)
    barcode: str | None = Field(None, max_length = 60)
    min_stock: float | None = Field(None, ge = 0)
    suggested_price: float | None = Field(None, ge = 0)
    requires_prescription: bool | None = None
    is_active: bool | None = None
    sin_activity_code: str | None = Field(None, max_length = 20)
    sin_product_code: str | None = Field(None, max_length = 20)
    sin_unit_code: int | None = Field(None, ge = 1, le = 200)


class ProductOut(BaseModel):
    '''
        A SKU with the stock its lots add up to.

        `sale_price` is the price of the lot that would be sold next, not a
        price stored on the product: the laboratory sets it per batch, so two
        boxes on the same shelf can legitimately cost different amounts.
    '''
    sku: str
    description: str
    manufacturer_id: int
    laboratory: str = Field(..., description = 'Name of the manufacturer.')
    unit: ProductUnit
    category: str | None = None
    barcode: str | None = None
    min_stock: float
    suggested_price: float | None = None
    requires_prescription: bool
    is_active: bool
    sin_activity_code: str | None = None
    sin_product_code: str | None = None
    sin_unit_code: int | None = None
    available_quantity: float = 0
    sale_price: float | None = None
    next_expiry: date | None = None
    below_minimum: bool = False
    ready_to_invoice: bool = Field(
        False, description = 'Tiene los tres códigos del SIN homologados.'
    )
    created_at: str | None = None
    updated_at: str | None = None


class ProductsResponse(BaseModel):
    '''
        The catalogue of one pharmacy.
    '''
    items: list[ProductOut]
    total: int


# --- lots --------------------------------------------------------------------

class LotOut(BaseModel):
    '''
        One batch received, with what is left of it.

        Cost and price travel together because both are set by the batch: the
        margin of a sale is only meaningful against the cost of the very units
        that left.
    '''
    lot_id: str
    sku: str
    lot_code: str | None = None
    expiry_date: date | None = None
    unit_cost: float
    sale_price: float
    quantity_received: float
    quantity_remaining: float
    purchase_id: str | None = None
    received_at: str


class LotsResponse(BaseModel):
    '''
        The lots of one SKU, in the order they will be sold.
    '''
    sku: str
    items: list[LotOut]
    available_quantity: float


class LotPricePatch(BaseModel):
    '''
        A re-priced batch. The cost is history and does not move; the shelf
        price does, and the pharmacy changes it without touching the note that
        brought the units in.
    '''
    sale_price: float = Field(..., gt = 0)


# --- purchase notes ----------------------------------------------------------

class InstallmentIn(BaseModel):
    '''
        One instalment of a sale or a purchase on credit: when it falls due and how much.
    '''
    due_date: date
    amount: float = Field(..., gt = 0)


class PurchaseLineIn(BaseModel):
    '''
        One line of a nota de compra: a batch of one SKU.
    '''
    sku: str = Field(..., min_length = 1, max_length = 40)
    quantity: float = Field(..., gt = 0)
    unit_cost: float = Field(..., ge = 0)
    sale_price: float = Field(..., gt = 0)
    lot_code: str | None = Field(None, max_length = 60)
    expiry_date: date | None = None


class PurchaseNoteIn(BaseModel):
    '''
        Units coming in from a laboratory, importer or distributor.
    '''
    supplier_id: int = Field(..., description = 'A supplier already registered, with its NIT.')
    payment_method: PaymentMethod = Field(
        PaymentMethod.CASH, description = (
            'Cash by default. CREDIT on an order planned on credit, or with its instalments '
            'without an order; any other pays it on the spot with its voucher, in cash from the '
            'open till, closed with `invoice_number` or `receipt_number`. Nothing is received '
            'without an open till.')
    )
    purchase_order_id: str | None = Field(
        None, max_length = 20, description = 'The confirmed order it is received against, if any.'
    )
    invoice_number: str | None = Field(None, max_length = 40)
    invoice_date: date | None = None
    receipt_number: str | None = Field(
        None, max_length = 60, description = "The supplier's receipt, when it gives no invoice.")
    notes: str | None = Field(None, max_length = 500)
    lines: list[PurchaseLineIn] = Field(..., min_length = 1)
    # Given, a purchase without an order is on credit: an account payable
    # whose instalments add up to its total. An order brings its own plan.
    installments: list[InstallmentIn] | None = Field(None, min_length = 1)


class PurchaseLineOut(PurchaseLineIn):
    '''
        A stored purchase line, carrying the lot it created.
    '''
    lot_id: str
    total_cost: float


class PurchaseNoteOut(BaseModel):
    '''
        A nota de compra as it was recorded.
    '''
    purchase_id: str
    number: str
    purchase_order_id: str | None = None
    payable_id: str | None = Field(None, description = 'The account payable that pays it.')
    payment_method: PaymentMethod | None = Field(
        None, description = 'Empty on a purchase recorded before it was paid on receipt.'
    )
    voucher_number: int | None = Field(None, description = 'The voucher that paid it on the spot.')
    supplier_id: int
    supplier_name: str
    supplier_document: str
    invoice_number: str | None = None
    invoice_date: date | None = None
    notes: str | None = None
    lines: list[PurchaseLineOut]
    total_cost: float
    created_by: str
    created_at: str


class PurchaseNotesResponse(BaseModel):
    '''
        Purchase notes of one pharmacy in a window.
    '''
    items: list[PurchaseNoteOut]
    total: int


# --- sale notes --------------------------------------------------------------

class Buyer(BaseModel):
    '''
        Who is buying. A pharmacy asks for it to invoice; with nothing given,
        the note is issued to the counter.
    '''
    name: str | None = Field(None, max_length = 200)
    document: str | None = Field(None, max_length = 40,
                                    description = 'NIT or CI, as the buyer gives it.')
    document_type: int | None = Field(
        None, ge = 1, le = 5,
        description = 'Document type code of the SIN catalogue: the annex only '
                      'fixes the range 1 to 5, the synced catalogue names each.'
    )
    # Where the invoice is sent. Checked by shape only: whether the mailbox
    # exists is the mail service's answer, not ours.
    email: str | None = Field(None, max_length = 254,
                              pattern = r'^[^@\s]+@[^@\s]+\.[^@\s]+$')


class SaleLineIn(BaseModel):
    '''
        One product being sold. The price is not sent: it comes from the lots
        the units actually leave, which is what the shelf label says.
    '''
    sku: str = Field(..., min_length = 1, max_length = 40)
    quantity: float = Field(..., gt = 0)
    discount: float = Field(0, ge = 0,
                            description = 'Amount off this line, only when the '
                                          'pharmacy enables discounts.')


class SaleAllocation(BaseModel):
    '''
        The units of one line taken from one lot.

        A line spans several lots when the earliest-expiry batch does not cover
        it, and each batch may carry its own price — so the allocation, not the
        line, is what carries money and cost.
    '''
    lot_id: str
    lot_code: str | None = None
    expiry_date: date | None = None
    quantity: float
    unit_price: float
    unit_cost: float
    amount: float
    movement_id: int | None = Field(None, description = 'Its movement on the stock card.')


class SaleLineOut(BaseModel):
    '''
        A sold line with what it cost the pharmacy and what it charged.
    '''
    sku: str
    description: str
    quantity: float
    discount: float
    allocations: list[SaleAllocation]
    subtotal: float = Field(..., description = 'Before the line discount.')
    total: float
    cost: float


class SaleNoteIn(BaseModel):
    '''
        A sale over the counter.
    '''
    buyer: Buyer = Field(default_factory = Buyer)
    payment_method: PaymentMethod = PaymentMethod.CASH
    # Empty, the whole total goes by `payment_method`. Given, the parts add up
    # to the total and `payment_method` is ignored.
    payments: list[Payment] | None = Field(None, min_length = 1, max_length = 3)
    notes: str | None = Field(None, max_length = 300)
    lines: list[SaleLineIn] = Field(..., min_length = 1)
    card_number: str | None = Field(
        None, max_length = 30,
        description = 'Card number, only when paying by card. It is MASKED on '
                      'the way in and only the masked form is ever stored: the '
                      'norm requires the middle digits zeroed, and the full '
                      'number is not ours to keep.'
    )
    # Only with a CREDIT payment, and then required: they add up to it.
    installments: list[InstallmentIn] | None = Field(None, min_length = 1)


class InvoiceAgainIn(BaseModel):
    '''
        A refused invoice issued again; the buyer, when it is what the SIN
        refused, comes corrected.
    '''
    buyer: Buyer | None = None


class SaleNoteOut(BaseModel):
    '''
        A sale note as it was issued and as it prints.
    '''
    sale_id: str
    number: str
    status: SaleStatus
    buyer: Buyer
    payment_method: PaymentMethod = Field(..., description = 'The one that paid the most.')
    payments: list[Payment] = []
    notes: str | None = None
    card_number: str | None = Field(
        None, description = 'Masked, when the sale was paid by card.'
    )
    lines: list[SaleLineOut]
    subtotal: float
    discount: float
    total: float
    cost: float
    margin: float = Field(..., description = 'total - cost, in currency.')
    receivable_id: str | None = Field(
        None, description = 'The account receivable, when part of the sale is on credit.'
    )
    created_by: str
    created_at: str
    cancelled_at: str | None = None
    cancelled_by: str | None = None
    replaces_sale_id: str | None = Field(None, description = 'The sale an exchange replaced.')
    replaced_by_sale_id: str | None = Field(None, description = 'The sale that replaced it.')
    cash_session_id: str | None = Field(
        None, description = 'The till the sale went into; empty on notes issued before tills.'
    )
    # Only when the shop invoices; empty on an internal note.
    invoice: SaleInvoice | None = None


class SaleNotesResponse(BaseModel):
    '''
        Sale notes of one pharmacy in a window, newest first.
    '''
    items: list[SaleNoteOut]
    total: int
    total_amount: float


# --- settings ----------------------------------------------------------------

class BillingSettings(BaseModel):
    '''
        What the pharmacy prints on its notes and what its counter allows.

        These are per-tenant parameters, not configuration of the service: two
        pharmacies on the same deployment number their notes independently and
        print their own name.
    '''
    trade_name: str = Field(..., min_length = 1, max_length = 200)
    document: str | None = Field(None, max_length = 40, description = 'NIT.')
    address: str | None = Field(None, max_length = 300)
    phone: str | None = Field(None, max_length = 40)
    municipality: str | None = Field(
        None, max_length = 25,
        description = 'Municipio o departamento que se imprime en la factura. '
                      'El XSD del SIN lo exige y ningún otro campo lo lleva.'
    )
    sale_series: str = Field('A', min_length = 1, max_length = 8)
    purchase_series: str = Field('C', min_length = 1, max_length = 8)
    discounts_enabled: bool = False
    ticket_width: TicketWidth = TicketWidth.MM_80
    ticket_footer: str | None = Field(None, max_length = 200)
    # --- Electronic invoicing ------------------------------------------------
    # Branch and point of sale are per-tenant and go INTO the CUF, which is why
    # they live here and not in the service configuration: two pharmacies on
    # the same deployment issue from different branches, and a CUF built with
    # the wrong one is a document the tax office rejects.
    branch: int = Field(
        0, ge = 0, le = 9999,
        description = 'Branch registered with the SIN; 0 is the head office.'
    )
    point_of_sale: int = Field(
        0, ge = 0, le = 9999,
        description = 'Point of sale registered with the SIN; 0 when there is none.'
    )
    # Phase II of the norm requires the buyer to be named on EVERY invoice,
    # whatever the amount. It is a flag and not a constant because a pharmacy
    # still issuing internal notes has to be able to work before it is
    # authorised, and because the day it is authorised nothing else changes.
    buyer_required: bool = Field(
        False,
        description = 'Refuse a sale with no buyer. Required once invoicing '
                      'electronically: the norm names the buyer on every '
                      'invoice, regardless of the amount.'
    )
    # Off by default: a shop issues internal notes until it is authorised,
    # and the day it is, turning this on is the only change.
    invoicing_enabled: bool = Field(
        False,
        description = 'Every sale becomes an invoice sent to the SIN; off, an internal note.'
    )
    # --- Cash tills ------------------------------------------------------------
    # Per shop and not in the service configuration: each shop closes at its
    # own hour. Without it there is no end-of-day alert.
    cash_alert_time: time_type | None = Field(
        None,
        description = 'From this hour the screens warn about tills still open.'
    )
    # --- SmartDecisions ----------------------------------------------------------
    # Off by default: the products are sold apart and neither depends on the
    # other. On, every sale issued and every product saved also reaches the
    # shop's SmartDecisions as it happens.
    send_to_smartdecisions: bool = Field(
        False,
        description = 'Send each sale and each product to SmartDecisions as it happens.'
    )


class SettingsResponse(BillingSettings):
    '''
        The settings plus the counters they drive.
    '''
    next_sale_number: int
    next_purchase_number: int


# --- grouped arguments -------------------------------------------------------

class DateWindow(BaseModel):
    '''
        The days a listing covers. The two bounds are one concept: they travel
        together and neither is useful alone.
    '''
    date_from: date | None = None
    date_to: date | None = None


class LotQuery(BaseModel):
    '''
        Which SKU's batches are being asked for, and whether the exhausted ones
        count.
    '''
    sku: str = Field(..., min_length = 1, max_length = 40)
    only_available: bool = True


class ProductEdit(BaseModel):
    '''
        Which SKU is being edited and what changes about it.
    '''
    sku: str = Field(..., min_length = 1, max_length = 40)
    patch: ProductPatch


class LotEdit(BaseModel):
    '''
        Which batch is being re-priced and to what. The SKU and the lot address
        one row; neither means anything without the other.
    '''
    sku: str = Field(..., min_length = 1, max_length = 40)
    lot_id: str = Field(..., min_length = 1, max_length = 60)
    sale_price: float = Field(..., gt = 0)


# --- electronic invoicing ----------------------------------------------------

class InvoiceContext(BaseModel):
    """
        Everything the invoice XML needs that the sale itself does not carry.

        It is one object and not fifteen arguments because these travel
        together: they all come from the pharmacy's registration and from the
        codes the tax office hands back. Passing them loose is how a CUF ends
        up next to another invoice's CUFD.
    """
    issuer_document: str = Field(..., description = 'NIT of the issuing pharmacy.')
    trade_name: str = Field(..., min_length = 1, max_length = 200)
    municipality: str = Field(..., min_length = 1, max_length = 25)
    address: str = Field(..., min_length = 1, max_length = 500)
    phone: str | None = Field(None, max_length = 25)
    branch: int = Field(0, ge = 0, le = 9999)
    point_of_sale: int | None = Field(None, ge = 0, le = 9999)
    invoice_number: int = Field(..., ge = 1)
    cuf: str = Field(..., min_length = 1, max_length = 100)
    cufd: str = Field(
        ..., min_length = 1, max_length = 100,
        description = 'Code the tax office issues per day and point of sale.'
    )
    issued_at: str = Field(..., description = 'ISO 8601, as xs:dateTime wants it.')
    legend: str = Field(
        ..., min_length = 1, max_length = 200,
        description = 'Legend from the SIN catalogue. It changes with each '
                      'issue by law 453, so the caller picks it, not this.'
    )
    currency_code: int = Field(..., ge = 1, le = 154)
    exchange_rate: float = Field(..., gt = 0)
    cafc: str | None = Field(
        None, max_length = 50,
        description = 'Only on a contingency invoice; empty online.'
    )
    # 0 by default; 1 asks the SIN not to validate a NIT, which the norm
    # requires on every NIT invoiced offline.
    exception_code: int = Field(0, ge = 0, le = 1)
    payment_method_code: int = Field(..., ge = 1,
                                     description = 'codigoMetodoPago, combination included.')


class InvoiceLine(BaseModel):
    """
        One line as the invoice needs it: the sale's figures plus the three
        SIN codes, which live on the product and not on the stored line.

        They are demanded here rather than defaulted because an invoice with a
        plausible-looking product code is rejected by the tax office AFTER the
        sale is in the client's hands.
    """
    sku: str = Field(..., min_length = 1, max_length = 50)
    description: str = Field(..., min_length = 1, max_length = 500)
    quantity: float = Field(..., gt = 0)
    unit_price: float = Field(..., gt = 0)
    discount: float = Field(0, ge = 0)
    subtotal: float = Field(..., gt = 0)
    sin_activity_code: str | None = None
    sin_product_code: str | None = None
    sin_unit_code: int | None = None


class CuisResponse(BaseModel):
    """
        The CUIS the tax office issued, and when it stops being valid.

        It lasts a year, so it is asked for once and stored. Asking on every
        invoice would be a round trip to a service we do not control for a
        code that did not change.
    """
    cuis: str = Field(..., min_length = 1, max_length = 100)
    valid_until: str = Field(..., description = 'As the SIAT returns it.')


class CufdResponse(BaseModel):
    """
        The CUFD of one day and point of sale.

        `control_code` is what closes the CUF, so a CUFD of the wrong day
        produces a CUF the tax office rejects — which is why the day it is
        valid until travels with it.
    """
    cufd: str = Field(..., min_length = 1, max_length = 100)
    control_code: str = Field(..., min_length = 1, max_length = 100)
    address: str = Field(..., description = 'Address the SIAT has registered.')
    valid_until: str = Field(..., description = 'As the SIAT returns it.')


class SiatReceipt(BaseModel):
    """
        What the tax office answered about one document.

        `messages` keeps the SIN's own wording verbatim. It is the exception to
        the rule that this backend returns codes and not prose: these are not
        our messages to write, they carry the SIN's own code, and rewording
        them would lose the only text a person can use to argue with them.
    """
    accepted: bool
    reception_code: str | None = Field(
        None, description = 'Code to ask later whether it was validated.'
    )
    state: str | None = None
    messages: list[str] = Field(default_factory = list)
