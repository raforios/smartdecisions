'''
    Receipts from VENDER and the client's products: HTTP layer.

    VENDER sends with its technical user; the client is the company its token
    names, never part of the message. Anybody of the client reads the
    receipts to place them.
'''
from sqlalchemy.orm import Session
from fastapi import APIRouter, Body, Depends, Header, Path, Query, Request, status

from core.db_connection import GET_DB_TRANSACTION
from core.logger_config import custom_logger as logger
from core.security import get_current_owner, get_current_user
from controllers.wms_inbound import (
    inbound_status_controller,
    list_inbound_controller,
    list_products_controller,
    receive_catalog_controller,
    receive_catalog_file_controller,
    receive_inbound_controller
)
from routes.wms_members import load_caller
from schemas.wms_inbound import (
    CatalogAccepted,
    CatalogFileIn,
    CatalogIn,
    InboundAccepted,
    InboundIn,
    InboundListResponse,
    InboundStatusOut,
    ProductsResponse
)

router = APIRouter(prefix = '/v1/wms', tags = ['WMS — VENDER'],
                   dependencies = [Depends(load_caller)])


def inbound_target(
    inbound: InboundIn = Body(...),
    idempotency_key: str | None = Header(None, alias = 'Idempotency-Key', max_length = 120)
) -> tuple[InboundIn, str | None]:
    '''
        The receipt and the key that makes a resend harmless.

        Returns:
            tuple[InboundIn, str | None]: What the controller receives.
    '''
    return inbound, idempotency_key


@router.post('/inbound', response_model = InboundAccepted, status_code = status.HTTP_202_ACCEPTED)
async def receive_inbound_endpoint(
    request: Request,
    target: tuple[InboundIn, str | None] = Depends(inbound_target),
    db: Session = Depends(GET_DB_TRANSACTION, scope = 'function'),
    owner: str = Depends(get_current_owner),
    current_user: str = Depends(get_current_user)
) -> InboundAccepted:
    ''' Endpoint for VENDER to send a receipt (initial load or goods that arrive). '''
    message = f'{current_user} sends receipt {target[0].reference} for {owner}.'
    logger.info(message)
    return await receive_inbound_controller(
        db = db, owner = owner, target = target, request = request, current_user = current_user
    )


@router.get('/inbound', response_model = InboundListResponse)
async def list_inbound_endpoint(
    request: Request,
    city: str | None = Query(None, max_length = 80),
    db: Session = Depends(GET_DB_TRANSACTION, scope = 'function'),
    owner: str = Depends(get_current_owner),
    current_user: str = Depends(get_current_user)
) -> InboundListResponse:
    ''' Endpoint for the receipts to place, of a city. '''
    return await list_inbound_controller(
        db = db, owner = owner, city = city, request = request, current_user = current_user
    )


@router.get('/inbound/{request_id}', response_model = InboundStatusOut)
async def inbound_status_endpoint(
    request: Request,
    request_id: int = Path(..., ge = 1),
    db: Session = Depends(GET_DB_TRANSACTION, scope = 'function'),
    owner: str = Depends(get_current_owner),
    current_user: str = Depends(get_current_user)
) -> InboundStatusOut:
    ''' Endpoint for where a receipt stands. '''
    return await inbound_status_controller(
        db = db, owner = owner, request_id = request_id, request = request,
        current_user = current_user
    )


@router.post('/catalog', response_model = CatalogAccepted)
async def receive_catalog_endpoint(
    request: Request,
    catalog: CatalogIn = Body(...),
    db: Session = Depends(GET_DB_TRANSACTION, scope = 'function'),
    owner: str = Depends(get_current_owner),
    current_user: str = Depends(get_current_user)
) -> CatalogAccepted:
    ''' Endpoint for VENDER to send the catalog of products, whole or its changes. '''
    message = f'{current_user} sends {len(catalog.items)} catalog item(s) for {owner}.'
    logger.info(message)
    return await receive_catalog_controller(
        db = db, owner = owner, catalog = catalog, request = request, current_user = current_user
    )


def catalog_file_target(
    catalog_file: CatalogFileIn = Body(...),
    authorization: str = Header(...)
) -> tuple[CatalogFileIn, str]:
    '''
        The uploaded file and the caller's token, which FILES needs to read it.

        Returns:
            tuple[CatalogFileIn, str]: What the controller receives.
    '''
    return catalog_file, authorization


@router.post('/catalog/file', response_model = CatalogAccepted)
async def receive_catalog_file_endpoint(
    request: Request,
    target: tuple[CatalogFileIn, str] = Depends(catalog_file_target),
    db: Session = Depends(GET_DB_TRANSACTION, scope = 'function'),
    owner: str = Depends(get_current_owner),
    current_user: str = Depends(get_current_user)
) -> CatalogAccepted:
    ''' Endpoint for the catalog filled in the template and uploaded through FILES. '''
    message = f'{current_user} loads the catalog file {target[0].file_key} for {owner}.'
    logger.info(message)
    return await receive_catalog_file_controller(
        db = db, owner = owner, target = target, request = request, current_user = current_user
    )


@router.get('/products', response_model = ProductsResponse)
async def list_products_endpoint(
    request: Request,
    db: Session = Depends(GET_DB_TRANSACTION, scope = 'function'),
    owner: str = Depends(get_current_owner),
    current_user: str = Depends(get_current_user)
) -> ProductsResponse:
    ''' Endpoint for the client's products and their presentations. '''
    return await list_products_controller(
        db = db, owner = owner, request = request, current_user = current_user
    )
