'''
    The catalogue's masters — supplier types, suppliers, categories and who
    offers each product: orchestration between the HTTP layer and the services.

    Same contract as `controllers/billing.py`: every controller carries
    `@handle_service_errors`, and every one that changes something carries
    `@audit_event`.
'''
from sqlalchemy.orm import Session
from fastapi import Request

from core.utils import audit_event, handle_service_errors
from schemas.billing_catalog import (
    CategoriesResponse,
    CategoryEdit,
    CategoryIn,
    CategoryOut,
    ProductSupplierNew,
    ProductSupplierOut,
    ProductSuppliersResponse,
    SupplierEdit,
    SupplierIn,
    SupplierOut,
    SupplierTypeEdit,
    SupplierTypeIn,
    SupplierTypeOut,
    SupplierTypesResponse,
    SuppliersResponse
)
from services import billing_catalog

SERVICE = 'BILLING'


@handle_service_errors(SERVICE)
async def list_supplier_types_controller(
    db: Session,
    owner: str,
    request: Request, # pylint: disable=unused-argument
    current_user: str # pylint: disable=unused-argument
) -> SupplierTypesResponse:
    '''
        The shop's supplier types.
    '''
    return billing_catalog.list_supplier_types(db, owner)


@handle_service_errors(SERVICE)
@audit_event(SERVICE, 'SupplierType', 'CREATE')
async def create_supplier_type_controller(
    db: Session,
    owner: str,
    data: SupplierTypeIn,
    request: Request, # pylint: disable=unused-argument
    current_user: str # pylint: disable=unused-argument
) -> SupplierTypeOut:
    '''
        Adds a supplier type.
    '''
    return billing_catalog.create_supplier_type(db, owner, data)


@handle_service_errors(SERVICE)
@audit_event(SERVICE, 'SupplierType', 'UPDATE')
async def update_supplier_type_controller(
    db: Session,
    owner: str,
    data: SupplierTypeEdit,
    request: Request, # pylint: disable=unused-argument
    current_user: str # pylint: disable=unused-argument
) -> SupplierTypeOut:
    '''
        Changes a supplier type.
    '''
    return billing_catalog.update_supplier_type(db, owner, data)


@handle_service_errors(SERVICE)
async def list_suppliers_controller(
    db: Session,
    owner: str,
    request: Request, # pylint: disable=unused-argument
    current_user: str # pylint: disable=unused-argument
) -> SuppliersResponse:
    '''
        The shop's suppliers.
    '''
    return billing_catalog.list_suppliers(db, owner)


@handle_service_errors(SERVICE)
@audit_event(SERVICE, 'Supplier', 'CREATE')
async def create_supplier_controller(
    db: Session,
    owner: str,
    data: SupplierIn,
    request: Request, # pylint: disable=unused-argument
    current_user: str # pylint: disable=unused-argument
) -> SupplierOut:
    '''
        Adds a supplier.
    '''
    return billing_catalog.create_supplier(db, owner, data)


@handle_service_errors(SERVICE)
@audit_event(SERVICE, 'Supplier', 'UPDATE')
async def update_supplier_controller(
    db: Session,
    owner: str,
    data: SupplierEdit,
    request: Request, # pylint: disable=unused-argument
    current_user: str # pylint: disable=unused-argument
) -> SupplierOut:
    '''
        Changes a supplier.
    '''
    return billing_catalog.update_supplier(db, owner, data)


@handle_service_errors(SERVICE)
async def list_categories_controller(
    db: Session,
    owner: str,
    request: Request, # pylint: disable=unused-argument
    current_user: str # pylint: disable=unused-argument
) -> CategoriesResponse:
    '''
        The shop's categories.
    '''
    return billing_catalog.list_categories(db, owner)


@handle_service_errors(SERVICE)
@audit_event(SERVICE, 'Category', 'CREATE')
async def create_category_controller(
    db: Session,
    owner: str,
    data: CategoryIn,
    request: Request, # pylint: disable=unused-argument
    current_user: str # pylint: disable=unused-argument
) -> CategoryOut:
    '''
        Adds a category.
    '''
    return billing_catalog.create_category(db, owner, data)


@handle_service_errors(SERVICE)
@audit_event(SERVICE, 'Category', 'UPDATE')
async def rename_category_controller(
    db: Session,
    owner: str,
    data: CategoryEdit,
    request: Request, # pylint: disable=unused-argument
    current_user: str # pylint: disable=unused-argument
) -> CategoryOut:
    '''
        Renames a category.
    '''
    return billing_catalog.rename_category(db, owner, data)


@handle_service_errors(SERVICE)
async def list_product_suppliers_controller(
    db: Session,
    owner: str,
    sku: str,
    request: Request, # pylint: disable=unused-argument
    current_user: str # pylint: disable=unused-argument
) -> ProductSuppliersResponse:
    '''
        Who offers one product.
    '''
    return billing_catalog.list_product_suppliers(db, owner, sku)


@handle_service_errors(SERVICE)
@audit_event(SERVICE, 'ProductSupplier', 'CREATE')
async def add_product_supplier_controller(
    db: Session,
    owner: str,
    data: ProductSupplierNew,
    request: Request, # pylint: disable=unused-argument
    current_user: str # pylint: disable=unused-argument
) -> ProductSupplierOut:
    '''
        Records that a supplier offers a product.
    '''
    return billing_catalog.add_product_supplier(db, owner, data)
