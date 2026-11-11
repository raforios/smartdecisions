'''
    The inventory by hand — adjustments, transfers and the stock card: HTTP
    layer.

    Anybody of the shop reads the stock card; only whoever runs the shop
    adjusts or transfers stock. The owner is the shop the token names, never
    a parameter.
'''
from datetime import date

from sqlalchemy.orm import Session
from fastapi import APIRouter, Depends, Query, Request

from core.db_connection import GET_DB_TRANSACTION
from core.logger_config import custom_logger as logger
from core.security import get_current_owner, get_current_user, require_roles
from controllers.billing_inventory import (
    adjust_inventory_controller,
    list_movements_controller,
    transfer_stock_controller
)
from schemas.billing_inventory import (
    AdjustmentIn,
    AdjustmentOut,
    MovementQuery,
    MovementsResponse,
    TransferIn,
    TransferOut
)

router = APIRouter(prefix = '/v1/billing/inventory', tags = ['Billing — Inventory'])

# Same pair that runs the shop in `routes/billing.py`.
MANAGERS = ('ADMIN', 'MANAGER')


def movement_query(
    sku: str | None = Query(None, max_length = 40),
    branch_id: int | None = Query(None, ge = 1),
    date_from: date | None = Query(None),
    date_to: date | None = Query(None)
) -> MovementQuery:
    '''
        Which entries of the stock card the request asks for.

        Args:
            sku (str | None): One product.
            branch_id (int | None): One branch.
            date_from (date | None): First day.
            date_to (date | None): Last day.

        Returns:
            MovementQuery: What the controller receives.
    '''
    return MovementQuery(sku = sku, branch_id = branch_id, date_from = date_from,
                         date_to = date_to)


@router.post('/adjustments', response_model = AdjustmentOut)
async def adjust_inventory_endpoint(
    request: Request,
    adjustment: AdjustmentIn,
    db: Session = Depends(GET_DB_TRANSACTION, scope = 'function'),
    owner: str = Depends(require_roles(*MANAGERS)),
    current_user: str = Depends(get_current_user)
) -> AdjustmentOut:
    ''' Endpoint to adjust stock: the initial inventory, a count, damage, expiry. '''
    message = f'Shop {owner}: {current_user} adjusts stock ({adjustment.reason.value}).'
    logger.info(message)
    return await adjust_inventory_controller(
        db = db, owner = owner, adjustment = adjustment,
        request = request, current_user = current_user
    )


@router.post('/transfers', response_model = TransferOut)
async def transfer_stock_endpoint(
    request: Request,
    transfer: TransferIn,
    db: Session = Depends(GET_DB_TRANSACTION, scope = 'function'),
    owner: str = Depends(require_roles(*MANAGERS)),
    current_user: str = Depends(get_current_user)
) -> TransferOut:
    ''' Endpoint to send stock from one branch to another. '''
    message = (f'Shop {owner}: {current_user} transfers stock from branch '
               f'{transfer.from_branch_id} to {transfer.to_branch_id}.')
    logger.info(message)
    return await transfer_stock_controller(
        db = db, owner = owner, transfer = transfer,
        request = request, current_user = current_user
    )


@router.get('/movements', response_model = MovementsResponse)
async def list_movements_endpoint(
    request: Request,
    query: MovementQuery = Depends(movement_query),
    db: Session = Depends(GET_DB_TRANSACTION, scope = 'function'),
    owner: str = Depends(get_current_owner),
    current_user: str = Depends(get_current_user)
) -> MovementsResponse:
    ''' Endpoint for the shop's stock card. '''
    return await list_movements_controller(
        db = db, owner = owner, query = query,
        request = request, current_user = current_user
    )
