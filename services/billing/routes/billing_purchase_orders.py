'''
    The shop's purchase orders: HTTP layer.

    Anybody of the shop reads them; whoever runs the shop creates, adjusts,
    confirms and cancels them. The owner is the shop the token names, never a
    parameter.
'''
from sqlalchemy.orm import Session
from fastapi import APIRouter, Body, Depends, Path, Query, Request

from core.db_connection import GET_DB_TRANSACTION
from core.logger_config import custom_logger as logger
from core.security import get_current_owner, get_current_user, require_roles
from controllers.billing_purchase_orders import (
    cancel_order_controller,
    confirm_order_controller,
    create_order_controller,
    get_order_controller,
    list_orders_controller,
    update_order_controller
)
from schemas.billing_inventory import PurchaseOrderStatus
from schemas.billing_purchase_orders import (
    PurchaseOrderIn,
    PurchaseOrderOut,
    PurchaseOrdersResponse
)

router = APIRouter(prefix = '/v1/billing/purchase-orders', tags = ['Billing — Purchase orders'])

# Same pair that runs the shop in `routes/billing.py`.
MANAGERS = ('ADMIN', 'MANAGER')


def order_target(
    order_id: str = Path(..., min_length = 1, max_length = 20),
    order: PurchaseOrderIn = Body(...)
) -> tuple[str, PurchaseOrderIn]:
    '''
        Which draft is adjusted and how.

        Args:
            order_id (str): The order.
            order (PurchaseOrderIn): What it asks for now.

        Returns:
            tuple[str, PurchaseOrderIn]: What the controller receives.
    '''
    return order_id, order


@router.get('', response_model = PurchaseOrdersResponse)
async def list_orders_endpoint(
    request: Request,
    status: PurchaseOrderStatus | None = Query(None),
    db: Session = Depends(GET_DB_TRANSACTION, scope = 'function'),
    owner: str = Depends(get_current_owner),
    current_user: str = Depends(get_current_user)
) -> PurchaseOrdersResponse:
    ''' Endpoint for the purchase orders of the shop. '''
    return await list_orders_controller(
        db = db, owner = owner, status = status,
        request = request, current_user = current_user
    )


@router.get('/{order_id}', response_model = PurchaseOrderOut)
async def get_order_endpoint(
    request: Request,
    order_id: str = Path(..., min_length = 1, max_length = 20),
    db: Session = Depends(GET_DB_TRANSACTION, scope = 'function'),
    owner: str = Depends(get_current_owner),
    current_user: str = Depends(get_current_user)
) -> PurchaseOrderOut:
    ''' Endpoint for one purchase order. '''
    return await get_order_controller(
        db = db, owner = owner, order_id = order_id,
        request = request, current_user = current_user
    )


@router.post('', response_model = PurchaseOrderOut, status_code = 201)
async def create_order_endpoint(
    request: Request,
    order: PurchaseOrderIn = Body(...),
    db: Session = Depends(GET_DB_TRANSACTION, scope = 'function'),
    owner: str = Depends(require_roles(*MANAGERS)),
    current_user: str = Depends(get_current_user)
) -> PurchaseOrderOut:
    ''' Endpoint to create a purchase order by hand. '''
    message = f'Shop {owner}: {current_user} creates a purchase order.'
    logger.info(message)
    return await create_order_controller(
        db = db, owner = owner, order = order,
        request = request, current_user = current_user
    )


@router.put('/{order_id}', response_model = PurchaseOrderOut)
async def update_order_endpoint(
    request: Request,
    target: tuple[str, PurchaseOrderIn] = Depends(order_target),
    db: Session = Depends(GET_DB_TRANSACTION, scope = 'function'),
    owner: str = Depends(require_roles(*MANAGERS)),
    current_user: str = Depends(get_current_user)
) -> PurchaseOrderOut:
    ''' Endpoint to adjust a draft. '''
    return await update_order_controller(
        db = db, owner = owner, target = target,
        request = request, current_user = current_user
    )


@router.post('/{order_id}/confirm', response_model = PurchaseOrderOut)
async def confirm_order_endpoint(
    request: Request,
    order_id: str = Path(..., min_length = 1, max_length = 20),
    db: Session = Depends(GET_DB_TRANSACTION, scope = 'function'),
    owner: str = Depends(require_roles(*MANAGERS)),
    current_user: str = Depends(get_current_user)
) -> PurchaseOrderOut:
    ''' Endpoint to confirm a draft. '''
    return await confirm_order_controller(
        db = db, owner = owner, order_id = order_id,
        request = request, current_user = current_user
    )


@router.post('/{order_id}/cancel', response_model = PurchaseOrderOut)
async def cancel_order_endpoint(
    request: Request,
    order_id: str = Path(..., min_length = 1, max_length = 20),
    db: Session = Depends(GET_DB_TRANSACTION, scope = 'function'),
    owner: str = Depends(require_roles(*MANAGERS)),
    current_user: str = Depends(get_current_user)
) -> PurchaseOrderOut:
    ''' Endpoint to cancel an order. '''
    return await cancel_order_controller(
        db = db, owner = owner, order_id = order_id,
        request = request, current_user = current_user
    )
