'''
    What VENDER describes (suppliers, warehouses, catalog) and the receipts
    it sends: HTTP layer.

    VENDER sends with its technical user; the client is the company its token
    names, never part of the message. Anybody of the client reads the
    receipts to place them.
'''
from datetime import date

from sqlalchemy.orm import Session
from fastapi import APIRouter, Body, Depends, Header, Path, Query, Request, status

from core.db_connection import GET_DB_TRANSACTION
from core.logger_config import custom_logger as logger
from core.security import get_current_owner, get_current_user
from controllers.wms_inbound import (
    add_code_controller,
    inbound_status_controller,
    list_codes_controller,
    list_inbound_controller,
    list_messages_controller,
    list_products_controller,
    list_wms_suppliers_controller,
    list_vender_warehouses_controller,
    read_code_controller,
    receive_catalog_controller,
    receive_catalog_file_controller,
    receive_inbound_controller,
    receive_suppliers_controller,
    receive_vender_warehouses_controller,
    remove_code_controller
)
from routes.wms_members import load_caller
from schemas.wms_codes import CodeIn, CodesResponse, ReadCode, ReadOut
from schemas.wms_integration import MessagesResponse
from schemas.wms_inbound import (
    CatalogAccepted,
    CatalogFileIn,
    CatalogIn,
    InboundAccepted,
    InboundIn,
    InboundListResponse,
    InboundStatusOut,
    MastersAccepted,
    ProductsResponse,
    SuppliersIn,
    SuppliersResponse,
    VenderWarehousesIn,
    VenderWarehousesResponse
)

router = APIRouter(prefix = '/v1/wms', tags = ['WMS — VENDER'],
                   dependencies = [Depends(load_caller)])


@router.post('/inbound', response_model = InboundAccepted, status_code = status.HTTP_202_ACCEPTED)
async def receive_inbound_endpoint(
    request: Request,
    inbound: InboundIn = Body(...),
    db: Session = Depends(GET_DB_TRANSACTION, scope = 'function'),
    owner: str = Depends(get_current_owner),
    current_user: str = Depends(get_current_user)
) -> InboundAccepted:
    ''' Endpoint for VENDER to send a receipt: goods of a supplier into a warehouse. '''
    message = (f'{current_user} sends a receipt of {inbound.supplier} into warehouse '
               f'{inbound.warehouse_code} for {owner}.')
    logger.info(message)
    return await receive_inbound_controller(
        db = db, owner = owner, inbound = inbound, request = request, current_user = current_user
    )


