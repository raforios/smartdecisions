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
from models.billing_records import (
    OWNER_KEY,
    SALES_TABLE,
    SALE_SORT_KEY,
    SaleItem
)
from schemas.billing import (
    Buyer,
    BillingError,
    SaleAllocation,
    SaleLineIn,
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
    accepted_notes,
    buyer_email,
    date_window,
    document_id,
    get_settings,
    sale_number,
    now_iso,
    products_by_sku,
    read_partition,
    SortBounds,
    stored_payments,
    write_item
)
from services.billing_store import get_item
from services.billing_siat_codes import get_catalog
from services.billing_stock import StockMove, allocate, draw_down, give_back, shop_lots

# Money is rounded where it is charged, never where it is added: totals come
# from already-rounded line amounts, so the printed note adds up.


@dataclass(frozen = True)
class PricedSale:
    '''
        A sale priced against its batches, before anything moves: the lines,
        the units each SKU takes from each batch, and the catalogue — which
        the invoice reads for the SIN codes, so it is read once.
    '''
    lines: list[SaleLineOut]
    consumption: dict[str, list[SaleAllocation]]
    products: dict[str, dict[str, Any]]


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

    priced = _price_lines(db, owner, note, settings.discounts_enabled)
    if paper:
        priced = _at_paper_prices(priced, paper.prices)
    money = _totals(priced.lines)
    payments = resolve_payments(note, money['total'])
    check_credit_plan(note, payments)
    # Also before any stock moves: a sale that cannot be invoiced is refused
    # with the shelf untouched.
    plan = (prepare_invoice(db, owner, settings,
                            InvoiceDraft(priced.lines, priced.products, payments,
                                         paper.codes if paper else None))
            if settings.invoicing_enabled else None)
    _keep_movements(priced.lines, draw_down(db, owner, priced.consumption,
                                            StockMove(MovementType.SALE, created_by)))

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
    if plan is not None:
        _attach_invoice(db, plan, item, priced.consumption,
                        paper.issue if paper else None)
    write_item(db, SALES_TABLE, item.__dict__)
    if plan is not None:
        remember_customer(db, owner, note.buyer, created_by)
        # The buyer of a paper invoice already holds it.
        if paper is None:
            _mail_invoice(db, item.__dict__, settings)

    message = (f'Sale {item.number} issued by {created_by} for {owner}: '
               f'{len(priced.lines)} line(s), total {money["total"]}.')
    logger.info(message)
    return sale_out(item.__dict__)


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


def _price_lines(
    db: Session,
    owner: str,
    note: SaleNoteIn,
    discounts_enabled: bool
) -> PricedSale:
    '''
        Every line priced against the batches it will actually take.

        Nothing is written here: if a line cannot be covered this raises before
        a single unit has moved, which is what keeps a failed sale from leaving
        the shelf short.

        Args:
            db (Session): The database session.
            owner (str): The pharmacy.
            note (SaleNoteIn): What is being sold.
            discounts_enabled (bool): Whether this pharmacy allows discounts.

        Returns:
            PricedSale: The priced lines, the units each SKU takes from each
                batch, and the catalogue they were priced against.

        Raises:
            RegisterNotFoundError: A SKU is not in the catalogue.
            InvalidInputError: The SKU is inactive or there is not enough stock.
    '''
    products = products_by_sku(db, owner)
    lots = _available_lots_by_sku(db, owner)

    lines: list[SaleLineOut] = []
    consumption: dict[str, list[SaleAllocation]] = {}
    for line in note.lines:
        product = products.get(line.sku)
        if product is None:
            raise RegisterNotFoundError(detail = BillingError.PRODUCT_NOT_FOUND.value)
        if not product.get('is_active', True):
            raise InvalidInputError(detail = BillingError.PRODUCT_INACTIVE.value)

        allocations = allocate(lots.get(line.sku, []), line.quantity)
        consumption[line.sku] = allocations
        lines.append(_line_out(line, product['description'],
                               allocations, discounts_enabled))
    return PricedSale(lines = lines, consumption = consumption, products = products)


def _at_paper_prices(
    priced: PricedSale,
    prices: dict[str, float]
) -> PricedSale:
    '''
        The lines charged at what the paper invoice says, whatever the lots
        say now; the units still leave the lots they were allocated from.

        Args:
            priced (PricedSale): The lines priced against the lots.
            prices (dict[str, float]): The paper's unit price per SKU.

        Returns:
            PricedSale: The same units, at the paper's prices.
    '''
    lines = []
    for line in priced.lines:
        price = prices[line.sku]
        allocations = [allocation.model_copy(update = {
            'unit_price': price, 'amount': round(allocation.quantity * price, MONEY_DECIMALS)
        }) for allocation in line.allocations]
        subtotal = round(sum(allocation.amount for allocation in allocations), MONEY_DECIMALS)
        lines.append(line.model_copy(update = {'allocations': allocations,
                                               'subtotal': subtotal, 'total': subtotal}))
    return PricedSale(lines = lines, consumption = priced.consumption,
                      products = priced.products)


