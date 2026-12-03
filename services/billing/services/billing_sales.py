'''
    Pharmacy billing: the nota de venta.

    Issuing one is the only moment stock actually leaves the pharmacy, so the
    order matters: the batches are read and allocated, the units are drawn down
    under a condition, and only then is the note written. A note that exists
    without its stock movement would be a paper the shelf never paid for.

    A note is never edited. It can be cancelled, which returns exactly the
    units it took to exactly the batches they came from — that is why each line
    stores its allocations instead of just a quantity.
'''
from dataclasses import dataclass
from typing import Any

from sqlalchemy.orm import Session

from core.exceptions import (
    InvalidInputError,
    RegisterNotFoundError,
    ServiceUnavailableError
)
from core.logger_config import custom_logger as logger
from core.utils import get_current_time_gmt
from models.billing_inventory import InventoryMovement
from models.billing_records import OWNER_KEY, SaleItem
from schemas.billing import (
    Buyer,
    BillingError,
    SaleAllocation,
    SaleLineOut,
    SaleNoteIn,
    SaleNoteOut,
    SaleNotesResponse,
    SaleStatus,
    SettingsResponse
)
from schemas.billing_siat import InvoiceQrOut, InvoiceState, SaleInvoice, SiatCatalog, SiatCodesOut
from schemas.billing_returns import ReturnError
from schemas.billing_reversals import ReversalError
from schemas.billing_inventory import MovementType
from services.billing_cash import require_sale_session
from services.billing_customers import remember_customer
from services.billing_sale_checks import masked_card, reject_repeated_lines, require_buyer
from services.billing_mail import Cancellation, send_cancellation, send_invoice
from services.billing_payments import primary_method, resolve_payments
from services.billing_purchase_orders import suggest_orders
from services.billing_receivables import check_credit_plan, require_no_collections
from services.billing_invoicing import (
    InvoiceDraft,
    InvoicePlan,
    ManualIssue,
    cancel_at_sin,
    cancellation_deadline,
    issue_invoice,
    issue_manual_invoice,
    prepare_invoice,
    qr_svg
)
from services.billing import (
    MONEY_DECIMALS,
    standing_notes,
    buyer_email,
    date_window,
    document_id,
    get_settings,
    sale_number,
    now_iso,
    stored_payments
)
from services.billing_sale_records import find_sale, sales_between, store_sale
from services.billing_siat_codes import get_catalog
from services.billing_sale_pricing import PricedSale, at_paper_prices, price_lines, sale_totals
from services.billing_stock import StockMove, draw_down, give_back

@dataclass(frozen = True)
class PaperSale:
    '''
        A sale made on a paper contingency invoice, being transcribed: it
        takes no till (its cash was counted when the till closed), it charges
        what the paper says, and its invoice carries the paper's number,
        moment and CAFC with the contingency's codes.
    '''
    issue: ManualIssue
    codes: SiatCodesOut
    prices: dict[str, float]


