'''
    Pharmacy billing: the exchange of a sale.

    Cancelling the invoice is as if the sale had not happened, but it carries
    the buyer's obligation to take something of the same value or more: the
    difference in the shop's favour is paid at once by any means, never in
    instalments, and a new sale is
    issued as any other, with its own invoice. For the same amount nothing
    of that happens: to the SIN the product is indifferent, so the sale keeps
    its invoice and only stock moves. For more, the sale is replaced in full:
    its units go back to their batches, its invoice is cancelled at the SIN
    with the cancellation that already exists, and the new sale is paid with
    what the first one paid plus the difference. Without an invoice it is
    only stock and till. The shop allows it with its switch and within its
    window; a sale with a part on credit is never exchanged.

    A sale without an invoice may also be replaced by less: it is the
    partial return of an internal note, a simple matter of stock and till,
    allowed with the shop's switch for returns; the difference goes back by
    the means it was paid with, the cash out of the caller's till. An
    invoice is never replaced by less.

    The money the first sale brought stays in its till: the till counts the
    sale it replaced, and the new sale only for the difference, so a till
    already closed keeps what it counted.
'''
from enum import Enum
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from core.exceptions import InvalidInputError
from core.logger_config import custom_logger as logger
from core.utils import get_current_time_gmt
from models.billing_catalog import Product
from models.billing_sales import Sale
from schemas.billing import Buyer, Payment, PaymentMethod, SaleNoteIn, SaleNoteOut
from schemas.billing_exchanges import ExchangeError, SaleExchange
from schemas.billing_returns import ReturnError
from services.billing import MONEY_DECIMALS, get_settings, stored_payments
from services.billing_cash import require_cash, require_sale_session
from services.billing_payments import split_refund
from services.billing_sale_pricing import PricedSale, price_lines, sale_totals
from services.billing_sales import (
    cancel_invoice_of,
    cancellable_sale,
    close_cancelled,
    give_back_units,
    issue_sale,
    read_sale,
    sale_out,
    take_units
)
from services.billing_sale_records import line_rows
from services.billing_shop import shop_of


def exchange_sale(
    db: Session,
    owner: str,
    exchange: SaleExchange,
    exchanged_by: str
) -> SaleNoteOut:
    '''
        Replaces a sale with what the buyer leaves with, worth the same or
        more, the difference paid as the buyer chooses.

        Args:
            db (Session): The database session.
            owner (str): The shop.
            exchange (SaleExchange): The sale and what replaces it.
            exchanged_by (str): Who makes the exchange; the new sale goes
                into their open till.

        Returns:
            SaleNoteOut: The new sale.

        Raises:
            RegisterNotFoundError: No such sale in this shop.
            InvalidInputError: The sale cannot be cancelled, the shop takes
                no exchanges (or no returns, for less), its window passed, a
                part on credit, the difference on credit, an invoice for
                less, a till without the cash to give back, or whatever
                refuses a sale or the cancellation of its invoice.
            ServiceUnavailableError: The SIAT is unreachable.
    '''
    stored = cancellable_sale(db, owner, exchange.sale_id)
    body = exchange.body
    if body.payment_method is PaymentMethod.CREDIT:
        raise InvalidInputError(detail = ExchangeError.EXCHANGE_DIFFERENCE_ON_CREDIT.value)
    # Its units back first: what the buyer keeps is sold again.
    give_back_units(db, owner, stored, exchanged_by)
    note = SaleNoteIn(buyer = Buyer(**(stored.get('buyer') or {})), notes = stored.get('notes'),
                      lines = body.lines,
                      card_number = body.card_number or stored.get('card_number'))
    priced = price_lines(db, owner, note, get_settings(db, owner).discounts_enabled)
    difference = round(sale_totals(priced.lines)['total'] - stored['total'], MONEY_DECIMALS)
    # Before the SIN: an invoice replaced by less cancels nothing.
    if difference < 0 and stored.get('invoice'):
        raise InvalidInputError(detail = ExchangeError.EXCHANGE_FOR_LESS.value)
    shop = shop_of(db, owner)
    switch = ((shop.returns_enabled, ReturnError.RETURNS_DISABLED) if difference < 0
              else (shop.exchanges_enabled, ExchangeError.EXCHANGES_DISABLED))
    check_shop_policy(stored, (switch[0], shop.return_window_hours),
                      (switch[1], ExchangeError.EXCHANGE_WINDOW_PASSED,
                       ExchangeError.EXCHANGE_ON_CREDIT_SALE))
    if difference == 0 and not stored.get('credit_notes'):
        return _swap(db, owner, stored, priced, exchanged_by)
    if difference < 0:
        refunds = split_refund(stored, -difference)
        require_cash(db, owner, require_sale_session(db, owner, exchanged_by),
                     sum(part.amount for part in refunds if part.method is PaymentMethod.CASH))
        payments = _less(stored, refunds)
    else:
        payments = _payments(stored, (body.payment_method, difference))
    note = note.model_copy(update = {'payments': payments})
    cancel_invoice_of(db, owner, stored, body.reason_code)
    close_cancelled(db, owner, stored, exchanged_by)
    issued = issue_sale(db, owner, note, exchanged_by)
    # Through the relationship, so the sale replaced knows its replacement at once.
    db.get(Sale, int(issued.sale_id)).replaces = db.get(Sale, int(stored['sale_id']))
    db.flush()

    message = (f'Sale {stored["number"]} of {owner} exchanged by {exchanged_by} for '
               f'{issued.number}: difference {difference}.')
    logger.info(message)
    return sale_out(read_sale(db, owner, issued.sale_id))


