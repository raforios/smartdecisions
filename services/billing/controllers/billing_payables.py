'''
    The shop's accounts payable: orchestration between the HTTP layer and the
    services.

    Same contract as `controllers/billing.py`: every controller carries
    `@handle_service_errors`; taking a voucher out of DUE and paying it
    carry `@audit_event`.
'''
from sqlalchemy.orm import Session
from fastapi import Request

from core.utils import audit_event, handle_service_errors
from schemas.billing_cash import AccountStatus
from schemas.billing_payables import (
    DueVouchersResponse,
    PayableOut,
    PayablesResponse,
    VoucherPayment,
    VoucherRef
)
from services import billing_payables

SERVICE = 'BILLING'


@handle_service_errors(SERVICE)
async def list_payables_controller(
    db: Session,
    owner: str,
    filters: tuple[int | None, AccountStatus | None],
    request: Request, # pylint: disable=unused-argument
    current_user: str # pylint: disable=unused-argument
) -> PayablesResponse:
    '''
        The shop's accounts payable; one supplier's, what is owed to it.
    '''
    supplier_id, status = filters
    return billing_payables.list_payables(db, owner, supplier_id, status)


@handle_service_errors(SERVICE)
async def get_payable_controller(
    db: Session,
    owner: str,
    payable_id: str,
    request: Request, # pylint: disable=unused-argument
    current_user: str # pylint: disable=unused-argument
) -> PayableOut:
    '''
        One account payable.
    '''
    return billing_payables.get_payable(db, owner, payable_id)


@handle_service_errors(SERVICE)
async def list_due_controller(
    db: Session,
    owner: str,
    request: Request, # pylint: disable=unused-argument
    current_user: str # pylint: disable=unused-argument
) -> DueVouchersResponse:
    '''
        The vouchers due today or earlier and not paid.
    '''
    return billing_payables.list_due(db, owner)


@handle_service_errors(SERVICE)
@audit_event(SERVICE, 'Payable', 'TAKE_OUT', id_field = 'payable_id')
async def take_out_controller(
    db: Session,
    owner: str,
    voucher: VoucherRef,
    request: Request, # pylint: disable=unused-argument
    current_user: str
) -> PayableOut:
    '''
        Takes a DUE voucher out of DUE for the day.
    '''
    return billing_payables.take_out_for_day(db, owner, voucher, current_user)


@handle_service_errors(SERVICE)
@audit_event(SERVICE, 'Payable', 'PAY', id_field = 'payable_id')
async def pay_voucher_controller(
    db: Session,
    owner: str,
    paying: VoucherPayment,
    request: Request, # pylint: disable=unused-argument
    current_user: str
) -> PayableOut:
    '''
        Pays a voucher and closes it with the supplier's document.
    '''
    return billing_payables.pay_voucher(db, owner, paying, current_user)
