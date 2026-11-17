'''
    Receipts from VENDER and the client's products: orchestration between the
    HTTP layer and the services.
'''
from sqlalchemy.orm import Session
from fastapi import Request

from core.utils import audit_event, handle_service_errors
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
from services import wms_catalog, wms_inbound, wms_inbound_records

SERVICE = 'WMS'


@handle_service_errors(SERVICE)
@audit_event(SERVICE, 'InboundRequest', 'CREATE', id_field = 'request_id')
async def receive_inbound_controller(
    db: Session,
    owner: str,
    target: tuple[InboundIn, str | None],
    request: Request, # pylint: disable=unused-argument
    current_user: str
) -> InboundAccepted:
    '''
        Accepts a receipt from VENDER.
    '''
    inbound, idempotency_key = target
    return wms_inbound.receive_inbound(db, owner, inbound, idempotency_key, current_user)


@handle_service_errors(SERVICE)
async def inbound_status_controller(
    db: Session,
    owner: str,
    request_id: int,
    request: Request, # pylint: disable=unused-argument
    current_user: str # pylint: disable=unused-argument
) -> InboundStatusOut:
    '''
        Where a receipt stands.
    '''
    return wms_inbound.inbound_status(db, owner, request_id)


@handle_service_errors(SERVICE)
async def list_inbound_controller(
    db: Session,
    owner: str,
    city: str | None,
    request: Request, # pylint: disable=unused-argument
    current_user: str # pylint: disable=unused-argument
) -> InboundListResponse:
    '''
        The receipts to place, of a city.
    '''
    return wms_inbound_records.list_inbound(db, owner, city)


@handle_service_errors(SERVICE)
@audit_event(SERVICE, 'Catalog', 'UPDATE')
async def receive_catalog_controller(
    db: Session,
    owner: str,
    catalog: CatalogIn,
    request: Request, # pylint: disable=unused-argument
    current_user: str
) -> CatalogAccepted:
    '''
        Takes the client's catalog, whole or its changes.
    '''
    return wms_catalog.receive_catalog(db, owner, catalog, current_user)


@handle_service_errors(SERVICE)
@audit_event(SERVICE, 'Catalog', 'UPDATE')
async def receive_catalog_file_controller(
    db: Session,
    owner: str,
    target: tuple[CatalogFileIn, str],
    request: Request, # pylint: disable=unused-argument
    current_user: str
) -> CatalogAccepted:
    '''
        Takes the catalog the client filled in the template.
    '''
    catalog_file, auth_token = target
    return wms_catalog.receive_catalog_file(db, owner, catalog_file, current_user, auth_token)


@handle_service_errors(SERVICE)
async def list_products_controller(
    db: Session,
    owner: str,
    request: Request, # pylint: disable=unused-argument
    current_user: str # pylint: disable=unused-argument
) -> ProductsResponse:
    '''
        The client's products.
    '''
    return wms_inbound.list_products(db, owner)
