'''
    The receipts and orders the warehouse registers directly, and VENDER
    confirming them: orchestration between the HTTP layer and the services.
'''
from sqlalchemy.orm import Session
from fastapi import Request

from core.utils import audit_event, handle_service_errors
from schemas.wms_direct import ConfirmIn, ConfirmOut, PendingResponse
from schemas.wms_inbound import DocumentBody, InboundAccepted
from schemas.wms_outbound import OutboundAccepted, OutboundBody
from services import wms_direct

SERVICE = 'WMS'


@handle_service_errors(SERVICE)
@audit_event(SERVICE, 'InboundRequest', 'CREATE', id_field = 'request_id')
async def direct_receipt_controller(
    db: Session,
    owner: str,
    receipt: DocumentBody,
    request: Request, # pylint: disable=unused-argument
    current_user: str
) -> InboundAccepted:
    '''
        Registers a receipt without VENDER.
    '''
    return wms_direct.direct_receipt(db, owner, receipt, current_user)


@handle_service_errors(SERVICE)
@audit_event(SERVICE, 'OutboundOrder', 'CREATE', id_field = 'order_id')
async def direct_order_controller(
    db: Session,
    owner: str,
    order: OutboundBody,
    request: Request, # pylint: disable=unused-argument
    current_user: str
) -> OutboundAccepted:
    '''
        Registers a dispatch order without VENDER.
    '''
    return wms_direct.direct_order(db, owner, order, current_user)


@handle_service_errors(SERVICE)
async def list_pending_controller(
    db: Session,
    owner: str,
    request: Request, # pylint: disable=unused-argument
    current_user: str # pylint: disable=unused-argument
) -> PendingResponse:
    '''
        The direct documents VENDER has not confirmed.
    '''
    return wms_direct.list_pending(db, owner)


@handle_service_errors(SERVICE)
@audit_event(SERVICE, 'DirectDocument', 'CONFIRM', id_field = 'document_id')
async def confirm_direct_controller(
    db: Session,
    owner: str,
    confirmation: ConfirmIn,
    request: Request, # pylint: disable=unused-argument
    current_user: str
) -> ConfirmOut:
    '''
        VENDER confirms a direct document with its id.
    '''
    return wms_direct.confirm_direct(db, owner, confirmation, current_user)