def issue_sale(
    db: Session,
    owner: str,
    note: SaleNoteIn,
    created_by: str,
    paper: PaperSale | None = None
) -> SaleNoteOut:
    '''
        Registers a sale over the counter and takes the units out of stock.

        Args:
            db (Session): The database session.
            owner (str): The pharmacy.
            note (SaleNoteIn): What is being sold.
            created_by (str): Who is at the till.
            paper (PaperSale | None): A paper contingency invoice being
                transcribed, instead of a sale at the till.

        Returns:
            SaleNoteOut: The issued note, ready to print.

        Raises:
            InvalidInputError: No open till of today for the seller, no
                buyer where the pharmacy requires one, repeated SKU, discount
                where discounts are off, a discount larger than its line, not
                enough stock, or an invoice that cannot be issued or that the
                SIN refused.
            RegisterNotFoundError: A SKU is not in the catalogue.
            ServiceUnavailableError: The shop invoices and the SIAT is
                unreachable.
    '''
    settings = get_settings(db, owner)
    # Before any stock moves: a sale refused for want of a till must not have
    # touched a shelf.
    session_id = None if paper else require_sale_session(db, owner, created_by)
    require_buyer(note, settings)
    reject_repeated_lines(note.lines)

    priced = price_lines(db, owner, note, settings.discounts_enabled)
    if paper:
        priced = at_paper_prices(priced, paper.prices)
    money = sale_totals(priced.lines)
    payments = resolve_payments(note, money['total'])
    check_credit_plan(note, payments)
    # Also before any stock moves: a sale that cannot be invoiced is refused
    # with the shelf untouched.
    plan = (prepare_invoice(db, owner, settings,
                            InvoiceDraft(priced.lines, priced.products, payments,
                                         paper.codes if paper else None))
            if settings.invoicing_enabled else None)
    take_units(db, owner, priced, created_by)

    stamp = now_iso()
    item = SaleItem(
        owner = owner,
        sale_id = document_id(stamp),
        number = sale_number(db, owner, settings.sale_series),
        status = SaleStatus.ISSUED.value,
        payment_method = primary_method(payments).value,
        payments = [payment.model_dump(mode = 'json') for payment in payments],
        lines = [line.model_dump(mode = 'json') for line in priced.lines],
        created_by = created_by, created_at = stamp,
        buyer = note.buyer.model_dump(mode = 'json'), notes = note.notes,
        card_number = masked_card(note, [payment.method for payment in payments]),
        cash_session_id = session_id,
        installments = ([part.model_dump(mode = 'json') for part in note.installments]
                        if note.installments else None),
        **money
    )
    # The sale is registered before its invoice: a
    # refusal of the SIN leaves it standing, with its invoice REJECTED. Its
    # own fields go, not a copy: storing it writes the sale's id back in them.
    store_sale(db, item.__dict__)
    if plan is not None:
        _attach_invoice(db, plan, item, paper.issue if paper else None)
        store_sale(db, item.__dict__)
        remember_customer(db, owner, note.buyer, created_by)
        # The buyer of a paper invoice already holds it. One issued offline is
        # valid already; a PENDING one is mailed once the SIN takes it
        # (billing_invoice_submit).
        if paper is None and (item.invoice or {}).get('state') == InvoiceState.OFFLINE.value:
            mail_invoice(db, item.__dict__, settings)

    message = (f'Sale {item.number} issued by {created_by} for {owner}: '
               f'{len(priced.lines)} line(s), total {money["total"]}.')
    logger.info(message)
    return sale_out(item.__dict__)


def take_units(
    db: Session,
    owner: str,
    priced: PricedSale,
    taken_by: str
) -> None:
    '''
        Takes the units of the priced lines out of stock, each unit keeping
        the movement it left with, and suggests the orders for what drops
        below its minimum.

        Args:
            db (Session): The database session.
            owner (str): The shop.
            priced (PricedSale): The priced lines and the units they take.
            taken_by (str): Who sells.
    '''
    _keep_movements(priced.lines, draw_down(db, owner, priced.consumption,
                                            StockMove(MovementType.SALE, taken_by)))
    suggest_orders(db, owner, [line.sku for line in priced.lines])


def _keep_movements(
    lines: list[SaleLineOut],
    moved: list[InventoryMovement]
) -> None:
    '''
        Each unit sold keeps the stock movement it left with: the lines walk
        the allocations in the order the stock card took them.

        Args:
            lines (list[SaleLineOut]): The priced lines.
            moved (list[InventoryMovement]): The movements, in that order.
    '''
    allocations = [allocation for line in lines for allocation in line.allocations]
    for allocation, movement in zip(allocations, moved, strict = True):
        allocation.movement_id = movement.id


def cancel_sale(
    db: Session,
    owner: str,
    sale_id: str,
    cancelled_by: str,
    reason_code: int | None = None
) -> SaleNoteOut:
    '''
        Cancels a note and returns its units to the batches they left.

        An invoiced note is cancelled at the SIN first: if the SIN refuses,
        nothing here changes, and the shelf never holds units of an invoice
        that is still in force.

        Args:
            db (Session): The database session.
            owner (str): The pharmacy.
            sale_id (str): Note to cancel.
            cancelled_by (str): Who cancels it.
            reason_code (int | None): Code of CANCELLATION_REASONS; required
                when the note is an invoice.

        Returns:
            SaleNoteOut: The cancelled note.

        Raises:
            RegisterNotFoundError: No such note in this pharmacy.
            InvalidInputError: The note was already cancelled, it has returns
                in force, its cancellation was once reverted, an invoice came
                with no reason, or the SIN refused to cancel it.
            ServiceUnavailableError: The note is an invoice and the SIAT is
                unreachable.
    '''
    stored = cancellable_sale(db, owner, sale_id)
    cancel_invoice_of(db, owner, stored, reason_code)
    give_back_units(db, owner, stored, cancelled_by)
    return close_cancelled(db, owner, stored, cancelled_by)


