'''
    The shop's accounts payable: orchestration between the HTTP layer and the
    services.

    Same contract as `controllers/billing.py`: every controller carries
    `@handle_service_errors`, and paying an instalment carries `@audit_event`.
'''
from sqlalchemy.orm import Session
from fastapi import Request

from core.utils import audit_event, handle_service_errors
from schemas.billing_cash import AccountStatus
from schemas.billing_payables import PayableOut, PayablePaymentIn, PayablesResponse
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
@audit_event(SERVICE, 'Payable', 'PAY', id_field = 'payable_id')
async def pay_installment_controller(
    db: Session,
    owner: str,
    target: tuple[str, PayablePaymentIn],
    request: Request, # pylint: disable=unused-argument
    current_user: str
) -> PayableOut:
    '''
        Pays an instalment of an account payable with an expense.
    '''
    payable_id, payment = target
    return billing_payables.pay_installment(db, owner, payable_id, payment, current_user)
