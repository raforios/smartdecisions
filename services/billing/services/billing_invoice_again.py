'''
    Pharmacy billing: issuing again the invoice the SIN refused.

    The sale is registered before its invoice, so a
    refusal leaves it standing with its invoice REJECTED and the SIN's
    messages. Issuing it again builds the invoice from the stored sale —
    with the buyer corrected when that was the reason — under the same
    number, which the SIN never registered; refused for its CUFD, with a new
    one.
'''
from typing import Any

from sqlalchemy.orm import Session

from core.exceptions import InvalidInputError, RegisterNotFoundError
from core.logger_config import custom_logger as logger
from schemas.billing import (
    BillingError,
    Buyer,
    InvoiceAgainIn,
    Payment,
    SaleLineOut,
    SaleNoteOut,
    SaleStatus,
    SettingsResponse
)
from schemas.billing_siat import InvoiceState
from services.billing import get_settings, products_by_sku, stored_payments
from services.billing_sale_records import store_sale
from services.billing_invoicing import InvoiceDraft, InvoicePlan, issue_invoice, prepare_invoice
from services.billing_sales import mail_invoice, read_sale, sale_out
from services.billing_siat_codes import renew_refused_cufd


def invoice_again(
    db: Session,
    owner: str,
    sale_id: str,
    again: InvoiceAgainIn
) -> SaleNoteOut:
    '''
        Issues again the refused invoice of a sale.

        Args:
            db (Session): The database session.
            owner (str): The shop.
            sale_id (str): The sale.
            again (InvoiceAgainIn): The corrected buyer, if any.

        Returns:
            SaleNoteOut: The sale with its invoice, PENDING until it is sent
                to the SIN, or issued offline.

        Raises:
            RegisterNotFoundError: No such sale in this shop.
            InvalidInputError: The sale is cancelled or its invoice was not
                refused, or the shop can no longer invoice it.
    '''
    stored = read_sale(db, owner, sale_id)
    if stored is None:
        raise RegisterNotFoundError(detail = BillingError.SALE_NOT_FOUND.value)
    invoice = stored.get('invoice') or {}
    if stored['status'] != SaleStatus.ISSUED.value or \
            invoice.get('state') != InvoiceState.REJECTED.value:
        raise InvalidInputError(detail = BillingError.INVOICE_NOT_REJECTED.value)
    if again.buyer is not None:
        stored['buyer'] = Buyer.model_validate(again.buyer).model_dump(mode = 'json')

    renew_refused_cufd(db, owner, invoice.get('rejections') or [])
    settings = get_settings(db, owner)
    issued = issue_invoice(db, owner, stored_plan(db, owner, stored, settings), sale_out(stored),
                           invoice['number'])
    stored['invoice'] = issued.invoice.model_dump(mode = 'json')
    stored['invoice_xml'] = issued.xml
    store_sale(db, stored)
    # PENDING, it is mailed once the SIN takes it (billing_invoice_submit);
    # issued offline, it is valid already.
    if issued.invoice.state is InvoiceState.OFFLINE:
        mail_invoice(db, stored, settings)

    message = (f'Invoice {invoice["number"]} of sale {stored["number"]} issued again for '
               f'{owner}: {issued.invoice.state.value}.')
    logger.info(message)
    return sale_out(stored)


def stored_plan(
    db: Session,
    owner: str,
    stored: dict[str, Any],
    settings: SettingsResponse
) -> InvoicePlan:
    '''
        What the invoice of a stored sale needs now: its lines and payments as
        they were, the codes and contingency of this moment.

        Args:
            db (Session): The database session.
            owner (str): The shop.
            stored (dict[str, Any]): The sale as stored.
            settings (SettingsResponse): The shop's settings.

        Returns:
            InvoicePlan: Ready to issue or send.
    '''
    return prepare_invoice(db, owner, settings, InvoiceDraft(
        [SaleLineOut(**line) for line in stored['lines']], products_by_sku(db, owner),
        [Payment(**part) for part in stored_payments(stored)]))
