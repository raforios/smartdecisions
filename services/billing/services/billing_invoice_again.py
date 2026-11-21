'''
    Pharmacy billing: issuing again the invoice the SIN refused.

    The sale is registered before its invoice, so a
    refusal leaves it standing with its invoice REJECTED and the SIN's
    messages. Issuing it again builds the invoice from the stored sale —
    with the buyer corrected when that was the reason — under the same
    number, which the SIN never registered.
'''
from sqlalchemy.orm import Session

from core.exceptions import InvalidInputError, RegisterNotFoundError
from core.logger_config import custom_logger as logger
from models.billing_records import SALES_TABLE
from schemas.billing import (
    BillingError,
    Buyer,
    InvoiceAgainIn,
    Payment,
    SaleLineOut,
    SaleNoteOut,
    SaleStatus
)
from schemas.billing_siat import InvoiceState
from services.billing import get_settings, products_by_sku, stored_payments
from services.billing_store import write_item
from services.billing_invoicing import InvoiceDraft, issue_invoice, prepare_invoice
from services.billing_sales import mail_invoice, read_sale, sale_out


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
            SaleNoteOut: The sale with its invoice — accepted, offline, or
                refused again with the SIN's new messages.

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

    settings = get_settings(db, owner)
    lines = [SaleLineOut(**line) for line in stored['lines']]
    plan = prepare_invoice(db, owner, settings, InvoiceDraft(
        lines, products_by_sku(db, owner),
        [Payment(**part) for part in stored_payments(stored)]))
    issued = issue_invoice(db, owner, plan, sale_out(stored), invoice['number'])
    stored['invoice'] = issued.invoice.model_dump(mode = 'json')
    stored['invoice_xml'] = issued.xml
    write_item(db, SALES_TABLE, stored)
    if issued.invoice.state is not InvoiceState.REJECTED:
        mail_invoice(db, stored, settings)

    message = (f'Invoice {invoice["number"]} of sale {stored["number"]} issued again for '
               f'{owner}: {issued.invoice.state.value}.')
    logger.info(message)
    return sale_out(stored)
