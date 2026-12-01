'''
    Pharmacy billing: the invoice of a sale handed to the SIN, apart from the sale.

    The SIN can take longer to receive an invoice than API Gateway lets a
    request wait, and then the till shows an error for a sale already made.
    So the sale answers at once with its invoice PENDING, and the sending runs
    in another invocation: the sale leaves its request in the service's own
    FIFO queue, in the shop's line so its invoices reach the SIN in the order
    of their numbers, with the cashier's token. The same request can be made
    by hand (the portal offers it for an invoice that stays PENDING): the
    sale's row is locked while it is sent, and an invoice no longer PENDING is
    left as it is, so it is never sent twice. A credit note goes the same
    way, in the same line (`billing_credit_note_submit.py`), and so does a
    recovery from contingency asked by hand: it sends every offline invoice
    in packages, longer than a request may wait.
'''
from typing import Any
from urllib.parse import quote

from fastapi import Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from core.environment import load_and_validate_env_vars
from core.exceptions import RegisterNotFoundError
from core.logger_config import custom_logger as logger
from models.billing import Shop
from models.billing_sales import Sale
from schemas.billing import BillingError, SaleNoteOut
from schemas.billing_siat import InvoiceState, RecoveryOut, SaleInvoice
from services.billing import get_settings
from services.billing_contingency import contingency_status
from services.billing_after_commit import after_commit
from services.billing_bridge import queue_request
from services.billing_invoice_again import stored_plan
from services.billing_invoicing import IssuedInvoice, submit_invoice
from services.billing_sale_records import store_sale
from services.billing_sales import mail_invoice, read_sale, sale_out

INVOICE_QUEUE_URL = load_and_validate_env_vars({'BILLING_INVOICE_QUEUE_URL': str})[
    'BILLING_INVOICE_QUEUE_URL']

RECOVER_PATH = '/v1/billing/siat/contingency/recover'


def submit_path(sale_id: str) -> str:
    '''
        The route that hands the invoice of a sale to the SIN.

        Args:
            sale_id (str): The sale.
    '''
    return f'/v1/billing/sales/{quote(sale_id, safe = "")}/invoice/submit'


def queue_sending(
    db: Session,
    owner: str,
    path: str,
    request: Request | None
) -> None:
    '''
        Leaves a sending to the SIN in the queue, in the shop's line, with the
        caller's token, once the request that made it is committed. Without a
        token nothing is queued: the document waits PENDING to be sent by hand.

        Args:
            db (Session): The session of the request.
            owner (str): The shop, whose line keeps its documents in order.
            path (str): The route that sends it.
            request (Request | None): The incoming request, for the token.
    '''
    authorization = request.headers.get('Authorization') if request is not None else None
    if not authorization:
        error_msg = f'{path} of {owner} not queued: no token; it waits to be sent by hand.'
        logger.warning(error_msg)
        return
    sent = {'method': 'POST', 'path': path, 'body': {}, 'authorization': authorization}
    after_commit(db, lambda: queue_request(INVOICE_QUEUE_URL, owner, sent))


def queue_invoice_submission(
    db: Session,
    owner: str,
    sale: SaleNoteOut,
    request: Request | None
) -> None:
    '''
        Leaves the sending of a PENDING invoice in the queue, once the sale is
        committed; an invoice already issued (offline) or none leaves nothing.

        Args:
            db (Session): The session of the sale.
            owner (str): The shop, whose line keeps its invoices in order.
            sale (SaleNoteOut): The sale just registered or invoiced again.
            request (Request | None): The incoming request, for the token.
    '''
    if sale.invoice is None or sale.invoice.state is not InvoiceState.PENDING:
        return
    queue_sending(db, owner, submit_path(sale.sale_id), request)


def queue_recovery(
    db: Session,
    owner: str,
    request: Request | None
) -> RecoveryOut:
    '''
        Leaves the recovery from contingency in the queue, when the point of
        sale is offline; the scheduled run would try it anyway.

        Args:
            db (Session): The database session.
            owner (str): The shop.
            request (Request | None): The incoming request, for the token.

        Returns:
            RecoveryOut: Recovered when there was nothing to recover; otherwise
                not yet, and whether it was queued.
    '''
    if not contingency_status(db, owner).offline:
        return RecoveryOut(recovered = True)
    queued = bool(request is not None and request.headers.get('Authorization'))
    queue_sending(db, owner, RECOVER_PATH, request)
    return RecoveryOut(recovered = False, queued = queued)


def lock_sale(
    db: Session,
    owner: str,
    sale_id: str
) -> dict[str, Any]:
    '''
        A sale of the shop read under its row lock, so that two sendings of
        one of its documents never run at once: the second waits here and
        then finds the document no longer PENDING.

        Args:
            db (Session): The database session.
            owner (str): The shop.
            sale_id (str): The sale.

        Returns:
            dict[str, Any]: The sale as stored.

        Raises:
            RegisterNotFoundError: No such sale in this shop.
    '''
    locked = sale_id.isdigit() and db.execute(
        select(Sale.id).join(Shop, Sale.shop_id == Shop.id)
        .where(Shop.owner == owner, Sale.id == int(sale_id)).with_for_update()
    ).scalar_one_or_none() is not None
    stored = read_sale(db, owner, sale_id) if locked else None
    if stored is None:
        raise RegisterNotFoundError(detail = BillingError.SALE_NOT_FOUND.value)
    return stored


def submit_sale_invoice(
    db: Session,
    owner: str,
    sale_id: str
) -> SaleNoteOut:
    '''
        Hands the PENDING invoice of a sale to the SIN, and mails it to the
        buyer once it is valid. An invoice no longer PENDING is left as it is.

        Args:
            db (Session): The database session.
            owner (str): The shop.
            sale_id (str): The sale.

        Returns:
            SaleNoteOut: The sale with its invoice — accepted, issued offline,
                refused (it can be issued again), or as it already was.

        Raises:
            RegisterNotFoundError: No such sale in this shop.
    '''
    stored = lock_sale(db, owner, sale_id)
    invoice: dict[str, Any] = stored.get('invoice') or {}
    if invoice.get('state') != InvoiceState.PENDING.value:
        return sale_out(stored)

    settings = get_settings(db, owner)
    issued = submit_invoice(db, owner, stored_plan(db, owner, stored, settings), sale_out(stored),
                            IssuedInvoice(invoice = SaleInvoice(**invoice),
                                          xml = stored['invoice_xml']))
    stored['invoice'] = issued.invoice.model_dump(mode = 'json')
    stored['invoice_xml'] = issued.xml
    store_sale(db, stored)
    if issued.invoice.state is not InvoiceState.REJECTED:
        mail_invoice(db, stored, settings)

    message = (f'Invoice {invoice["number"]} of sale {stored["number"]} sent for {owner}: '
               f'{issued.invoice.state.value}.')
    logger.info(message)
    return sale_out(stored)
