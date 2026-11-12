'''
    The shop's purchase orders: orchestration between the HTTP layer and the
    services.

    Same contract as `controllers/billing.py`: every controller carries
    `@handle_service_errors`, and the ones that change an order carry
    `@audit_event`.
'''
from sqlalchemy.orm import Session
from fastapi import Request

from core.utils import audit_event, handle_service_errors
from schemas.billing_inventory import PurchaseOrderStatus
from schemas.billing_purchase_orders import (
    PurchaseOrderIn,
    PurchaseOrderOut,
    PurchaseOrdersResponse
)
from services import billing_purchase_orders

SERVICE = 'BILLING'


@handle_service_errors(SERVICE)
async def list_orders_controller(
    db: Session,
    owner: str,
    status: PurchaseOrderStatus | None,
    request: Request, # pylint: disable=unused-argument
    current_user: str # pylint: disable=unused-argument
) -> PurchaseOrdersResponse:
    '''
        The shop's purchase orders.
    '''
    return billing_purchase_orders.list_orders(db, owner, status)


@handle_service_errors(SERVICE)
async def get_order_controller(
    db: Session,
    owner: str,
    order_id: str,
    request: Request, # pylint: disable=unused-argument
    current_user: str # pylint: disable=unused-argument
) -> PurchaseOrderOut:
    '''
        One purchase order.
    '''
    return billing_purchase_orders.get_order(db, owner, order_id)


@handle_service_errors(SERVICE)
@audit_event(SERVICE, 'PurchaseOrder', 'CREATE', id_field = 'order_id')
async def create_order_controller(
    db: Session,
    owner: str,
    order: PurchaseOrderIn,
    request: Request, # pylint: disable=unused-argument
    current_user: str
) -> PurchaseOrderOut:
    '''
        A purchase order by hand.
    '''
    return billing_purchase_orders.create_order(db, owner, order, current_user)


@handle_service_errors(SERVICE)
@audit_event(SERVICE, 'PurchaseOrder', 'UPDATE', id_field = 'order_id')
async def update_order_controller(
    db: Session,
    owner: str,
    target: tuple[str, PurchaseOrderIn],
    request: Request, # pylint: disable=unused-argument
    current_user: str # pylint: disable=unused-argument
) -> PurchaseOrderOut:
    '''
        Adjusts a draft.
    '''
    order_id, order = target
    return billing_purchase_orders.update_order(db, owner, order_id, order)


@handle_service_errors(SERVICE)
@audit_event(SERVICE, 'PurchaseOrder', 'CONFIRM', id_field = 'order_id')
async def confirm_order_controller(
    db: Session,
    owner: str,
    order_id: str,
    request: Request, # pylint: disable=unused-argument
    current_user: str
) -> PurchaseOrderOut:
    '''
        Confirms a draft.
    '''
    return billing_purchase_orders.confirm_order(db, owner, order_id, current_user)


@handle_service_errors(SERVICE)
@audit_event(SERVICE, 'PurchaseOrder', 'CANCEL', id_field = 'order_id')
async def cancel_order_controller(
    db: Session,
    owner: str,
    order_id: str,
    request: Request, # pylint: disable=unused-argument
    current_user: str # pylint: disable=unused-argument
) -> PurchaseOrderOut:
    '''
        Cancels an order.
    '''
    return billing_purchase_orders.cancel_order(db, owner, order_id)
