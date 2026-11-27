'''
    The receipts and orders the warehouse registers directly when VENDER
    cannot be reached.

    A direct document runs like one of VENDER's: a receipt is placed at
    once and an order taken out at once when the warehouse is in use. It
    waits without VENDER's id until VENDER reads the pending ones, records
    each on its side and confirms it with the id it gave it; from then on a
    message of VENDER with that id is a resend of the same document, never
    a new one, so nothing is recorded twice.
'''
from sqlalchemy import select
from sqlalchemy.orm import Session

from core.exceptions import RegisterAlreadyExistsError, RegisterNotFoundError
from core.logger_config import custom_logger as logger
from models.wms import Warehouse
from models.wms_inbound import InboundRequest
from models.wms_outbound import OutboundOrder
from schemas.wms_direct import (
    ConfirmIn,
    ConfirmOut,
    DirectError,
    DirectKind,
    PendingDocument,
    PendingLine,
    PendingResponse
)
from schemas.wms_inbound import DocumentBody, DocumentMark, InboundAccepted, InboundError
from schemas.wms_outbound import OutboundAccepted, OutboundBody
from services.wms_discrepancies import find_sent
from services.wms_inbound import record_receipt
from services.wms_members import sees
from services.wms_outbound import take_order
from services.wms_placement import place_received
from services.wms_vender import find_vender_warehouse

_DIRECT = DocumentMark(vender_id = None, direct = True)
_MODELS: dict[DirectKind, type[InboundRequest] | type[OutboundOrder]] = {
    DirectKind.RECEIPT: InboundRequest, DirectKind.ORDER: OutboundOrder}


def _check_facility(
    db: Session,
    client: str,
    warehouse_code: str
) -> None:
    '''
        Refuses a direct document into or out of a warehouse whose facility
        the caller does not see, as if it did not exist.

        Args:
            db (Session): The database session.
            client (str): The company the token names.
            warehouse_code (str): VENDER's code of the warehouse.

        Raises:
            RegisterNotFoundError: WAREHOUSE_NOT_FOUND.
    '''
    vender_warehouse = find_vender_warehouse(db, client, warehouse_code)
    if vender_warehouse is None:
        return
    warehouse = db.scalar(select(Warehouse).where(
        Warehouse.vender_warehouse_id == vender_warehouse.id, Warehouse.is_active.is_(True)))
    if warehouse is not None and not sees(warehouse.facility_id):
        raise RegisterNotFoundError(detail = InboundError.WAREHOUSE_NOT_FOUND.value)


def direct_receipt(
    db: Session,
    client: str,
    data: DocumentBody,
    user: str
) -> InboundAccepted:
    '''
        Registers a receipt in the warehouse, without VENDER, and places it
        at once when the warehouse is in use.

        Args:
            db (Session): The database session.
            client (str): The company the token names.
            data (DocumentBody): The receipt, by VENDER's codes.
            user (str): Who registers it.

        Returns:
            InboundAccepted: As a receipt from VENDER.

        Raises:
            RegisterNotFoundError: WAREHOUSE_NOT_FOUND for a facility the
                caller does not see.
    '''
    _check_facility(db, client, data.warehouse_code)
    return place_received(db, client, record_receipt(db, (client, user), data, _DIRECT), user)


def direct_order(
    db: Session,
    client: str,
    data: OutboundBody,
    user: str
) -> OutboundAccepted:
    '''
        Registers a dispatch order in the warehouse, without VENDER, and
        takes it out at once when the warehouse is in use.

        Args:
            db (Session): The database session.
            client (str): The company the token names.
            data (OutboundBody): The order, by VENDER's codes.
            user (str): Who registers it.

        Returns:
            OutboundAccepted: As an order from VENDER.

        Raises:
            RegisterNotFoundError: WAREHOUSE_NOT_FOUND for a facility the
                caller does not see.
    '''
    _check_facility(db, client, data.warehouse_code)
    return take_order(db, (client, user), data, _DIRECT)


