'''
    Billing: orchestration between the HTTP layer and the services.

    Thin on purpose. Everything the product decides — which batch leaves, what
    a line is worth, whether a discount is allowed — lives in
    `services/billing*.py`; here the owner and the caller are handed down and
    the DTO comes back.

    Every controller carries `@handle_service_errors`, which reports the call
    to EVENTS, and every one that changes something carries `@audit_event`,
    which records who did it and to which row. `request` and `current_user`
    are declared for those decorators, not for the body.
'''
from sqlalchemy.orm import Session
from fastapi import Request

from core.utils import audit_event, handle_service_errors
from schemas.billing import (
    DateWindow,
    InvoiceAgainIn,
    LotEdit,
    LotPricePatch,
    LotQuery,
    LotsResponse,
    ProductEdit,
    ProductIn,
    ProductOut,
    ProductsResponse,
    PurchaseNoteIn,
    PurchaseNoteOut,
    PurchaseNotesResponse,
    SaleNoteIn,
    SaleNoteOut,
    SaleNotesResponse,
)
from schemas.billing_reports import BillingDashboard
from schemas.billing_siat import InvoiceQrOut, SaleCancellation
from services import (
    billing,
    billing_invoice_again,
    billing_invoice_submit,
    billing_purchases,
    billing_reports,
    billing_sales,
    billing_stock
)
from services.billing_bridge import (
    share_cancellation,
    share_product,
    share_purchase,
    share_sale,
    share_stock
)
from services.billing_bridge_collections import share_collections
from services.billing_invoice_submit import queue_invoice_submission
from services.billing_movements import share_movement

SERVICE = 'BILLING'


# --- counter dashboard -------------------------------------------------------

@handle_service_errors(SERVICE)
async def dashboard_controller(
    db: Session,
    owner: str,
    window: DateWindow,
    request: Request, # pylint: disable=unused-argument
    current_user: str # pylint: disable=unused-argument
) -> BillingDashboard:
    '''
        What was sold, what it left, what is about to expire and what is about
        to run out.
    '''
    return billing_reports.dashboard(db, owner,
                                     window.date_from, window.date_to)


# --- catalogue ---------------------------------------------------------------

@handle_service_errors(SERVICE)
@audit_event(SERVICE, 'Product', 'CREATE')
async def create_product_controller(
    db: Session,
    owner: str,
    product: ProductIn,
    request: Request,
    current_user: str # pylint: disable=unused-argument
) -> ProductOut:
    '''
        Registers a SKU, and hands it to SmartDecisions when the shop wants it.
    '''
    created = billing.create_product(db, owner, product)
    share_product(db, owner, created, request)
    return created


@handle_service_errors(SERVICE)
@audit_event(SERVICE, 'Product', 'UPDATE')
async def update_product_controller(
    db: Session,
    owner: str,
    edit: ProductEdit,
    request: Request,
    current_user: str # pylint: disable=unused-argument
) -> ProductOut:
    '''
        Changes what a SKU says about itself, and hands the change to
        SmartDecisions when the shop wants it.
    '''
    updated = billing.update_product(db, owner, edit.sku, edit.patch)
    share_product(db, owner, updated, request, edited = True)
    return updated


@handle_service_errors(SERVICE)
async def list_products_controller(
    db: Session,
    owner: str,
    only_active: bool,
    request: Request, # pylint: disable=unused-argument
    current_user: str # pylint: disable=unused-argument
) -> ProductsResponse:
    '''
        The catalogue with availability and the price that would be charged.
    '''
    return billing_stock.list_products(db, owner, only_active)


@handle_service_errors(SERVICE)
async def get_product_controller(
    db: Session,
    owner: str,
    sku: str,
    request: Request, # pylint: disable=unused-argument
    current_user: str # pylint: disable=unused-argument
) -> ProductOut:
    '''
        One SKU with its availability.
    '''
    return billing_stock.get_product(db, owner, sku)


# --- lots --------------------------------------------------------------------

@handle_service_errors(SERVICE)
async def lots_controller(
    db: Session,
    owner: str,
    query: LotQuery,
    request: Request, # pylint: disable=unused-argument
    current_user: str # pylint: disable=unused-argument
) -> LotsResponse:
    '''
        The batches of one SKU, in the order they will be sold.
    '''
    return billing_stock.lots_of(db, owner,
                                 query.sku, query.only_available)


@handle_service_errors(SERVICE)
@audit_event(SERVICE, 'Lot', 'REPRICE')
async def reprice_lot_controller(
    db: Session,
    owner: str,
    edit: LotEdit,
    request: Request,
    current_user: str # pylint: disable=unused-argument
) -> LotsResponse:
    '''
        Re-prices one batch, answers with the SKU's batches as they stand, and
        sends the shelf's new prices to SmartDecisions when the shop wants it.
    '''
    billing_stock.reprice_lot(db, owner, edit.sku, edit.lot_id,
                              LotPricePatch(sale_price = edit.sale_price))
    share_stock(db, owner, request)
    return billing_stock.lots_of(db, owner, edit.sku)


# --- purchase notes ----------------------------------------------------------

@handle_service_errors(SERVICE)
@audit_event(SERVICE, 'PurchaseNote', 'CREATE')
async def receive_purchase_controller(
    db: Session,
    owner: str,
    note: PurchaseNoteIn,
    request: Request,
    current_user: str
) -> PurchaseNoteOut:
    '''
        Records a delivery, puts its batches on the shelf, and sends its month
        to SmartDecisions' financial analysis when the shop wants it.
    '''
    purchase = billing_purchases.receive_purchase(
        db, owner, note, current_user
    )
    share_purchase(db, owner, purchase, request)
    share_movement(db, owner, purchase.created_at, request)
    return purchase


