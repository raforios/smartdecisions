'''
    A receipt VENDER resent with other quantities, held as a replacement.

    The resend is never applied by itself: it is kept, product by product and
    lot by lot, with what the receipt had when it came, and waits until the
    person in charge or an operator of the facility decides on it
    (`wms_replacement_decisions`). A newer resend replaces the one still
    pending, since it is the latest VENDER said. VENDER reads where the last
    one stands in the receipt's status.
'''
from dataclasses import dataclass
from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from core.logger_config import custom_logger as logger
from models.wms_inbound import InboundRequest, Product
from models.wms_integration import ReceiptReplacement, ReplacementLine
from schemas.wms_inbound import DocumentLineIn, ReplacementStatus, ReplacementView
from services.wms_discrepancies import Difference, Key, units_of

# Quantities come with three decimals: below this, two are the same.
_EPSILON = 1e-6


@dataclass(frozen = True)
class Resend:
    '''
        What a resend with other quantities brings: its date and description,
        its lines that enter with their product, and what the receipt had
        of each product and lot, in units.
    '''
    document_date: date
    description: str | None
    entering: list[tuple[int, DocumentLineIn, Product]]
    recorded: dict[Key, float]


def _sent(entering: list[tuple[int, DocumentLineIn, Product]]) -> dict[Key, ReplacementLine]:
    '''
        The resend's lines by product and lot, adding the lines that repeat
        one; the lot's expiry is the first line's.

        Args:
            entering (list): Each line that enters with its number and product.
    '''
    sent: dict[Key, ReplacementLine] = {}
    for _, line, product in entering:
        key = (product.id, line.lot)
        one = sent.setdefault(key, ReplacementLine(product_id = product.id, lot_code = line.lot,
                                                   expiry_date = line.expiry_date, units = 0,
                                                   packages = 0))
        one.units = float(one.units) + line.units
        one.packages = float(one.packages) + line.packages
    return sent


def hold_replacement(
    db: Session,
    request: InboundRequest,
    resend: Resend,
    user: str
) -> ReceiptReplacement:
    '''
        Keeps a resend with other quantities as the receipt's pending
        replacement, in place of the one still pending, if any.

        Args:
            db (Session): The database session.
            request (InboundRequest): The receipt resent.
            resend (Resend): What the resend brings.
            user (str): VENDER's technical user.

        Returns:
            ReceiptReplacement: The replacement, pending.
    '''
    for older in db.scalars(select(ReceiptReplacement).where(
            ReceiptReplacement.inbound_request_id == request.id,
            ReceiptReplacement.status == ReplacementStatus.PENDING)):
        db.delete(older)
    db.flush()
    sent = _sent(resend.entering)
    lines = []
    keys = resend.recorded.keys() | sent.keys()
    for key in sorted(keys, key = lambda one: (one[0], one[1] or '')):
        line = sent.get(key) or ReplacementLine(product_id = key[0], lot_code = key[1],
                                                expiry_date = None, units = 0, packages = 0)
        line.quantity_recorded = resend.recorded.get(key, 0.0)
        lines.append(line)
    replacement = ReceiptReplacement(client = request.client, inbound_request_id = request.id,
                                     status = ReplacementStatus.PENDING,
                                     document_date = resend.document_date,
                                     description = resend.description, sent_by = user,
                                     lines = lines)
    db.add(replacement)
    db.flush()
    message = (f'{user} resent receipt {request.id} ({request.vender_id}) of {request.client} '
               f'with other quantities: replacement {replacement.id} waits for the warehouse.')
    logger.info(message)
    return replacement


def differences_of(replacement: ReceiptReplacement) -> list[Difference]:
    '''
        The products and lots a replacement changes, from what the receipt
        had when it came.

        Args:
            replacement (ReceiptReplacement): The replacement.
    '''
    return [Difference(line.product, line.lot_code, float(line.quantity_recorded),
                       units_of(line))
            for line in replacement.lines
            if abs(float(line.quantity_recorded) - units_of(line)) > _EPSILON]


def replacement_view(
    db: Session,
    request: InboundRequest
) -> ReplacementView | None:
    '''
        A receipt's last replacement, as VENDER reads it.

        Args:
            db (Session): The database session.
            request (InboundRequest): The receipt.
    '''
    last = db.scalar(select(ReceiptReplacement).where(
        ReceiptReplacement.inbound_request_id == request.id)
        .order_by(ReceiptReplacement.id.desc()).limit(1))
    if last is None:
        return None
    return ReplacementView(status = last.status, sent_at = last.sent_at,
                           decided_at = last.decided_at,
                           differences = [one.out() for one in differences_of(last)])
