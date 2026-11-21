'''
    Exchanges of a sale: HTTP layer.

    Only whoever runs the shop exchanges a sale, as only they cancel one
    (`routes/billing.py`): the invoice replaced is cancelled at the SIN in
    the shop's name. The owner is the shop the token names, never a
    parameter.
'''
from sqlalchemy.orm import Session
from fastapi import APIRouter, Body, Depends, Path, Request

from core.db_connection import GET_DB_TRANSACTION
from core.logger_config import custom_logger as logger
from core.security import get_current_user, require_roles
from controllers.billing_exchanges import exchange_sale_controller
from schemas.billing import SaleNoteOut
from schemas.billing_exchanges import SaleExchange, SaleExchangeIn

router = APIRouter(prefix = '/v1/billing/sales', tags = ['Billing — Exchanges'])

# Same pair that runs the shop in `routes/billing.py`.
MANAGERS = ('ADMIN', 'MANAGER')


def sale_exchange_request(
    body: SaleExchangeIn = Body(...),
    sale_id: str = Path(..., min_length = 1, max_length = 120)
) -> SaleExchange:
    '''
        The path and the body of an exchange, as one DTO.
    '''
    return SaleExchange(sale_id = sale_id, body = body)


@router.post('/{sale_id}/exchange', response_model = SaleNoteOut, status_code = 201)
async def exchange_sale_endpoint(
    request: Request,
    exchange: SaleExchange = Depends(sale_exchange_request),
    db: Session = Depends(GET_DB_TRANSACTION, scope = 'function'),
    owner: str = Depends(require_roles(*MANAGERS)),
    current_user: str = Depends(get_current_user)
) -> SaleNoteOut:
    ''' Endpoint to replace a sale with what the buyer leaves with. '''
    message = f'Shop {owner}: {current_user} exchanges sale {exchange.sale_id}.'
    logger.info(message)
    return await exchange_sale_controller(
        db = db, owner = owner, exchange = exchange,
        request = request, current_user = current_user
    )