def _swap(
    db: Session,
    owner: str,
    stored: dict[str, Any],
    priced: PricedSale,
    exchanged_by: str
) -> SaleNoteOut:
    '''
        An exchange for the same amount: only stock moves. The sale keeps its
        number, its invoice —to the SIN the product is indifferent— and its
        payments; its lines become what the buyer leaves with, whose units
        leave the shelf as those given back returned to it.

        Args:
            db (Session): The database session.
            owner (str): The shop.
            stored (dict[str, Any]): The sale as stored, its units already back.
            priced (PricedSale): What the buyer leaves with.
            exchanged_by (str): Who makes the exchange.

        Returns:
            SaleNoteOut: The same sale, with its new lines.
    '''
    take_units(db, owner, priced, exchanged_by)
    products = {product.sku: product.id for product in db.execute(
        select(Product).where(Product.shop_id == shop_of(db, owner).id)).scalars()}
    db.get(Sale, int(stored['sale_id'])).lines = line_rows(
        products, [line.model_dump(mode = 'json') for line in priced.lines])
    db.flush()
    message = (f'Sale {stored["number"]} of {owner} exchanged by {exchanged_by} for the '
               f'same amount: {len(priced.lines)} line(s), invoice kept.')
    logger.info(message)
    return sale_out(read_sale(db, owner, stored['sale_id']))


def check_shop_policy(
    stored: dict[str, Any],
    policy: tuple[bool, int | None],
    refusals: tuple[Enum, Enum, Enum]
) -> None:
    '''
        What the shop allows after a sale, the same for a return and an
        exchange: its switch on, within the hours it chose, and never a sale
        with a part on credit.

        Args:
            stored (dict[str, Any]): The sale as stored.
            policy (tuple[bool, int | None]): The switch and the window in hours.
            refusals (tuple[Enum, Enum, Enum]): The codes for a switch off, a
                window passed and a sale on credit.

        Raises:
            InvalidInputError: With the code of the first rule broken.
    '''
    enabled, hours = policy
    switched_off, window_passed, on_credit = refusals
    if not enabled:
        raise InvalidInputError(detail = switched_off.value)
    if get_current_time_gmt() > (datetime.fromisoformat(stored['created_at'])
                                 + timedelta(hours = hours)):
        raise InvalidInputError(detail = window_passed.value)
    if any(part['method'] == PaymentMethod.CREDIT.value for part in stored_payments(stored)):
        raise InvalidInputError(detail = on_credit.value)


def _payments(
    stored: dict[str, Any],
    difference: tuple[PaymentMethod, float]
) -> list[Payment]:
    '''
        What pays the new sale: every means the first one was paid with, and
        the difference added to its own means.

        Args:
            stored (dict[str, Any]): The sale replaced.
            difference (tuple[PaymentMethod, float]): How the difference is
                paid, and how much; nothing to add at zero.

        Returns:
            list[Payment]: One part per means.
    '''
    method, amount = difference
    paid = {PaymentMethod(part['method']): part['amount'] for part in stored_payments(stored)}
    if amount > 0:
        paid[method] = round(paid.get(method, 0.0) + amount, MONEY_DECIMALS)
    return [Payment(method = method, amount = amount) for method, amount in paid.items()]


def _less(
    stored: dict[str, Any],
    refunds: list[Payment]
) -> list[Payment]:
    '''
        What pays a note replaced by less: every means the first one was
        paid with, less what goes back by it.

        Args:
            stored (dict[str, Any]): The note replaced.
            refunds (list[Payment]): What goes back, per means.

        Returns:
            list[Payment]: One part per means still paying something.
    '''
    paid = {PaymentMethod(part['method']): part['amount'] for part in stored_payments(stored)}
    for refund in refunds:
        paid[refund.method] = round(paid[refund.method] - refund.amount, MONEY_DECIMALS)
    return [Payment(method = method, amount = amount)
            for method, amount in paid.items() if amount > 0]
