'''
    What VENDER describes (suppliers, warehouses, catalog) and the receipts
    it sends: orchestration between the HTTP layer and the services.
'''
from datetime import date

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
    MastersAccepted,
    ProductsResponse,
    SuppliersIn,
    SuppliersResponse,
    VenderWarehousesIn,
    VenderWarehousesResponse
)
from schemas.wms_codes import CodeIn, CodesResponse, ReadOut
from schemas.wms_integration import MessageChannel, MessageFrom, MessageKind, MessagesResponse
from services import wms_catalog, wms_codes, wms_inbound, wms_inbound_records
from services import wms_integration
from services import wms_placement, wms_vender

SERVICE = 'WMS'


@handle_service_errors(SERVICE)
@audit_event(SERVICE, 'InboundRequest', 'CREATE', id_field = 'request_id')
async def receive_inbound_controller(
    db: Session,
    owner: str,
    inbound: InboundIn,
    request: Request, # pylint: disable=unused-argument
    current_user: str
) -> InboundAccepted:
    '''
        Accepts a receipt from VENDER.
    '''
    return wms_integration.take_message(
        db, MessageFrom(client = owner, user = current_user, kind = MessageKind.RECEIPT),
        lambda: wms_placement.receive_receipt(db, owner, inbound, current_user))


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
    warehouse_id: int | None,
    request: Request, # pylint: disable=unused-argument
    current_user: str # pylint: disable=unused-argument
) -> InboundListResponse:
    '''
        The receipts to place, of a warehouse.
    '''
    return wms_inbound_records.list_inbound(db, owner, warehouse_id)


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
        Takes the client's catalog, always whole.
    '''
    return wms_integration.take_message(
        db, MessageFrom(client = owner, user = current_user, kind = MessageKind.CATALOG),
        lambda: wms_catalog.receive_catalog(db, owner, catalog, current_user))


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
    sender = MessageFrom(client = owner, user = current_user, kind = MessageKind.CATALOG,
                         channel = MessageChannel.FILE)
    return wms_integration.take_message(db, sender, lambda: wms_catalog.receive_catalog_file(
        db, owner, catalog_file, current_user, auth_token))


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


@handle_service_errors(SERVICE)
@audit_event(SERVICE, 'Supplier', 'UPDATE')
async def receive_suppliers_controller(
    db: Session,
    owner: str,
    suppliers: SuppliersIn,
    request: Request, # pylint: disable=unused-argument
    current_user: str
) -> MastersAccepted:
    '''
        Takes VENDER's suppliers.
    '''
    return wms_integration.take_message(
        db, MessageFrom(client = owner, user = current_user, kind = MessageKind.SUPPLIER),
        lambda: wms_vender.receive_suppliers(db, owner, suppliers, current_user))


@handle_service_errors(SERVICE)
async def list_wms_suppliers_controller(
    db: Session,
    owner: str,
    request: Request, # pylint: disable=unused-argument
    current_user: str # pylint: disable=unused-argument
) -> SuppliersResponse:
    '''
        The client's suppliers.
    '''
    return wms_vender.list_suppliers(db, owner)


@handle_service_errors(SERVICE)
@audit_event(SERVICE, 'VenderWarehouse', 'UPDATE')
async def receive_vender_warehouses_controller(
    db: Session,
    owner: str,
    warehouses: VenderWarehousesIn,
    request: Request, # pylint: disable=unused-argument
    current_user: str
) -> MastersAccepted:
    '''
        Takes VENDER's warehouses.
    '''
    return wms_integration.take_message(
        db, MessageFrom(client = owner, user = current_user, kind = MessageKind.WAREHOUSE),
        lambda: wms_vender.receive_vender_warehouses(db, owner, warehouses, current_user))


@handle_service_errors(SERVICE)
async def list_vender_warehouses_controller(
    db: Session,
    owner: str,
    request: Request, # pylint: disable=unused-argument
    current_user: str # pylint: disable=unused-argument
) -> VenderWarehousesResponse:
    '''
        VENDER's warehouses of the client.
    '''
    return wms_vender.list_vender_warehouses(db, owner)


@handle_service_errors(SERVICE)
async def list_messages_controller(
    db: Session,
    owner: str,
    day: date | None,
    request: Request, # pylint: disable=unused-argument
    current_user: str # pylint: disable=unused-argument
) -> MessagesResponse:
    '''
        What VENDER sent on a day, and what each message did.
    '''
    return wms_integration.list_messages(db, owner, day)


@handle_service_errors(SERVICE)
async def read_code_controller(
    db: Session,
    owner: str,
    value: str,
    request: Request, # pylint: disable=unused-argument
    current_user: str # pylint: disable=unused-argument
) -> ReadOut:
    '''
        What a code read is: a location, a product, or nothing known.
    '''
    return wms_codes.read_code(db, owner, value.strip())


@handle_service_errors(SERVICE)
async def list_codes_controller(
    db: Session,
    owner: str,
    product_id: int,
    request: Request, # pylint: disable=unused-argument
    current_user: str # pylint: disable=unused-argument
) -> CodesResponse:
    '''
        A product's codes.
    '''
    return wms_codes.list_codes(db, owner, product_id)


@handle_service_errors(SERVICE)
@audit_event(SERVICE, 'ProductCode', 'CREATE', id_field = 'product_id')
async def add_code_controller(
    db: Session,
    owner: str,
    target: tuple[int, CodeIn],
    request: Request, # pylint: disable=unused-argument
    current_user: str
) -> CodesResponse:
    '''
        Gives a product a code.
    '''
    product_id, code = target
    return wms_codes.add_code(db, (owner, product_id), code, current_user)


@handle_service_errors(SERVICE)
@audit_event(SERVICE, 'ProductCode', 'DELETE', id_field = 'product_id')
async def remove_code_controller(
    db: Session,
    owner: str,
    code_id: int,
    request: Request, # pylint: disable=unused-argument
    current_user: str
) -> CodesResponse:
    '''
        Takes a code off its product.
    '''
    return wms_codes.remove_code(db, owner, code_id, current_user)