def cancellable_sale(
    db: Session,
    owner: str,
    sale_id: str
) -> dict[str, Any]:
    '''
        A note that may be cancelled, or why not.

        Args:
            db (Session): The database session.
            owner (str): The pharmacy.
            sale_id (str): The note.

        Returns:
            dict[str, Any]: The note as stored.

        Raises:
            RegisterNotFoundError: No such note in this pharmacy.
            InvalidInputError: Already cancelled, with returns in force, with
                collections, or its cancellation once reverted.
    '''
    stored = read_sale(db, owner, sale_id)
    if stored is None:
        raise RegisterNotFoundError(detail = BillingError.SALE_NOT_FOUND.value)
    if stored['status'] == SaleStatus.CANCELLED.value:
        raise InvalidInputError(detail = BillingError.SALE_ALREADY_CANCELLED.value)
    # Its lines would give back units a note already gave back: the returns
    # are cancelled first.
    if standing_notes(stored):
        raise InvalidInputError(detail = ReturnError.SALE_HAS_RETURNS.value)
    require_no_collections(db, sale_id)
    if (stored.get('invoice') or {}).get('reverted_at'):
        raise InvalidInputError(detail = ReversalError.CANCELLATION_REVERTED.value)
    return stored


def give_back_units(
    db: Session,
    owner: str,
    stored: dict[str, Any],
    given_back_by: str
) -> None:
    '''
        Returns every unit of a note to the batch it left.

        Args:
            db (Session): The database session.
            owner (str): The pharmacy.
            stored (dict[str, Any]): The note as stored.
            given_back_by (str): Who cancels it.
    '''
    consumption = {
        line['sku']: [SaleAllocation(**allocation) for allocation in line['allocations']]
        for line in stored['lines']
    }
    give_back(db, owner, consumption, StockMove(MovementType.SALE_REVERSAL, given_back_by))


def cancel_invoice_of(
    db: Session,
    owner: str,
    stored: dict[str, Any],
    reason_code: int | None
) -> None:
    '''
        Cancels the note's invoice at the SIN, when it has one.

        Args:
            db (Session): The database session.
            owner (str): The pharmacy.
            stored (dict[str, Any]): The note as stored; its invoice is updated.
            reason_code (int | None): Code of CANCELLATION_REASONS, required
                for an invoice.

        Raises:
            InvalidInputError: An invoice with no reason, or the SIN refused.
            ServiceUnavailableError: The SIAT is unreachable.
    '''
    if stored.get('invoice'):
        stored['invoice'] = _cancel_invoice(db, owner,
                                            SaleInvoice(**stored['invoice']), reason_code)


def close_cancelled(
    db: Session,
    owner: str,
    stored: dict[str, Any],
    cancelled_by: str
) -> SaleNoteOut:
    '''
        Records a note as cancelled, its units already given back, and tells
        the buyer of an invoice.

        Args:
            db (Session): The database session.
            owner (str): The pharmacy.
            stored (dict[str, Any]): The note as stored.
            cancelled_by (str): Who cancels it.

        Returns:
            SaleNoteOut: The cancelled note.
    '''
    stored['status'] = SaleStatus.CANCELLED.value
    stored['cancelled_at'] = now_iso()
    stored['cancelled_by'] = cancelled_by
    store_sale(db, stored)
    if stored.get('invoice'):
        _mail_cancellation(db, owner, stored)

    message = f'Sale {stored["number"]} cancelled by {cancelled_by} for {owner}.'
    logger.info(message)
    return sale_out(stored)


def resend_invoice(
    db: Session,
    owner: str,
    sale_id: str
) -> SaleNoteOut:
    '''
        Mails the invoice of a sale to its buyer again: after a failed send,
        or because the buyer asked for it.

        Args:
            db (Session): The database session.
            owner (str): The shop.
            sale_id (str): The sale.

        Returns:
            SaleNoteOut: The sale, with when the mail went out.

        Raises:
            RegisterNotFoundError: No such sale in this shop.
            InvalidInputError: The sale has no invoice, it is still PENDING,
                or its buyer no email.
            ServiceUnavailableError: SES did not take the mail.
    '''
    stored = read_invoiced_sale(db, owner, sale_id)
    # Not valid yet: it is mailed by itself once the SIN takes it.
    if stored['invoice'].get('state') == InvoiceState.PENDING.value:
        raise InvalidInputError(detail = BillingError.INVOICE_NOT_YET_AT_SIN.value)
    if not buyer_email(stored):
        raise InvalidInputError(detail = BillingError.BUYER_WITHOUT_EMAIL.value)
    if not mail_invoice(db, stored, get_settings(db, owner)):
        raise ServiceUnavailableError(detail = BillingError.MAIL_NOT_SENT.value)
    return sale_out(stored)


