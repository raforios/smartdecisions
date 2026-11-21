'''
    The shop's accounts payable: HTTP layer.

    Whoever runs the shop reads what it owes its suppliers and takes a
    voucher due out of DUE for the day; anyone at the counter sees what is
    due today and pays a voucher from their till. The owner is the shop the
    token names, never a parameter.
'''
from sqlalchemy.orm import Session
from fastapi import APIRouter, Body, Depends, Path, Query, Request

from core.db_connection import GET_DB_TRANSACTION
from core.logger_config import custom_logger as logger
from core.security import get_current_owner, get_current_user, require_roles
from controllers.billing_payables import (
    get_payable_controller,
    list_due_controller,
    list_payables_controller,
    pay_voucher_controller,
    take_out_controller
)
from schemas.billing_cash import AccountStatus
from schemas.billing_payables import (
    DueVouchersResponse,
    PayableOut,
    PayablesResponse,
    VoucherPayment,
    VoucherPaymentIn,
    VoucherRef
)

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


def voucher_ref(
    payable_id: str = Path(..., min_length = 1, max_length = 20),
    number: int = Path(..., ge = 1)
) -> VoucherRef:
    '''
        Which voucher.

        Args:
            payable_id (str): The account.
            number (int): The voucher's number in it.

        Returns:
            VoucherRef: The voucher.
    '''
    return VoucherRef(payable_id = payable_id, number = number)


def voucher_payment(
    voucher: VoucherRef = Depends(voucher_ref),
    payment: VoucherPaymentIn = Body(...)
) -> VoucherPayment:
    '''
        Which voucher is paid, how and with which document.

        Args:
            voucher (VoucherRef): The voucher.
            payment (VoucherPaymentIn): How, and the supplier's document.

        Returns:
            VoucherPayment: What the controller receives.
    '''
    return VoucherPayment(voucher = voucher, payment = payment)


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


@router.get('/due', response_model = DueVouchersResponse)
async def list_due_endpoint(
    request: Request,
    db: Session = Depends(GET_DB_TRANSACTION, scope = 'function'),
    owner: str = Depends(get_current_owner),
    current_user: str = Depends(get_current_user)
) -> DueVouchersResponse:
    ''' Endpoint for the vouchers due today or earlier and not paid. '''
    return await list_due_controller(
        db = db, owner = owner, request = request, current_user = current_user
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


@router.post('/{payable_id}/vouchers/{number}/take-out', response_model = PayableOut)
async def take_out_endpoint(
    request: Request,
    voucher: VoucherRef = Depends(voucher_ref),
    db: Session = Depends(GET_DB_TRANSACTION, scope = 'function'),
    owner: str = Depends(require_roles(*MANAGERS)),
    current_user: str = Depends(get_current_user)
) -> PayableOut:
    ''' Endpoint to take a voucher due out of DUE for the day. '''
    message = f'{current_user} takes voucher {voucher.payable_id}-{voucher.number} out of DUE.'
    logger.info(message)
    return await take_out_controller(
        db = db, owner = owner, voucher = voucher,
        request = request, current_user = current_user
    )


@router.post('/{payable_id}/vouchers/{number}/pay', response_model = PayableOut)
async def pay_voucher_endpoint(
    request: Request,
    paying: VoucherPayment = Depends(voucher_payment),
    db: Session = Depends(GET_DB_TRANSACTION, scope = 'function'),
    owner: str = Depends(get_current_owner),
    current_user: str = Depends(get_current_user)
) -> PayableOut:
    ''' Endpoint to pay a voucher and close it with the supplier's document. '''
    message = (f'{current_user} pays voucher {paying.voucher.payable_id}-'
               f'{paying.voucher.number} for {owner}.')
    logger.info(message)
    return await pay_voucher_controller(
        db = db, owner = owner, paying = paying,
        request = request, current_user = current_user
    )
