'''
    The shop's accounts receivable: orchestration between the HTTP layer and
    the services.

    Same contract as `controllers/billing.py`: every controller carries
    `@handle_service_errors`, and the ones that collect or cancel a
    collection carry `@audit_event`.
'''
from sqlalchemy.orm import Session
from fastapi import Request

from core.utils import audit_event, handle_service_errors
from schemas.billing_cash import AccountStatus
from schemas.billing_receivables import CollectionIn, ReceivableOut, ReceivablesResponse
from services import billing_receivables
from services.billing_bridge_collections import share_collections

SERVICE = 'BILLING'


@handle_service_errors(SERVICE)
async def list_receivables_controller(
    db: Session,
    owner: str,
    filters: tuple[str | None, AccountStatus | None],
    request: Request, # pylint: disable=unused-argument
    current_user: str # pylint: disable=unused-argument
) -> ReceivablesResponse:
    '''
        The shop's accounts receivable; one customer's, their statement.
    '''
    document, status = filters
    return billing_receivables.list_receivables(db, owner, document, status)


@handle_service_errors(SERVICE)
async def get_receivable_controller(
    db: Session,
    owner: str,
    receivable_id: str,
    request: Request, # pylint: disable=unused-argument
    current_user: str # pylint: disable=unused-argument
) -> ReceivableOut:
    '''
        One account receivable.
    '''
    return billing_receivables.get_receivable(db, owner, receivable_id)


@handle_service_errors(SERVICE)
@audit_event(SERVICE, 'Receivable', 'COLLECT', id_field = 'receivable_id')
async def collect_controller(
    db: Session,
    owner: str,
    target: tuple[str, CollectionIn],
    request: Request,
    current_user: str
) -> ReceivableOut:
    '''
        Collects an instalment at the collector's till, and hands the
        shop's payments to SmartDecisions when the shop wants it.
    '''
    receivable_id, collection = target
    receivable = billing_receivables.collect(db, owner, receivable_id, collection, current_user)
    share_collections(db, owner, request)
    return receivable


@handle_service_errors(SERVICE)
@audit_event(SERVICE, 'Receivable', 'CANCEL_COLLECTION', id_field = 'receivable_id')
async def cancel_collection_controller(
    db: Session,
    owner: str,
    collection_id: str,
    request: Request,
    current_user: str
) -> ReceivableOut:
    '''
        Cancels a collection of the user's open till, and hands the shop's
        payments to SmartDecisions when the shop wants it.
    '''
    receivable = billing_receivables.cancel_collection(db, owner, collection_id, current_user)
    share_collections(db, owner, request)
    return receivable
