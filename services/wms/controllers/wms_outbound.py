'''
    Dispatch orders from VENDER and their guide: orchestration between the
    HTTP layer and the services.
'''
from sqlalchemy.orm import Session
from fastapi import Request

from core.utils import audit_event, handle_service_errors
from schemas.wms_outbound import (
    OutboundAccepted,
    OutboundIn,
    OutboundListResponse,
    OutboundStatusOut
)
from schemas.wms_integration import MessageFrom, MessageKind
from services import wms_integration, wms_outbound, wms_outbound_records

SERVICE = 'WMS'


@handle_service_errors(SERVICE)
@audit_event(SERVICE, 'OutboundOrder', 'CREATE', id_field = 'order_id')
async def receive_outbound_controller(
    db: Session,
    owner: str,
    target: tuple[OutboundIn, str | None],
    request: Request, # pylint: disable=unused-argument
    current_user: str
) -> OutboundAccepted:
    '''
        Accepts a dispatch order from VENDER and sets it aside.
    '''
    order, idempotency_key = target
    return wms_integration.take_message(
        db, MessageFrom(client = owner, user = current_user, kind = MessageKind.ORDER),
        lambda: wms_outbound.receive_outbound(db, owner, order, idempotency_key, current_user))


@handle_service_errors(SERVICE)
async def order_status_controller(
    db: Session,
    owner: str,
    order_id: int,
    request: Request, # pylint: disable=unused-argument
    current_user: str # pylint: disable=unused-argument
) -> OutboundStatusOut:
    '''
        Where an order stands.
    '''
    return wms_outbound.order_status(db, owner, order_id)


@handle_service_errors(SERVICE)
async def list_outbound_controller(
    db: Session,
    owner: str,
    warehouse_id: int | None,
    request: Request, # pylint: disable=unused-argument
    current_user: str # pylint: disable=unused-argument
) -> OutboundListResponse:
    '''
        The orders of a warehouse, with where each line is taken from.
    '''
    return wms_outbound_records.list_outbound(db, owner, warehouse_id)
