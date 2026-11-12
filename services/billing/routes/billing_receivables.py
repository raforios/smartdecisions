'''
    The shop's accounts receivable: HTTP layer.

    Anybody of the shop reads them and collects at their own till, as they
    sell at it. The owner is the shop the token names, never a parameter.
'''
from sqlalchemy.orm import Session
from fastapi import APIRouter, Body, Depends, Path, Query, Request

from core.db_connection import GET_DB_TRANSACTION
from core.logger_config import custom_logger as logger
from core.security import get_current_owner, get_current_user
from controllers.billing_receivables import (
    cancel_collection_controller,
    collect_controller,
    get_receivable_controller,
    list_receivables_controller
)
from schemas.billing_cash import AccountStatus
from schemas.billing_receivables import CollectionIn, ReceivableOut, ReceivablesResponse

router = APIRouter(prefix = '/v1/billing/receivables', tags = ['Billing — Receivables'])


def receivable_filters(
    document: str | None = Query(None, min_length = 1, max_length = 40),
    status: AccountStatus | None = Query(None)
) -> tuple[str | None, AccountStatus | None]:
    '''
        Which accounts are listed.

        Args:
            document (str | None): The customer's NIT or CI: their statement.
            status (AccountStatus | None): Only the accounts in it.

        Returns:
            tuple[str | None, AccountStatus | None]: The filters.
    '''
    return document, status


def collection_target(
    receivable_id: str = Path(..., min_length = 1, max_length = 20),
    collection: CollectionIn = Body(...)
) -> tuple[str, CollectionIn]:
    '''
        Which account is collected and how.

        Args:
            receivable_id (str): The account.
            collection (CollectionIn): The instalment, the amount and how.

        Returns:
            tuple[str, CollectionIn]: What the controller receives.
    '''
    return receivable_id, collection


@router.get('', response_model = ReceivablesResponse)
async def list_receivables_endpoint(
    request: Request,
    filters: tuple[str | None, AccountStatus | None] = Depends(receivable_filters),
    db: Session = Depends(GET_DB_TRANSACTION, scope = 'function'),
    owner: str = Depends(get_current_owner),
    current_user: str = Depends(get_current_user)
) -> ReceivablesResponse:
    ''' Endpoint for the accounts receivable; with a document, a statement. '''
    return await list_receivables_controller(
        db = db, owner = owner, filters = filters,
        request = request, current_user = current_user
    )


@router.get('/{receivable_id}', response_model = ReceivableOut)
async def get_receivable_endpoint(
    request: Request,
    receivable_id: str = Path(..., min_length = 1, max_length = 20),
    db: Session = Depends(GET_DB_TRANSACTION, scope = 'function'),
    owner: str = Depends(get_current_owner),
    current_user: str = Depends(get_current_user)
) -> ReceivableOut:
    ''' Endpoint for one account receivable. '''
    return await get_receivable_controller(
        db = db, owner = owner, receivable_id = receivable_id,
        request = request, current_user = current_user
    )


@router.post('/{receivable_id}/collections', response_model = ReceivableOut)
async def collect_endpoint(
    request: Request,
    target: tuple[str, CollectionIn] = Depends(collection_target),
    db: Session = Depends(GET_DB_TRANSACTION, scope = 'function'),
    owner: str = Depends(get_current_owner),
    current_user: str = Depends(get_current_user)
) -> ReceivableOut:
    ''' Endpoint to collect an instalment. '''
    message = f'Shop {owner}: {current_user} collects on account {target[0]}.'
    logger.info(message)
    return await collect_controller(
        db = db, owner = owner, target = target,
        request = request, current_user = current_user
    )


@router.delete('/collections/{collection_id}', response_model = ReceivableOut)
async def cancel_collection_endpoint(
    request: Request,
    collection_id: str = Path(..., min_length = 1, max_length = 20),
    db: Session = Depends(GET_DB_TRANSACTION, scope = 'function'),
    owner: str = Depends(get_current_owner),
    current_user: str = Depends(get_current_user)
) -> ReceivableOut:
    ''' Endpoint to cancel a collection. '''
    message = f'Shop {owner}: {current_user} cancels collection {collection_id}.'
    logger.info(message)
    return await cancel_collection_controller(
        db = db, owner = owner, collection_id = collection_id,
        request = request, current_user = current_user
    )