def mail_invoice(
    db: Session,
    stored: dict[str, Any],
    settings: SettingsResponse
) -> bool:
    '''
        Mails an invoice when its buyer gave an address, and keeps when it
        went out. A failure leaves the sale as it was: the invoice is valid
        anyway, and the sale shows it was not sent.

        Args:
            db (Session): The database session.
            stored (dict[str, Any]): The sale as stored, with its invoice.
            settings (SettingsResponse): The shop.

        Returns:
            bool: Whether SES took the mail.
    '''
    if not buyer_email(stored):
        return False
    sent = send_invoice(sale_out(stored), stored['invoice_xml'], settings)
    if sent:
        stored['invoice']['emailed_at'] = now_iso()
        store_sale(db, stored)
    return sent


def _mail_cancellation(
    db: Session,
    owner: str,
    stored: dict[str, Any]
) -> None:
    '''
        Tells the buyer, when they gave an address, that their invoice was
        cancelled and why, the reason named as the SIN's catalogue names it.

        Args:
            db (Session): The database session.
            owner (str): The shop.
            stored (dict[str, Any]): The cancelled sale as stored.
    '''
    if not buyer_email(stored):
        return
    code = str(stored['invoice'].get('cancellation_reason'))
    reasons = {entry.code: entry.description for entry in get_catalog(
        db, owner, SiatCatalog.CANCELLATION_REASONS).entries}
    send_cancellation(Cancellation(sale_out(stored), reasons.get(code, code)),
                      get_settings(db, owner))


def _attach_invoice(
    db: Session,
    plan: InvoicePlan,
    item: SaleItem,
    manual: ManualIssue | None = None
) -> None:
    '''
        Issues the invoice of a registered sale, and keeps it with it.

        Args:
            db (Session): The database session.
            plan (InvoicePlan): What `prepare_invoice` gathered.
            item (SaleItem): The sale, already stored.
            manual (ManualIssue | None): A paper invoice being transcribed.
    '''
    issued = (issue_manual_invoice(plan, sale_out(item.__dict__), manual) if manual
              else issue_invoice(db, item.owner, plan, sale_out(item.__dict__)))
    item.invoice = issued.invoice.model_dump(mode = 'json')
    item.invoice_xml = issued.xml


def _cancel_invoice(
    db: Session,
    owner: str,
    invoice: SaleInvoice,
    reason_code: int | None
) -> dict[str, Any]:
    '''
        Cancels the invoice of a note, where the SIN holds it.

        One issued offline is not at the SIN yet, and there is nothing to
        cancel there until its package is validated; one PENDING is still on
        its way to it. One the SIN observed was
        never valid there, so it is cancelled here only.

        Args:
            db (Session): The database session.
            owner (str): The pharmacy.
            invoice (SaleInvoice): The invoice of the note.
            reason_code (int | None): Code of CANCELLATION_REASONS.

        Returns:
            dict[str, Any]: The invoice, cancelled, as the note stores it.

        Raises:
            InvalidInputError: No reason, an invoice still waiting for its
                package or still PENDING, past the ninth of the following month, or the SIN
                refused to cancel it.
    '''
    if reason_code is None:
        raise InvalidInputError(detail = BillingError.CANCELLATION_REASON_REQUIRED.value)
    if invoice.state in (InvoiceState.OFFLINE, InvoiceState.PENDING):
        raise InvalidInputError(detail = BillingError.INVOICE_NOT_YET_AT_SIN.value)
    if get_current_time_gmt().date() > cancellation_deadline(invoice.issued_at):
        raise InvalidInputError(detail = BillingError.CANCELLATION_DEADLINE_PASSED.value)
    if invoice.state == InvoiceState.OBSERVED:
        cancelled = invoice.model_copy(update = {'state': InvoiceState.CANCELLED,
                                                 'cancellation_reason': reason_code})
    else:
        cancelled = cancel_at_sin(db, owner, invoice, reason_code)
    return cancelled.model_dump(mode = 'json')


def get_sale(
    db: Session,
    owner: str,
    sale_id: str
) -> SaleNoteOut:
    '''
        One note, as it prints.

        Args:
            db (Session): The database session.
            owner (str): The pharmacy.
            sale_id (str): Note to read.

        Returns:
            SaleNoteOut: The note.

        Raises:
            RegisterNotFoundError: No such note in this pharmacy.
    '''
    stored = read_sale(db, owner, sale_id)
    if stored is None:
        raise RegisterNotFoundError(detail = BillingError.SALE_NOT_FOUND.value)
    return sale_out(stored)


