'''
    A Nota de Crédito-Débito numbered and built, before it goes to the SIN.

    A return is registered at once and its note waits PENDING for the SIN, as
    the invoice of a sale does (`billing_credit_note_submit.py` sends it). A
    note the SIN refused is built again under the same number —the SIN never
    registered it— with a new moment and CUF.
'''
from dataclasses import dataclass
from typing import Any

from sqlalchemy.orm import Session

from core.service_parameters import load_parameters
from core.utils import get_current_time_gmt
from schemas.billing import Buyer, CufInput, InvoiceLine, SaleLineOut
from schemas.billing_returns import (
    INVOICE_TYPE_ADJUSTMENT,
    SECTOR_DOCUMENT_CREDIT_DEBIT,
    CreditNoteDocument,
    CreditNoteIssuer,
    CreditNoteLineOut
)
from schemas.billing_siat import SaleInvoice, SiatCodesOut
from services.billing import MONEY_DECIMALS, get_settings, products_by_sku
from services.billing_credit_note_xml import as_sold_line, build_credit_note_xml
from services.billing_invoicing import invoice_lines
from services.billing_shop import take_credit_note_number
from services.billing_siat import build_cuf, siat_stamp
from services.billing_siat_client import Emitter
from services.billing_siat_codes import current_codes, emitter_for

# The VAT rate applied to what is returned (montoEfectivoCreditoDebito): fixed
# by the norm, and a parameter because a norm changes.
PARAMETERS = load_parameters({'BILLING_VAT_RATE': float})


@dataclass(frozen = True)
class NoteStamp:
    '''
        What makes one note unique before the SIN: who issues it, with which
        codes, its number and its CUF, and the moment both carry.
    '''
    emitter: Emitter
    codes: SiatCodesOut
    number: int
    cuf: str
    issued_at: str


def tax_credit(amount: float) -> float:
    '''
        The VAT of what is returned: the note's montoEfectivoCreditoDebito.

        Args:
            amount (float): What is returned.

        Returns:
            float: Its VAT.
    '''
    return round(amount * PARAMETERS['BILLING_VAT_RATE'], MONEY_DECIMALS)


def stamp_note(
    db: Session,
    owner: str,
    number: int | None = None
) -> NoteStamp:
    '''
        Takes the next note number —or keeps the one of a refused note— and
        builds its CUF with the codes in force.

        Args:
            db (Session): The database session.
            owner (str): The shop.
            number (int | None): The number of a note the SIN refused.

        Returns:
            NoteStamp: The note's identity.

        Raises:
            ServiceUnavailableError: The SIAT is unreachable and there are no
                codes in force: a note is only issued online.
    '''
    codes = current_codes(db, owner)
    emitter = emitter_for(db, owner)
    number = number or take_credit_note_number(db, owner, emitter.branch,
                                               emitter.point_of_sale or 0)
    now = get_current_time_gmt()
    # The CUF carries milliseconds and the XML the same moment: cut once.
    moment = now.replace(microsecond = now.microsecond // 1000 * 1000)
    cuf = build_cuf(CufInput(nit = emitter.nit, issued_at = moment, invoice_number = number,
                             branch = emitter.branch, point_of_sale = emitter.point_of_sale or 0,
                             invoice_type = INVOICE_TYPE_ADJUSTMENT,
                             sector_document = SECTOR_DOCUMENT_CREDIT_DEBIT),
                    codes.control_code)
    return NoteStamp(emitter = emitter, codes = codes, number = number, cuf = cuf,
                     issued_at = siat_stamp(moment))


def _invoice_details(
    lines: list[SaleLineOut],
    products: dict[str, dict[str, Any]]
) -> list[InvoiceLine]:
    '''
        Lines as the SIN reads them, one per price, as the invoice carried them.

        Args:
            lines (list[SaleLineOut]): Sold or returned lines.
            products (dict[str, dict[str, Any]]): The catalogue, with SIN codes.

        Returns:
            list[InvoiceLine]: The details.
    '''
    return [detail for line in lines
            for detail in invoice_lines(line, products.get(line.sku, {}))]


@dataclass(frozen = True)
class NoteContent:
    '''
        What a note says: the sale it adjusts, what comes back and who issues it.
    '''
    stored: dict[str, Any]
    returned: list[CreditNoteLineOut]
    returned_by: str


def build_note_xml(
    db: Session,
    owner: str,
    content: NoteContent,
    stamp: NoteStamp
) -> str:
    '''
        The note's XML, the legal document the SIN receives.

        Args:
            db (Session): The database session.
            owner (str): The shop.
            content (NoteContent): The sale, what comes back and who issues it.
            stamp (NoteStamp): The note's identity.

        Returns:
            str: The XML.

        Raises:
            InvalidInputError: A product not homologated.
    '''
    stored = content.stored
    invoice = SaleInvoice(**stored['invoice'])
    products = products_by_sku(db, owner)
    settings = get_settings(db, owner)
    amount = round(sum(line.total for line in content.returned), MONEY_DECIMALS)
    return build_credit_note_xml(
        CreditNoteIssuer(nit = stamp.emitter.nit, trade_name = settings.trade_name,
                         municipality = settings.municipality, phone = settings.phone,
                         branch = stamp.emitter.branch,
                         point_of_sale = stamp.emitter.point_of_sale,
                         address = stamp.codes.address, cufd = stamp.codes.cufd),
        CreditNoteDocument(
            number = stamp.number, cuf = stamp.cuf, issued_at = stamp.issued_at,
            buyer = Buyer(**(stored.get('buyer') or {})), invoice = invoice,
            original_total = stored['total'], returned_total = amount,
            tax_credit = tax_credit(amount),
            legend = invoice.legend, user = content.returned_by,
            original = _invoice_details([SaleLineOut(**line) for line in stored['lines']],
                                        products),
            returned = _invoice_details([as_sold_line(line) for line in content.returned],
                                        products)
        )
    )
