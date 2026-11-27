'''
    The inside of a warehouse: HTTP layer.

    Anybody of the client reads it; whoever runs the layout (ADMIN, MANAGER)
    draws it and adds kinds of element. The client is the company the token
    names, never a parameter.
'''
from sqlalchemy.orm import Session
from fastapi import APIRouter, Body, Depends, Header, Path, Request, status

from core.db_connection import GET_DB_TRANSACTION
from core.logger_config import custom_logger as logger
from core.security import get_current_owner, get_current_user, require_roles
from controllers.wms_layout import (
    change_element_type_controller,
    create_element_type_controller,
    get_coding_controller,
    get_layout_controller,
    list_element_types_controller,
    list_warehouse_layout_versions_controller,
    print_labels_controller,
    preview_layout_controller,
    save_layout_controller,
    set_coding_controller
)
from routes.wms import MANAGERS, WAREHOUSE_ID
from routes.wms_members import load_caller
from schemas.wms_layout import (
    CodingIn,
    CodingOut,
    ElementTypeChangeIn,
    ElementTypeIn,
    ElementTypeOut,
    ElementTypesResponse,
    LabelsIn,
    LabelsOut,
    LayoutDraftIn,
    LayoutIn,
    LayoutOut,
    WarehouseLayoutVersionsResponse
)

router = APIRouter(prefix = '/v1/wms', tags = ['WMS — Warehouse inside'],
                   dependencies = [Depends(load_caller)])


def layout_target(
    warehouse_id: int = WAREHOUSE_ID,
    layout: LayoutIn = Body(...)
) -> tuple[int, LayoutIn]:
    '''
        Which warehouse's inside is saved, and the layout.

        Returns:
            tuple[int, LayoutIn]: What the controller receives.
    '''
    return warehouse_id, layout


@router.get('/element-types', response_model = ElementTypesResponse)
async def list_element_types_endpoint(
    request: Request,
    db: Session = Depends(GET_DB_TRANSACTION, scope = 'function'),
    owner: str = Depends(get_current_owner),
    current_user: str = Depends(get_current_user)
) -> ElementTypesResponse:
    ''' Endpoint for the client's kinds of element. '''
    return await list_element_types_controller(
        db = db, owner = owner, request = request, current_user = current_user
    )


@router.post('/element-types', response_model = ElementTypeOut,
             status_code = status.HTTP_201_CREATED)
async def create_element_type_endpoint(
    request: Request,
    element_type: ElementTypeIn,
    db: Session = Depends(GET_DB_TRANSACTION, scope = 'function'),
    owner: str = Depends(require_roles(*MANAGERS)),
    current_user: str = Depends(get_current_user)
) -> ElementTypeOut:
    ''' Endpoint to add a kind of element. '''
    message = f'{current_user} adds element type {element_type.code} for {owner}.'
    logger.info(message)
    return await create_element_type_controller(
        db = db, owner = owner, element_type = element_type,
        request = request, current_user = current_user
    )


def element_type_target(
    element_type_id: int = Path(..., ge = 1, description = 'The kind of element.'),
    element_type: ElementTypeChangeIn = Body(...)
) -> tuple[int, ElementTypeChangeIn]:
    '''
        Which kind of element changes and how.

        Returns:
            tuple[int, ElementTypeChangeIn]: What the controller receives.
    '''
    return element_type_id, element_type


@router.put('/element-types/{element_type_id}', response_model = ElementTypeOut)
async def change_element_type_endpoint(
    request: Request,
    target: tuple[int, ElementTypeChangeIn] = Depends(element_type_target),
    db: Session = Depends(GET_DB_TRANSACTION, scope = 'function'),
    owner: str = Depends(require_roles(*MANAGERS)),
    current_user: str = Depends(get_current_user)
) -> ElementTypeOut:
    ''' Endpoint to rename a kind of element or change its letter or colour. '''
    message = f'{current_user} changes element type {target[0]} of {owner}.'
    logger.info(message)
    return await change_element_type_controller(
        db = db, owner = owner, target = target, request = request, current_user = current_user
    )


@router.get('/coding', response_model = CodingOut)
async def get_coding_endpoint(
    request: Request,
    db: Session = Depends(GET_DB_TRANSACTION, scope = 'function'),
    owner: str = Depends(get_current_owner),
    current_user: str = Depends(get_current_user)
) -> CodingOut:
    ''' Endpoint for how the client codes its locations. '''
    return await get_coding_controller(
        db = db, owner = owner, request = request, current_user = current_user
    )


