'''
    The receipts and orders the warehouse registers directly when VENDER
    cannot be reached, and VENDER reading and confirming them: HTTP layer.

    Anybody of the client registers them in a facility they see; VENDER
    reads the pending ones and confirms each with its technical user.
'''
from sqlalchemy.orm import Session
from fastapi import APIRouter, Body, Depends, Request, status

from core.db_connection import GET_DB_TRANSACTION
from core.logger_config import custom_logger as logger
from core.security import get_current_owner, get_current_user
from controllers.wms_direct import (
    confirm_direct_controller,
    direct_order_controller,
    direct_receipt_controller,
    list_pending_controller
)
from routes.wms_members import load_caller
from schemas.wms_direct import ConfirmIn, ConfirmOut, PendingResponse
from schemas.wms_inbound import DocumentBody, InboundAccepted
from schemas.wms_outbound import OutboundAccepted, OutboundBody

router = APIRouter(prefix = '/v1/wms/direct', tags = ['WMS — Direct documents'],
                   dependencies = [Depends(load_caller)])


@router.post('/inbound', response_model = InboundAccepted,
             status_code = status.HTTP_201_CREATED)
async def direct_receipt_endpoint(
    request: Request,
    receipt: DocumentBody = Body(...),
    db: Session = Depends(GET_DB_TRANSACTION, scope = 'function'),
    owner: str = Depends(get_current_owner),
    current_user: str = Depends(get_current_user)
) -> InboundAccepted:
    ''' Endpoint to register a receipt in the warehouse when VENDER cannot be reached. '''
    message = (f'{current_user} registers a direct receipt of {receipt.supplier} into '
               f'warehouse {receipt.warehouse_code} for {owner}.')
    logger.info(message)
    return await direct_receipt_controller(
        db = db, owner = owner, receipt = receipt, request = request, current_user = current_user
    )


@router.post('/outbound', response_model = OutboundAccepted,
             status_code = status.HTTP_201_CREATED)
async def direct_order_endpoint(
    request: Request,
    order: OutboundBody = Body(...),
    db: Session = Depends(GET_DB_TRANSACTION, scope = 'function'),
    owner: str = Depends(get_current_owner),
    current_user: str = Depends(get_current_user)
) -> OutboundAccepted:
    ''' Endpoint to register a dispatch order in the warehouse when VENDER cannot be reached. '''
    message = (f'{current_user} registers a direct order of {order.supplier} out of '
               f'warehouse {order.warehouse_code} for {owner}.')
    logger.info(message)
    return await direct_order_controller(
        db = db, owner = owner, order = order, request = request, current_user = current_user
    )


@router.get('/pending', response_model = PendingResponse)
async def list_pending_endpoint(
    request: Request,
    db: Session = Depends(GET_DB_TRANSACTION, scope = 'function'),
    owner: str = Depends(get_current_owner),
    current_user: str = Depends(get_current_user)
) -> PendingResponse:
    ''' Endpoint for VENDER to read the direct documents it has not confirmed. '''
    return await list_pending_controller(
        db = db, owner = owner, request = request, current_user = current_user
    )


@router.post('/confirm', response_model = ConfirmOut)
async def confirm_direct_endpoint(
    request: Request,
    confirmation: ConfirmIn = Body(...),
    db: Session = Depends(GET_DB_TRANSACTION, scope = 'function'),
    owner: str = Depends(get_current_owner),
    current_user: str = Depends(get_current_user)
) -> ConfirmOut:
    ''' Endpoint for VENDER to confirm a direct document with the id it recorded it with. '''
    message = (f'{current_user} confirms direct {confirmation.kind.value} '
               f'{confirmation.document_id} as {confirmation.vender_id} for {owner}.')
    logger.info(message)
    return await confirm_direct_controller(
        db = db, owner = owner, confirmation = confirmation, request = request,
        current_user = current_user
    )