@router.get('/inbound', response_model = InboundListResponse)
async def list_inbound_endpoint(
    request: Request,
    warehouse_id: int | None = Query(None, ge = 1),
    db: Session = Depends(GET_DB_TRANSACTION, scope = 'function'),
    owner: str = Depends(get_current_owner),
    current_user: str = Depends(get_current_user)
) -> InboundListResponse:
    ''' Endpoint for the receipts to place, of a warehouse. '''
    return await list_inbound_controller(
        db = db, owner = owner, warehouse_id = warehouse_id, request = request,
        current_user = current_user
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
    ''' Endpoint for VENDER to send the catalog of products, always whole. '''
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
    ''' Endpoint for the client's products, with their supplier and measures. '''
    return await list_products_controller(
        db = db, owner = owner, request = request, current_user = current_user
    )


PRODUCT_ID = Path(..., ge = 1, description = 'The product.')
CODE_ID = Path(..., ge = 1, description = 'The product\'s code.')


def code_target(
    product_id: int = PRODUCT_ID,
    code: CodeIn = Body(...)
) -> tuple[int, CodeIn]:
    '''
        Which product gets the code.

        Returns:
            tuple[int, CodeIn]: What the controller receives.
    '''
    return product_id, code


@router.get('/codes', response_model = ReadOut)
async def read_code_endpoint(
    request: Request,
    value: ReadCode = Query(..., description = 'The code read: a label, a location or a product.'),
    db: Session = Depends(GET_DB_TRANSACTION, scope = 'function'),
    owner: str = Depends(get_current_owner),
    current_user: str = Depends(get_current_user)
) -> ReadOut:
    ''' Endpoint to tell what a code read is: a location, a product, or nothing known. '''
    return await read_code_controller(
        db = db, owner = owner, value = value, request = request, current_user = current_user
    )


@router.get('/products/{product_id}/codes', response_model = CodesResponse)
async def list_codes_endpoint(
    request: Request,
    product_id: int = PRODUCT_ID,
    db: Session = Depends(GET_DB_TRANSACTION, scope = 'function'),
    owner: str = Depends(get_current_owner),
    current_user: str = Depends(get_current_user)
) -> CodesResponse:
    ''' Endpoint for a product's codes: VENDER's barcode and the client's. '''
    return await list_codes_controller(
        db = db, owner = owner, product_id = product_id, request = request,
        current_user = current_user
    )


@router.post('/products/{product_id}/codes', response_model = CodesResponse)
async def add_code_endpoint(
    request: Request,
    target: tuple[int, CodeIn] = Depends(code_target),
    db: Session = Depends(GET_DB_TRANSACTION, scope = 'function'),
    owner: str = Depends(get_current_owner),
    current_user: str = Depends(get_current_user)
) -> CodesResponse:
    ''' Endpoint to give a product a code: from the catalog, or a code the walk did not know. '''
    message = f'{current_user} gives product {target[0]} the code {target[1].code} for {owner}.'
    logger.info(message)
    return await add_code_controller(
        db = db, owner = owner, target = target, request = request, current_user = current_user
    )


@router.delete('/product-codes/{code_id}', response_model = CodesResponse)
async def remove_code_endpoint(
    request: Request,
    code_id: int = CODE_ID,
    db: Session = Depends(GET_DB_TRANSACTION, scope = 'function'),
    owner: str = Depends(get_current_owner),
    current_user: str = Depends(get_current_user)
) -> CodesResponse:
    ''' Endpoint to take a code off its product. '''
    message = f'{current_user} takes code {code_id} off its product for {owner}.'
    logger.info(message)
    return await remove_code_controller(
        db = db, owner = owner, code_id = code_id, request = request, current_user = current_user
    )


@router.post('/suppliers', response_model = MastersAccepted)
async def receive_suppliers_endpoint(
    request: Request,
    suppliers: SuppliersIn = Body(...),
    db: Session = Depends(GET_DB_TRANSACTION, scope = 'function'),
    owner: str = Depends(get_current_owner),
    current_user: str = Depends(get_current_user)
) -> MastersAccepted:
    ''' Endpoint for VENDER to send its suppliers. '''
    message = f'{current_user} sends {len(suppliers.items)} supplier(s) for {owner}.'
    logger.info(message)
    return await receive_suppliers_controller(
        db = db, owner = owner, suppliers = suppliers, request = request,
        current_user = current_user
    )


@router.get('/suppliers', response_model = SuppliersResponse)
async def list_suppliers_endpoint(
    request: Request,
    db: Session = Depends(GET_DB_TRANSACTION, scope = 'function'),
    owner: str = Depends(get_current_owner),
    current_user: str = Depends(get_current_user)
) -> SuppliersResponse:
    ''' Endpoint for the client's suppliers. '''
    return await list_wms_suppliers_controller(
        db = db, owner = owner, request = request, current_user = current_user
    )


@router.post('/vender-warehouses', response_model = MastersAccepted)
async def receive_vender_warehouses_endpoint(
    request: Request,
    warehouses: VenderWarehousesIn = Body(...),
    db: Session = Depends(GET_DB_TRANSACTION, scope = 'function'),
    owner: str = Depends(get_current_owner),
    current_user: str = Depends(get_current_user)
) -> MastersAccepted:
    ''' Endpoint for VENDER to send its warehouses, to match them to the layout's. '''
    message = f'{current_user} sends {len(warehouses.items)} VENDER warehouse(s) for {owner}.'
    logger.info(message)
    return await receive_vender_warehouses_controller(
        db = db, owner = owner, warehouses = warehouses, request = request,
        current_user = current_user
    )


@router.get('/vender-warehouses', response_model = VenderWarehousesResponse)
async def list_vender_warehouses_endpoint(
    request: Request,
    db: Session = Depends(GET_DB_TRANSACTION, scope = 'function'),
    owner: str = Depends(get_current_owner),
    current_user: str = Depends(get_current_user)
) -> VenderWarehousesResponse:
    ''' Endpoint for VENDER's warehouses, each with the layout's warehouse matched to it. '''
    return await list_vender_warehouses_controller(
        db = db, owner = owner, request = request, current_user = current_user
    )


@router.get('/integration-messages', response_model = MessagesResponse)
async def list_messages_endpoint(
    request: Request,
    day: date | None = Query(None, description = 'The day; today when not given.'),
    db: Session = Depends(GET_DB_TRANSACTION, scope = 'function'),
    owner: str = Depends(get_current_owner),
    current_user: str = Depends(get_current_user)
) -> MessagesResponse:
    ''' Endpoint for what VENDER sent on a day: what each message did. '''
    return await list_messages_controller(
        db = db, owner = owner, day = day, request = request, current_user = current_user
    )
