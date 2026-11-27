'''
    The inside of a warehouse: orchestration between the HTTP layer and the
    services.

    Every controller carries `@handle_service_errors`, and every one that
    changes something carries `@audit_event`.
'''
from sqlalchemy.orm import Session
from fastapi import Request

from core.utils import audit_event, handle_service_errors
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
from services import wms_coding, wms_labels, wms_layout, wms_layout_generator, wms_layout_history
from services import wms_layout_records

SERVICE = 'WMS'


@handle_service_errors(SERVICE)
async def list_element_types_controller(
    db: Session,
    owner: str,
    request: Request, # pylint: disable=unused-argument
    current_user: str # pylint: disable=unused-argument
) -> ElementTypesResponse:
    '''
        The client's kinds of element.
    '''
    return wms_layout_records.list_element_types(db, owner)


@handle_service_errors(SERVICE)
@audit_event(SERVICE, 'ElementType', 'CREATE', id_field = 'element_type_id')
async def create_element_type_controller(
    db: Session,
    owner: str,
    element_type: ElementTypeIn,
    request: Request, # pylint: disable=unused-argument
    current_user: str # pylint: disable=unused-argument
) -> ElementTypeOut:
    '''
        Adds a kind of element of the client's own.
    '''
    return wms_layout_records.create_element_type(db, owner, element_type)


@handle_service_errors(SERVICE)
@audit_event(SERVICE, 'ElementType', 'UPDATE', id_field = 'element_type_id')
async def change_element_type_controller(
    db: Session,
    owner: str,
    target: tuple[int, ElementTypeChangeIn],
    request: Request, # pylint: disable=unused-argument
    current_user: str # pylint: disable=unused-argument
) -> ElementTypeOut:
    '''
        Renames a kind of element or changes its letter or colour.
    '''
    element_type_id, change = target
    return wms_layout_records.change_element_type(db, owner, element_type_id, change)


@handle_service_errors(SERVICE)
async def get_coding_controller(
    db: Session,
    owner: str,
    request: Request, # pylint: disable=unused-argument
    current_user: str # pylint: disable=unused-argument
) -> CodingOut:
    '''
        How the client codes its locations.
    '''
    return wms_coding.get_coding(db, owner)


@handle_service_errors(SERVICE)
@audit_event(SERVICE, 'Coding', 'UPDATE')
async def set_coding_controller(
    db: Session,
    owner: str,
    coding: CodingIn,
    request: Request, # pylint: disable=unused-argument
    current_user: str
) -> CodingOut:
    '''
        Writes how the client codes its locations.
    '''
    return wms_coding.set_coding(db, owner, coding, current_user)


@handle_service_errors(SERVICE)
async def get_layout_controller(
    db: Session,
    owner: str,
    warehouse_id: int,
    request: Request, # pylint: disable=unused-argument
    current_user: str # pylint: disable=unused-argument
) -> LayoutOut:
    '''
        The inside of a warehouse.
    '''
    return wms_layout.get_layout(db, owner, warehouse_id)


@handle_service_errors(SERVICE)
@audit_event(SERVICE, 'WarehouseLayout', 'UPDATE', id_field = 'warehouse_id')
async def save_layout_controller(
    db: Session,
    owner: str,
    target: tuple[int, LayoutIn],
    request: Request, # pylint: disable=unused-argument
    current_user: str
) -> LayoutOut:
    '''
        Saves the whole inside of a warehouse.
    '''
    warehouse_id, layout = target
    return wms_layout.save_layout(db, owner, warehouse_id, layout, current_user)


@handle_service_errors(SERVICE)
async def list_warehouse_layout_versions_controller(
    db: Session,
    owner: str,
    warehouse_id: int,
    request: Request, # pylint: disable=unused-argument
    current_user: str # pylint: disable=unused-argument
) -> WarehouseLayoutVersionsResponse:
    '''
        The versions of a warehouse's layout.
    '''
    return wms_layout_history.list_layout_versions(db, owner, warehouse_id)


@handle_service_errors(SERVICE)
@audit_event(SERVICE, 'Labels', 'CREATE', id_field = 'file_key')
async def print_labels_controller(
    db: Session,
    owner: str,
    target: tuple[int, LabelsIn, str],
    request: Request, # pylint: disable=unused-argument
    current_user: str # pylint: disable=unused-argument
) -> LabelsOut:
    '''
        The labels of a warehouse's locations, as a PDF stored through FILES.
    '''
    warehouse_id, labels, auth_token = target
    return wms_labels.print_labels(db, owner, (warehouse_id, labels), auth_token)


@handle_service_errors(SERVICE)
async def preview_layout_controller(
    db: Session,
    owner: str,
    target: tuple[int, LayoutDraftIn],
    request: Request, # pylint: disable=unused-argument
    current_user: str # pylint: disable=unused-argument
) -> LayoutIn:
    '''
        A proposed layout for a warehouse being built, as if empty; nothing is saved.
    '''
    warehouse_id, draft = target
    return wms_layout_generator.propose_layout(db, owner, warehouse_id, draft)
