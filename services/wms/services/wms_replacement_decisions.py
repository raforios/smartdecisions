'''
    The warehouse deciding on a receipt VENDER resent with other quantities.

    The person in charge or an operator of the facility checks that the
    quantities are indeed different. Applied, the replacement takes the
    receipt to what VENDER resent: what grew is placed, what shrank is taken
    back from its last locations; it is refused with STOCK_ALREADY_TAKEN
    when what is left of the receipt no longer covers what shrank, and stays
    pending. Refused, the receipt stays as it was and the resend is kept as
    an inconsistency for the report.
'''
from sqlalchemy import select
from sqlalchemy.orm import Session

from core.exceptions import RegisterAlreadyExistsError, RegisterNotFoundError
from core.logger_config import custom_logger as logger
from core.utils import get_current_time_gmt
from models.wms import Warehouse
from models.wms_inbound import InboundRequest
from models.wms_integration import ReceiptReplacement
from schemas.wms_inbound import DocumentLineIn, InboundAccepted, InboundError
from schemas.wms_replacements import (
    ReplacementError,
    ReplacementOut,
    ReplacementQuery,
    ReplacementsResponse,
    ReplacementStatus
)
from services.wms_discrepancies import record_discrepancy
from services.wms_inbound_records import in_scope
from services.wms_members import scoped_warehouses, sees
from services.wms_placement import asked_of, place_received, replace_receipt, short_of_stock
from services.wms_replacements import differences_of


def _out(replacement: ReceiptReplacement) -> ReplacementOut:
    '''
        A replacement with its receipt and its differences.

        Args:
            replacement (ReceiptReplacement): The replacement.
    '''
    request = replacement.request
    return ReplacementOut(
        replacement_id = replacement.id, request_id = request.id, vender_id = request.vender_id,
        vender_warehouse_code = request.vender_warehouse.code,
        supplier_name = request.supplier.name, status = replacement.status,
        sent_by = replacement.sent_by, sent_at = replacement.sent_at,
        decided_by = replacement.decided_by, decided_at = replacement.decided_at,
        differences = [one.out() for one in differences_of(replacement)])


def list_replacements(
    db: Session,
    client: str,
    query: ReplacementQuery
) -> ReplacementsResponse:
    '''
        The client's replacements in one state, the oldest first; for
        someone working in a facility, only of its warehouses.

        Args:
            db (Session): The database session.
            client (str): The company the token names.
            query (ReplacementQuery): The state and, when given, the warehouse.
    '''
    rows = select(ReceiptReplacement).join(InboundRequest).where(
        ReceiptReplacement.client == client, ReceiptReplacement.status == query.status)
    scope = scoped_warehouses(db, query.warehouse_id)
    if scope is not None:
        rows = rows.where(in_scope(InboundRequest, scope))
    found = db.scalars(rows.order_by(ReceiptReplacement.sent_at, ReceiptReplacement.id)).all()
    return ReplacementsResponse(items = [_out(one) for one in found])


def _pending(
    db: Session,
    client: str,
    replacement_id: int
) -> ReceiptReplacement:
    '''
        A replacement still pending, of a receipt in a facility the caller
        sees.

        Args:
            db (Session): The database session.
            client (str): The company the token names.
            replacement_id (int): The replacement.

        Raises:
            RegisterNotFoundError: REPLACEMENT_NOT_FOUND, also for one of a
                facility the caller does not see.
            RegisterAlreadyExistsError: ALREADY_DECIDED.
    '''
    replacement = db.scalar(select(ReceiptReplacement).where(
        ReceiptReplacement.id == replacement_id, ReceiptReplacement.client == client))
    request = replacement.request if replacement else None
    warehouse = request.warehouse if request else None
    if warehouse is None and request is not None:
        warehouse = db.scalar(select(Warehouse).where(
            Warehouse.vender_warehouse_id == request.vender_warehouse_id,
            Warehouse.is_active.is_(True)))
    if replacement is None or (warehouse is not None and not sees(warehouse.facility_id)):
        raise RegisterNotFoundError(detail = ReplacementError.REPLACEMENT_NOT_FOUND.value)
    if replacement.status is not ReplacementStatus.PENDING:
        raise RegisterAlreadyExistsError(detail = ReplacementError.ALREADY_DECIDED.value)
    return replacement


def _decided(
    replacement: ReceiptReplacement,
    status: ReplacementStatus,
    user: str
) -> None:
    '''
        Marks a replacement decided, by whom and when.

        Args:
            replacement (ReceiptReplacement): The replacement.
            status (ReplacementStatus): APPLIED or REFUSED.
            user (str): Who decided.
    '''
    replacement.status = status
    replacement.decided_by = user
    replacement.decided_at = get_current_time_gmt()


def apply_replacement(
    db: Session,
    client: str,
    replacement_id: int,
    user: str
) -> ReplacementOut:
    '''
        Applies a pending replacement to its receipt, placing what grew and
        taking back what shrank.

        Args:
            db (Session): The database session.
            client (str): The company the token names.
            replacement_id (int): The replacement.
            user (str): Who confirms it.

        Returns:
            ReplacementOut: The replacement, applied.

        Raises:
            RegisterNotFoundError: REPLACEMENT_NOT_FOUND.
            RegisterAlreadyExistsError: ALREADY_DECIDED, or
                STOCK_ALREADY_TAKEN when what is left no longer covers it.
    '''
    replacement = _pending(db, client, replacement_id)
    request = replacement.request
    entering = [(number, DocumentLineIn(sku = line.product.sku, units = float(line.units),
                                        packages = float(line.packages), lot = line.lot_code,
                                        expiry_date = line.expiry_date), line.product)
                for number, line in enumerate(replacement.lines, 1)
                if float(line.units) + float(line.packages) > 0]
    if short_of_stock(db, request, asked_of(entering)):
        error_msg = (f'{user} could not apply replacement {replacement.id} of receipt '
                     f'{request.id} of {client}: what is left no longer covers it.')
        logger.warning(error_msg)
        raise RegisterAlreadyExistsError(detail = InboundError.STOCK_ALREADY_TAKEN.value)
    request.document_date, request.description = replacement.document_date, replacement.description
    replace_receipt(db, request, entering, user)
    _decided(replacement, ReplacementStatus.APPLIED, user)
    db.flush()
    place_received(db, client, InboundAccepted(request_id = str(request.id),
                                               status = request.status, lines_received = 0,
                                               lines_rejected = []), user)
    message = (f'{user} applied replacement {replacement.id} to receipt {request.id} of '
               f'{client}: {request.status.value}.')
    logger.info(message)
    return _out(replacement)


def refuse_replacement(
    db: Session,
    client: str,
    replacement_id: int,
    user: str
) -> ReplacementOut:
    '''
        Refuses a pending replacement: the receipt stays as it was and the
        resend is kept as an inconsistency.

        Args:
            db (Session): The database session.
            client (str): The company the token names.
            replacement_id (int): The replacement.
            user (str): Who refuses it.

        Returns:
            ReplacementOut: The replacement, refused.

        Raises:
            RegisterNotFoundError: REPLACEMENT_NOT_FOUND.
            RegisterAlreadyExistsError: ALREADY_DECIDED.
    '''
    replacement = _pending(db, client, replacement_id)
    _decided(replacement, ReplacementStatus.REFUSED, user)
    record_discrepancy(db, replacement.request, InboundError.REPLACEMENT_REFUSED,
                       differences_of(replacement), user)
    message = f'{user} refused replacement {replacement.id} of {client}.'
    logger.info(message)
    return _out(replacement)
