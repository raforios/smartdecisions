'''
    Dispatch orders from VENDER and their picking: HTTP layer.

    VENDER sends with its technical user; the client is the company its token
    names, never part of the message. Anybody of the client picks an order.
'''
from sqlalchemy.orm import Session
from fastapi import APIRouter, Body, Depends, Header, Path, Query, Request, status

from core.db_connection import GET_DB_TRANSACTION
from core.logger_config import custom_logger as logger
from core.security import get_current_owner, get_current_user
from controllers.wms_outbound import (
    list_outbound_controller,
    order_status_controller,
    pick_controller,
    receive_outbound_controller
)
from routes.wms_members import load_caller
from schemas.wms_outbound import (
    OutboundAccepted,
    OutboundIn,
    OutboundListResponse,
    OutboundStatusOut,
    PickIn
)

router = APIRouter(prefix = '/v1/wms', tags = ['WMS — VENDER'],
                   dependencies = [Depends(load_caller)])

ORDER_ID = Path(..., ge = 1, description = 'The order.')


def outbound_target(
    order: OutboundIn = Body(...),
    idempotency_key: str | None = Header(None, alias = 'Idempotency-Key', max_length = 120)
) -> tuple[OutboundIn, str | None]:
    '''
        The order and the key, when VENDER sends one, that makes a resend
        harmless.

        Returns:
            tuple[OutboundIn, str | None]: What the controller receives.
    '''
    return order, idempotency_key


def pick_target(
    order_id: int = ORDER_ID,
    picked: PickIn = Body(...)
) -> tuple[int, PickIn]:
    '''
        The order and the product taken out.

        Returns:
            tuple[int, PickIn]: What the controller receives.
    '''
    return order_id, picked


@router.post('/outbound', response_model = OutboundAccepted, status_code = status.HTTP_202_ACCEPTED)
async def receive_outbound_endpoint(
    request: Request,
    target: tuple[OutboundIn, str | None] = Depends(outbound_target),
    db: Session = Depends(GET_DB_TRANSACTION, scope = 'function'),
    owner: str = Depends(get_current_owner),
    current_user: str = Depends(get_current_user)
) -> OutboundAccepted:
    ''' Endpoint for VENDER to send a dispatch order: goods of a supplier out of a warehouse. '''
    message = (f'{current_user} sends an order of {target[0].supplier} from warehouse '
               f'{target[0].warehouse_code} for {owner}.')
    logger.info(message)
    return await receive_outbound_controller(
        db = db, owner = owner, target = target, request = request, current_user = current_user
    )


@router.get('/outbound', response_model = OutboundListResponse)
async def list_outbound_endpoint(
    request: Request,
    warehouse_id: int | None = Query(None, ge = 1),
    db: Session = Depends(GET_DB_TRANSACTION, scope = 'function'),
    owner: str = Depends(get_current_owner),
    current_user: str = Depends(get_current_user)
) -> OutboundListResponse:
    ''' Endpoint for the orders to pick, of a warehouse, with where to pick each line. '''
    return await list_outbound_controller(
        db = db, owner = owner, warehouse_id = warehouse_id, request = request,
        current_user = current_user
    )


@router.get('/outbound/{order_id}', response_model = OutboundStatusOut)
async def order_status_endpoint(
    request: Request,
    order_id: int = ORDER_ID,
    db: Session = Depends(GET_DB_TRANSACTION, scope = 'function'),
    owner: str = Depends(get_current_owner),
    current_user: str = Depends(get_current_user)
) -> OutboundStatusOut:
    ''' Endpoint for where an order stands. '''
    return await order_status_controller(
        db = db, owner = owner, order_id = order_id, request = request, current_user = current_user
    )


@router.post('/outbound/{order_id}/picks', response_model = OutboundStatusOut)
async def pick_endpoint(
    request: Request,
    target: tuple[int, PickIn] = Depends(pick_target),
    db: Session = Depends(GET_DB_TRANSACTION, scope = 'function'),
    owner: str = Depends(get_current_owner),
    current_user: str = Depends(get_current_user)
) -> OutboundStatusOut:
    ''' Endpoint to record a product of the order as taken out. '''
    message = f'{current_user} picks line {target[1].line_number} of order {target[0]}.'
    logger.info(message)
    return await pick_controller(
        db = db, owner = owner, target = target, request = request, current_user = current_user
    )
