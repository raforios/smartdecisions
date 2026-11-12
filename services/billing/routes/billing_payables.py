'''
    The shop's accounts payable: HTTP layer.

    Whoever runs the shop reads what it owes its suppliers and pays it. The
    owner is the shop the token names, never a parameter.
'''
from sqlalchemy.orm import Session
from fastapi import APIRouter, Body, Depends, Path, Query, Request, status

from core.db_connection import GET_DB_TRANSACTION
from core.logger_config import custom_logger as logger
from core.security import get_current_user, require_roles
from controllers.billing_payables import (
    get_payable_controller,
    list_payables_controller,
    pay_installment_controller
)
from schemas.billing_cash import AccountStatus
from schemas.billing_payables import PayableOut, PayablePaymentIn, PayablesResponse

router = APIRouter(prefix = '/v1/billing/payables', tags = ['Billing — Payables'])

# Same pair that runs the shop in `routes/billing.py`.
MANAGERS = ('ADMIN', 'MANAGER')


def payable_filters(
    supplier_id: int | None = Query(None, ge = 1),
    account_status: AccountStatus | None = Query(None, alias = 'status')
) -> tuple[int | None, AccountStatus | None]:
    '''
        Which accounts are listed.

        Args:
            supplier_id (int | None): Only the accounts with this supplier.
            account_status (AccountStatus | None): Only the accounts in it.

        Returns:
            tuple[int | None, AccountStatus | None]: The filters.
    '''
    return supplier_id, account_status


def payment_target(
    payable_id: str = Path(..., min_length = 1, max_length = 20),
    payment: PayablePaymentIn = Body(...)
) -> tuple[str, PayablePaymentIn]:
    '''
        Which account is paid and how.

        Args:
            payable_id (str): The account.
            payment (PayablePaymentIn): The instalment, the amount and how.

        Returns:
            tuple[str, PayablePaymentIn]: What the controller receives.
    '''
    return payable_id, payment


@router.get('', response_model = PayablesResponse)
async def list_payables_endpoint(
    request: Request,
    filters: tuple[int | None, AccountStatus | None] = Depends(payable_filters),
    db: Session = Depends(GET_DB_TRANSACTION, scope = 'function'),
    owner: str = Depends(require_roles(*MANAGERS)),
    current_user: str = Depends(get_current_user)
) -> PayablesResponse:
    ''' Endpoint for the accounts payable; with a supplier, what is owed to it. '''
    return await list_payables_controller(
        db = db, owner = owner, filters = filters,
        request = request, current_user = current_user
    )


@router.get('/{payable_id}', response_model = PayableOut)
async def get_payable_endpoint(
    request: Request,
    payable_id: str = Path(..., min_length = 1, max_length = 20),
    db: Session = Depends(GET_DB_TRANSACTION, scope = 'function'),
    owner: str = Depends(require_roles(*MANAGERS)),
    current_user: str = Depends(get_current_user)
) -> PayableOut:
    ''' Endpoint for one account payable. '''
    return await get_payable_controller(
        db = db, owner = owner, payable_id = payable_id,
        request = request, current_user = current_user
    )


@router.post('/{payable_id}/payments', response_model = PayableOut,
             status_code = status.HTTP_201_CREATED)
async def pay_installment_endpoint(
    request: Request,
    target: tuple[str, PayablePaymentIn] = Depends(payment_target),
    db: Session = Depends(GET_DB_TRANSACTION, scope = 'function'),
    owner: str = Depends(require_roles(*MANAGERS)),
    current_user: str = Depends(get_current_user)
) -> PayableOut:
    ''' Endpoint to pay an instalment of an account payable. '''
    message = f'{current_user} pays {target[1].amount} of account {target[0]} for {owner}.'
    logger.info(message)
    return await pay_installment_controller(
        db = db, owner = owner, target = target,
        request = request, current_user = current_user
    )
