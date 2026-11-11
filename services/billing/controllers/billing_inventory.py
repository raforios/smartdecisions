'''
    The inventory by hand — adjustments, transfers and the stock card:
    orchestration between the HTTP layer and the services.

    Same contract as `controllers/billing.py`: every controller carries
    `@handle_service_errors`, and every one that changes something carries
    `@audit_event`.
'''
from sqlalchemy.orm import Session
from fastapi import Request

from core.utils import audit_event, handle_service_errors
from schemas.billing_inventory import (
    AdjustmentIn,
    AdjustmentOut,
    MovementQuery,
    MovementsResponse,
    TransferIn,
    TransferOut
)
from services import billing_inventory

SERVICE = 'BILLING'


@handle_service_errors(SERVICE)
@audit_event(SERVICE, 'InventoryAdjustment', 'CREATE')
async def adjust_inventory_controller(
    db: Session,
    owner: str,
    adjustment: AdjustmentIn,
    request: Request, # pylint: disable=unused-argument
    current_user: str
) -> AdjustmentOut:
    '''
        Records an adjustment: the initial inventory, a count, damage, expiry.
    '''
    return billing_inventory.adjust_inventory(db, owner, adjustment, current_user)


@handle_service_errors(SERVICE)
@audit_event(SERVICE, 'Transfer', 'CREATE')
async def transfer_stock_controller(
    db: Session,
    owner: str,
    transfer: TransferIn,
    request: Request, # pylint: disable=unused-argument
    current_user: str
) -> TransferOut:
    '''
        Sends units from one branch to another.
    '''
    return billing_inventory.transfer_stock(db, owner, transfer, current_user)


@handle_service_errors(SERVICE)
async def list_movements_controller(
    db: Session,
    owner: str,
    query: MovementQuery,
    request: Request, # pylint: disable=unused-argument
    current_user: str # pylint: disable=unused-argument
) -> MovementsResponse:
    '''
        The shop's stock card.
    '''
    return billing_inventory.list_movements(db, owner, query)
