'''
    Exchanges of a sale: orchestration between the HTTP layer and the
    services.

    Same contract as `controllers/billing.py`: every controller carries
    `@handle_service_errors`, and every one that changes something carries
    `@audit_event`.
'''
from sqlalchemy.orm import Session
from fastapi import Request

from core.utils import audit_event, handle_service_errors
from schemas.billing import SaleNoteOut
from schemas.billing_exchanges import SaleExchange
from services import billing_exchanges
from services.billing_bridge import share_cancellation, share_sale
from services.billing_invoice_submit import queue_invoice_submission
from services.billing_movements import share_movement

SERVICE = 'BILLING'


@handle_service_errors(SERVICE)
@audit_event(SERVICE, 'SaleNote', 'EXCHANGE')
async def exchange_sale_controller(
    db: Session,
    owner: str,
    exchange: SaleExchange,
    request: Request,
    current_user: str
) -> SaleNoteOut:
    '''
        Replaces a sale with what the buyer leaves with, and tells
        SmartDecisions and FINANCE of both sales when the shop wants it.
    '''
    sale = billing_exchanges.exchange_sale(db, owner, exchange, current_user)
    # For the same amount the sale is kept: nothing was cancelled or sold
    # again, only stock moved.
    if sale.sale_id != exchange.sale_id:
        queue_invoice_submission(db, owner, sale, request)
        share_cancellation(db, owner, exchange.sale_id, request)
        share_sale(db, owner, sale, request)
    share_movement(db, owner, sale.created_at, request)
    return sale