def sale_qr(
    db: Session,
    owner: str,
    sale_id: str
) -> InvoiceQrOut:
    '''
        The QR the invoice of a sale prints.

        Args:
            db (Session): The database session.
            owner (str): The pharmacy.
            sale_id (str): Note whose invoice is printed.

        Returns:
            InvoiceQrOut: The QR as inline SVG.

        Raises:
            RegisterNotFoundError: No such note in this pharmacy.
            InvalidInputError: SALE_NOT_INVOICED, an internal note.
    '''
    sale = get_sale(db, owner, sale_id)
    if sale.invoice is None:
        raise InvalidInputError(detail = BillingError.SALE_NOT_INVOICED.value)
    return InvoiceQrOut(sale_id = sale_id, svg = qr_svg(sale.invoice.qr_url))


def stored_sales(
    db: Session,
    owner: str,
    date_from: str | None = None,
    date_to: str | None = None,
    newest_first: bool = True
) -> list[dict[str, Any]]:
    '''
        The sales of a window as stored.

        The identifier starts with the issue timestamp, so a day is a bounded
        Query on the sort key and not a filter over everything the pharmacy
        ever sold.

        Args:
            db (Session): The database session.
            owner (str): The pharmacy.
            date_from (str | None): First day, ISO date.
            date_to (str | None): Last day, ISO date.
            newest_first (bool): Newest first, as a list shows them; oldest
                first otherwise.

        Returns:
            list[dict[str, Any]]: The sales, with their notes and invoices.
    '''
    return sales_between(db, owner, date_window(date_from, date_to), newest_first)


def list_sales(
    db: Session,
    owner: str,
    date_from: str | None = None,
    date_to: str | None = None
) -> SaleNotesResponse:
    '''
        The notes of a window, newest first (`stored_sales`).

        Args:
            db (Session): The database session.
            owner (str): The pharmacy.
            date_from (str | None): First day, ISO date.
            date_to (str | None): Last day, ISO date.

        Returns:
            SaleNotesResponse: Notes and what they add up to.
    '''
    items = [sale_out(row) for row in stored_sales(db, owner, date_from, date_to)]
    charged = round(sum(item.total for item in items
                        if item.status == SaleStatus.ISSUED), MONEY_DECIMALS)
    return SaleNotesResponse(items = items, total = len(items), total_amount = charged)


def read_invoiced_sale(
    db: Session,
    owner: str,
    sale_id: str
) -> dict[str, Any]:
    '''
        A sale that carries an invoice, as stored.

        Args:
            db (Session): The database session.
            owner (str): The shop.
            sale_id (str): The sale.

        Returns:
            dict[str, Any]: The sale.

        Raises:
            RegisterNotFoundError: No such sale in this shop.
            InvalidInputError: SALE_NOT_INVOICED.
    '''
    stored = read_sale(db, owner, sale_id)
    if stored is None:
        raise RegisterNotFoundError(detail = BillingError.SALE_NOT_FOUND.value)
    if not stored.get('invoice'):
        raise InvalidInputError(detail = BillingError.SALE_NOT_INVOICED.value)
    return stored


def read_sale(
    db: Session,
    owner: str,
    sale_id: str
) -> dict[str, Any] | None:
    '''
        One stored note, or None.

        Args:
            db (Session): The database session.
            owner (str): The pharmacy.
            sale_id (str): Note to read.

        Returns:
            dict[str, Any] | None: The item as stored.
    '''
    return find_sale(db, owner, sale_id)


def sale_out(stored: dict[str, Any]) -> SaleNoteOut:
    '''
        A stored note as the API returns it.

        Args:
            stored (dict[str, Any]): The sale item.

        Returns:
            SaleNoteOut: The note.
    '''
    # The XML stays in the table: it is the legal document a package and an
    # e-mail carry, not part of what a note answers.
    fields = {key: value for key, value in stored.items()
              if key not in (OWNER_KEY, 'invoice_xml')}
    fields['buyer'] = Buyer(**(fields.get('buyer') or {}))
    fields['payments'] = stored_payments(stored)
    fields['lines'] = [SaleLineOut(**line) for line in fields['lines']]
    return SaleNoteOut(
        **fields,
        margin = round(stored['total'] - stored['cost'], MONEY_DECIMALS)
    )