@handle_service_errors(SERVICE)
async def list_purchases_controller(
    db: Session,
    owner: str,
    window: DateWindow,
    request: Request, # pylint: disable=unused-argument
    current_user: str # pylint: disable=unused-argument
) -> PurchaseNotesResponse:
    '''
        Delivery notes of a window.
    '''
    return billing_purchases.list_purchases(
        db, owner,
        window.date_from.isoformat() if window.date_from else None,
        window.date_to.isoformat() if window.date_to else None
    )


@handle_service_errors(SERVICE)
async def get_purchase_controller(
    db: Session,
    owner: str,
    purchase_id: str,
    request: Request, # pylint: disable=unused-argument
    current_user: str # pylint: disable=unused-argument
) -> PurchaseNoteOut:
    '''
        One delivery note.
    '''
    return billing_purchases.get_purchase(db, owner, purchase_id)


# --- sale notes --------------------------------------------------------------

@handle_service_errors(SERVICE)
@audit_event(SERVICE, 'SaleNote', 'ISSUE')
async def issue_sale_controller(
    db: Session,
    owner: str,
    note: SaleNoteIn,
    request: Request,
    current_user: str
) -> SaleNoteOut:
    '''
        Registers a sale, takes the units out of stock, and hands the sale to
        SmartDecisions when the shop wants it.
    '''
    sale = billing_sales.issue_sale(db, owner, note, current_user)
    queue_invoice_submission(db, owner, sale, request)
    share_sale(db, owner, sale, request)
    if sale.receivable_id:
        # After its sale: in the shop's FIFO line SmartDecisions already has
        # the invoice the payment at the counter belongs to.
        share_collections(db, owner, request)
    share_movement(db, owner, sale.created_at, request)
    return sale


@handle_service_errors(SERVICE)
@audit_event(SERVICE, 'SaleNote', 'CANCEL')
async def cancel_sale_controller(
    db: Session,
    owner: str,
    cancellation: SaleCancellation,
    request: Request,
    current_user: str
) -> SaleNoteOut:
    '''
        Cancels a note, at the SIN first when it is an invoice, returns its
        units to the batches they left, and tells SmartDecisions when the shop
        wants it.
    '''
    sale = billing_sales.cancel_sale(db, owner, cancellation.sale_id,
                                     current_user, cancellation.reason_code)
    share_cancellation(db, owner, sale.sale_id, request)
    if sale.receivable_id:
        share_collections(db, owner, request)
    share_movement(db, owner, sale.created_at, request)
    return sale


@handle_service_errors(SERVICE)
@audit_event(SERVICE, 'SaleNote', 'MAIL')
async def resend_invoice_controller(
    db: Session,
    owner: str,
    sale_id: str,
    request: Request, # pylint: disable=unused-argument
    current_user: str # pylint: disable=unused-argument
) -> SaleNoteOut:
    '''
        Mails the invoice of a sale to its buyer again.
    '''
    return billing_sales.resend_invoice(db, owner, sale_id)


@handle_service_errors(SERVICE)
@audit_event(SERVICE, 'SaleNote', 'INVOICE_AGAIN', id_field = 'sale_id')
async def invoice_again_controller(
    db: Session,
    owner: str,
    target: tuple[str, InvoiceAgainIn],
    request: Request,
    current_user: str # pylint: disable=unused-argument
) -> SaleNoteOut:
    '''
        Issues again the invoice the SIN refused, and leaves its sending in
        the queue.
    '''
    sale_id, again = target
    sale = billing_invoice_again.invoice_again(db, owner, sale_id, again)
    queue_invoice_submission(db, owner, sale, request)
    return sale


@handle_service_errors(SERVICE)
@audit_event(SERVICE, 'SaleNote', 'SUBMIT_INVOICE', id_field = 'sale_id')
async def submit_invoice_controller(
    db: Session,
    owner: str,
    sale_id: str,
    request: Request, # pylint: disable=unused-argument
    current_user: str # pylint: disable=unused-argument
) -> SaleNoteOut:
    '''
        Hands the PENDING invoice of a sale to the SIN.
    '''
    return billing_invoice_submit.submit_sale_invoice(db, owner, sale_id)


@handle_service_errors(SERVICE)
async def list_sales_controller(
    db: Session,
    owner: str,
    window: DateWindow,
    request: Request, # pylint: disable=unused-argument
    current_user: str # pylint: disable=unused-argument
) -> SaleNotesResponse:
    '''
        Sale notes of a window, newest first.
    '''
    return billing_sales.list_sales(
        db, owner,
        window.date_from.isoformat() if window.date_from else None,
        window.date_to.isoformat() if window.date_to else None
    )


@handle_service_errors(SERVICE)
async def get_sale_controller(
    db: Session,
    owner: str,
    sale_id: str,
    request: Request, # pylint: disable=unused-argument
    current_user: str # pylint: disable=unused-argument
) -> SaleNoteOut:
    '''
        One note, as it prints.
    '''
    return billing_sales.get_sale(db, owner, sale_id)


@handle_service_errors(SERVICE)
async def sale_qr_controller(
    db: Session,
    owner: str,
    sale_id: str,
    request: Request, # pylint: disable=unused-argument
    current_user: str # pylint: disable=unused-argument
) -> InvoiceQrOut:
    '''
        The QR the invoice of a sale prints.
    '''
    return billing_sales.sale_qr(db, owner, sale_id)