def _totals(lines: list[SaleLineOut]) -> dict[str, float]:
    '''
        What the note adds up to.

        The sums are taken over line amounts that were already rounded where
        they are charged, so the printed note adds up to what it says.

        Args:
            lines (list[SaleLineOut]): The priced lines.

        Returns:
            dict[str, float]: subtotal, discount, total and cost.
    '''
    return {
        'subtotal': round(sum(line.subtotal for line in lines), MONEY_DECIMALS),
        'discount': round(sum(line.discount for line in lines), MONEY_DECIMALS),
        'total': round(sum(line.total for line in lines), MONEY_DECIMALS),
        'cost': round(sum(line.cost for line in lines), MONEY_DECIMALS)
    }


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
    stored = read_sale(db, owner, sale_id)
    if stored is None:
        raise RegisterNotFoundError(detail = BillingError.SALE_NOT_FOUND.value)
    if stored['status'] == SaleStatus.CANCELLED.value:
        raise InvalidInputError(detail = BillingError.SALE_ALREADY_CANCELLED.value)
    # Its lines would give back units a note already gave back: the returns
    # are cancelled first.
    if accepted_notes(stored):
        raise InvalidInputError(detail = ReturnError.SALE_HAS_RETURNS.value)
    require_no_collections(db, sale_id)
    if (stored.get('invoice') or {}).get('reverted_at'):
        raise InvalidInputError(detail = ReversalError.CANCELLATION_REVERTED.value)
    if stored.get('invoice'):
        stored['invoice'] = _cancel_invoice(db, owner,
                                            SaleInvoice(**stored['invoice']), reason_code)

    consumption = {
        line['sku']: [SaleAllocation(**allocation) for allocation in line['allocations']]
        for line in stored['lines']
    }
    give_back(db, owner, consumption, StockMove(MovementType.SALE_REVERSAL, cancelled_by))

    stored['status'] = SaleStatus.CANCELLED.value
    stored['cancelled_at'] = now_iso()
    stored['cancelled_by'] = cancelled_by
    write_item(db, SALES_TABLE, stored)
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
            InvalidInputError: The sale has no invoice, or its buyer no email.
            ServiceUnavailableError: SES did not take the mail.
    '''
    stored = read_invoiced_sale(db, owner, sale_id)
    if not buyer_email(stored):
        raise InvalidInputError(detail = BillingError.BUYER_WITHOUT_EMAIL.value)
    if not _mail_invoice(db, stored, get_settings(db, owner)):
        raise ServiceUnavailableError(detail = BillingError.MAIL_NOT_SENT.value)
    return sale_out(stored)


def _mail_invoice(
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
        write_item(db, SALES_TABLE, stored)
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
    consumption: dict[str, list[SaleAllocation]],
    manual: ManualIssue | None = None
) -> None:
    '''
        Issues the invoice of a sale about to be stored, and keeps it with it.

        Args:
            db (Session): The database session.
            plan (InvoicePlan): What `prepare_invoice` gathered.
            item (SaleItem): The sale, still unwritten.
            consumption (dict[str, list[SaleAllocation]]): The units it took,
                to give back if the SIN refuses the invoice.
            manual (ManualIssue | None): A paper invoice being transcribed.

        Raises:
            InvalidInputError: The SIN refused the invoice.
    '''
    try:
        issued = (issue_manual_invoice(plan, sale_out(item.__dict__), manual) if manual
                  else issue_invoice(db, item.owner, plan,
                                     sale_out(item.__dict__)))
    except (InvalidInputError, ServiceUnavailableError):
        # Refused, the sale is not issued: its units go back.
        give_back(db, item.owner, consumption,
                  StockMove(MovementType.SALE_REVERSAL, item.created_by))
        raise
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
        cancel there until its package is validated. One the SIN observed was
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
                package, past the ninth of the following month, or the SIN
                refused to cancel it.
    '''
    if reason_code is None:
        raise InvalidInputError(detail = BillingError.CANCELLATION_REASON_REQUIRED.value)
    if invoice.state == InvoiceState.OFFLINE:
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
    return read_partition(
        db, SALES_TABLE, owner,
        bounds = SortBounds(sort_key = SALE_SORT_KEY,
                            between = date_window(date_from, date_to)),
        descending = newest_first
    )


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


def _line_out(
    line: SaleLineIn,
    description: str,
    allocations: list[SaleAllocation],
    discounts_enabled: bool
) -> SaleLineOut:
    '''
        One sold line with its money.

        Args:
            line (SaleLineIn): The line as sent.
            description (str): What the product is called.
            allocations (list[SaleAllocation]): Units taken from each batch.
            discounts_enabled (bool): Whether this pharmacy allows discounts.

        Returns:
            SaleLineOut: The line as stored and printed.

        Raises:
            InvalidInputError: A discount arrived with discounts turned off, or
                one larger than the line it is discounting.
    '''
    if line.discount and not discounts_enabled:
        raise InvalidInputError(detail = BillingError.DISCOUNTS_DISABLED.value)

    subtotal = round(sum(allocation.amount for allocation in allocations), MONEY_DECIMALS)
    if line.discount > subtotal:
        raise InvalidInputError(detail = BillingError.DISCOUNT_ABOVE_LINE.value)

    cost = round(sum(allocation.quantity * allocation.unit_cost
                     for allocation in allocations), MONEY_DECIMALS)
    return SaleLineOut(
        sku = line.sku, description = description, quantity = line.quantity,
        discount = line.discount, allocations = allocations, subtotal = subtotal,
        total = round(subtotal - line.discount, MONEY_DECIMALS), cost = cost
    )


def _available_lots_by_sku(
    db: Session,
    owner: str
) -> dict[str, list[dict[str, Any]]]:
    '''
        Every batch with units left, grouped by SKU.

        One read for the whole note: a query per line turned a basket of twelve
        items into twelve round trips before anything was charged.

        Args:
            db (Session): The database session.
            owner (str): The pharmacy.

        Returns:
            dict[str, list[dict[str, Any]]]: {sku: lots}.
    '''
    grouped: dict[str, list[dict[str, Any]]] = {}
    for row in shop_lots(db, owner):
        if row.get('quantity_remaining', 0) > 0:
            grouped.setdefault(row['sku'], []).append(row)
    return grouped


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
    return get_item(db, SALES_TABLE, owner, sale_id)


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