def _receipt_out(request: InboundRequest) -> PendingDocument:
    '''
        A direct receipt as VENDER reads it.

        Args:
            request (InboundRequest): The receipt.
    '''
    return PendingDocument(
        kind = DirectKind.RECEIPT, document_id = request.id,
        document_date = request.document_date, supplier = request.supplier.code,
        warehouse_code = request.vender_warehouse.code, description = request.description,
        delivery_date = None, customer_code = None, customer_name = None, route_code = None,
        truck_code = None, registered_by = request.received_by,
        registered_at = request.received_at,
        lines = [PendingLine(line_number = line.line_number, sku = line.product.sku,
                             name = line.product.name,
                             lot = line.lot.lot_code if line.lot else None,
                             expiry_date = line.lot.expiry_date if line.lot else None,
                             units = float(line.units), packages = float(line.packages))
                 for line in request.lines])


def _order_out(order: OutboundOrder) -> PendingDocument:
    '''
        A direct order as VENDER reads it.

        Args:
            order (OutboundOrder): The order.
    '''
    return PendingDocument(
        kind = DirectKind.ORDER, document_id = order.id, document_date = order.document_date,
        supplier = order.supplier.code, warehouse_code = order.vender_warehouse.code,
        description = order.description, delivery_date = order.delivery_date,
        customer_code = order.customer_code, customer_name = order.customer_name,
        route_code = order.route_code, truck_code = order.truck_code,
        registered_by = order.received_by, registered_at = order.received_at,
        lines = [PendingLine(line_number = line.line_number, sku = line.product.sku,
                             name = line.product.name, lot = line.lot_code, expiry_date = None,
                             units = float(line.units), packages = float(line.packages))
                 for line in order.lines])


def list_pending(
    db: Session,
    client: str
) -> PendingResponse:
    '''
        The direct receipts and orders VENDER has not confirmed, the oldest first.

        Args:
            db (Session): The database session.
            client (str): The company the token names.
    '''
    receipts = db.scalars(select(InboundRequest).where(
        InboundRequest.client == client, InboundRequest.direct.is_(True),
        InboundRequest.vender_id.is_(None)))
    orders = db.scalars(select(OutboundOrder).where(
        OutboundOrder.client == client, OutboundOrder.direct.is_(True),
        OutboundOrder.vender_id.is_(None)))
    items = [_receipt_out(one) for one in receipts] + [_order_out(one) for one in orders]
    return PendingResponse(items = sorted(items, key = lambda one: (one.registered_at,
                                                                     one.document_id)))


def confirm_direct(
    db: Session,
    client: str,
    data: ConfirmIn,
    user: str
) -> ConfirmOut:
    '''
        Gives a direct document the id VENDER recorded it with. Confirming
        it again with the same id changes nothing.

        Args:
            db (Session): The database session.
            client (str): The company the token names.
            data (ConfirmIn): The document and VENDER's id.
            user (str): VENDER's technical user.

        Returns:
            ConfirmOut: The document with its id.

        Raises:
            RegisterNotFoundError: DOCUMENT_NOT_FOUND, also for one that is
                not direct or is another client's.
            RegisterAlreadyExistsError: ALREADY_CONFIRMED with another id, or
                ID_TAKEN by another document of the same kind.
    '''
    model = _MODELS[data.kind]
    document = db.scalar(select(model).where(model.id == data.document_id,
                                             model.client == client, model.direct.is_(True)))
    if document is None:
        raise RegisterNotFoundError(detail = DirectError.DOCUMENT_NOT_FOUND.value)
    answer = ConfirmOut(kind = data.kind, document_id = document.id, vender_id = data.vender_id)
    if document.vender_id == data.vender_id:
        return answer
    if document.vender_id is not None:
        error_msg = (f'{user} confirmed direct {data.kind.value} {document.id} of {client} as '
                     f'{data.vender_id}; it already is {document.vender_id}.')
        logger.warning(error_msg)
        raise RegisterAlreadyExistsError(detail = DirectError.ALREADY_CONFIRMED.value)
    if find_sent(db, (client, model), data.vender_id) is not None:
        error_msg = (f'{user} confirmed direct {data.kind.value} {document.id} of {client} as '
                     f'{data.vender_id}, taken by another document.')
        logger.warning(error_msg)
        raise RegisterAlreadyExistsError(detail = DirectError.ID_TAKEN.value)
    document.vender_id = data.vender_id
    db.flush()
    message = (f'{user} confirmed direct {data.kind.value} {document.id} of {client} as '
               f'{data.vender_id}.')
    logger.info(message)
    return answer