@router.put('/coding', response_model = CodingOut)
async def set_coding_endpoint(
    request: Request,
    coding: CodingIn,
    db: Session = Depends(GET_DB_TRANSACTION, scope = 'function'),
    owner: str = Depends(require_roles(*MANAGERS)),
    current_user: str = Depends(get_current_user)
) -> CodingOut:
    ''' Endpoint to write how the client codes its locations. '''
    message = f'{current_user} writes the coding of {owner}.'
    logger.info(message)
    return await set_coding_controller(
        db = db, owner = owner, coding = coding, request = request, current_user = current_user
    )


@router.get('/warehouses/{warehouse_id}/layout', response_model = LayoutOut)
async def get_layout_endpoint(
    request: Request,
    warehouse_id: int = WAREHOUSE_ID,
    db: Session = Depends(GET_DB_TRANSACTION, scope = 'function'),
    owner: str = Depends(get_current_owner),
    current_user: str = Depends(get_current_user)
) -> LayoutOut:
    ''' Endpoint for the inside of a warehouse. '''
    return await get_layout_controller(
        db = db, owner = owner, warehouse_id = warehouse_id,
        request = request, current_user = current_user
    )


@router.put('/warehouses/{warehouse_id}/layout', response_model = LayoutOut)
async def save_layout_endpoint(
    request: Request,
    target: tuple[int, LayoutIn] = Depends(layout_target),
    db: Session = Depends(GET_DB_TRANSACTION, scope = 'function'),
    owner: str = Depends(get_current_owner),
    current_user: str = Depends(get_current_user)
) -> LayoutOut:
    ''' Endpoint to save the whole inside of a warehouse. '''
    message = f'{current_user} saves the layout of warehouse {target[0]} of {owner}.'
    logger.info(message)
    return await save_layout_controller(
        db = db, owner = owner, target = target, request = request, current_user = current_user
    )


def draft_target(
    warehouse_id: int = WAREHOUSE_ID,
    draft: LayoutDraftIn = Body(...)
) -> tuple[int, LayoutDraftIn]:
    '''
        Which warehouse gets a proposed layout, and what it is built from.

        Returns:
            tuple[int, LayoutDraftIn]: What the controller receives.
    '''
    return warehouse_id, draft


@router.post('/warehouses/{warehouse_id}/layout/proposal', response_model = LayoutIn)
async def propose_layout_endpoint(
    request: Request,
    target: tuple[int, LayoutDraftIn] = Depends(draft_target),
    db: Session = Depends(GET_DB_TRANSACTION, scope = 'function'),
    owner: str = Depends(get_current_owner),
    current_user: str = Depends(get_current_user)
) -> LayoutIn:
    ''' Endpoint for a proposed layout of an empty warehouse being built; nothing is saved. '''
    message = f'{current_user} asks for a layout proposal for warehouse {target[0]} of {owner}.'
    logger.info(message)
    return await preview_layout_controller(
        db = db, owner = owner, target = target, request = request, current_user = current_user
    )


@router.get('/warehouses/{warehouse_id}/layout-versions',
            response_model = WarehouseLayoutVersionsResponse)
async def list_warehouse_layout_versions_endpoint(
    request: Request,
    warehouse_id: int = WAREHOUSE_ID,
    db: Session = Depends(GET_DB_TRANSACTION, scope = 'function'),
    owner: str = Depends(get_current_owner),
    current_user: str = Depends(get_current_user)
) -> WarehouseLayoutVersionsResponse:
    ''' Endpoint for the saved versions of a warehouse's layout. '''
    return await list_warehouse_layout_versions_controller(
        db = db, owner = owner, warehouse_id = warehouse_id,
        request = request, current_user = current_user
    )


def labels_target(
    warehouse_id: int = WAREHOUSE_ID,
    labels: LabelsIn = Body(...),
    authorization: str = Header(...)
) -> tuple[int, LabelsIn, str]:
    '''
        Which warehouse, which of its locations, and the caller's token,
        which FILES needs to store the PDF.

        Returns:
            tuple[int, LabelsIn, str]: What the controller receives.
    '''
    return warehouse_id, labels, authorization


@router.post('/warehouses/{warehouse_id}/labels', response_model = LabelsOut)
async def print_labels_endpoint(
    request: Request,
    target: tuple[int, LabelsIn, str] = Depends(labels_target),
    db: Session = Depends(GET_DB_TRANSACTION, scope = 'function'),
    owner: str = Depends(get_current_owner),
    current_user: str = Depends(get_current_user)
) -> LabelsOut:
    ''' Endpoint for the labels of a warehouse's locations, as a PDF to download. '''
    message = f'{current_user} prints {target[1].label_format.value} labels of {target[0]}.'
    logger.info(message)
    return await print_labels_controller(db = db, owner = owner, target = target,
                                         request = request, current_user = current_user)
