'''
    The catalogue's masters — supplier types, suppliers, categories and who
    offers each product: HTTP layer.

    Anybody of the shop reads them; only whoever runs the shop changes them.
    The owner is the shop the token names, never a parameter.
'''
from sqlalchemy.orm import Session
from fastapi import APIRouter, Body, Depends, Path, Request

from core.db_connection import GET_DB_TRANSACTION
from core.logger_config import custom_logger as logger
from core.security import get_current_owner, get_current_user, require_roles
from controllers.billing_catalog import (
    add_product_supplier_controller,
    create_category_controller,
    create_supplier_controller,
    create_supplier_type_controller,
    list_categories_controller,
    list_product_suppliers_controller,
    list_supplier_types_controller,
    list_suppliers_controller,
    rename_category_controller,
    update_supplier_controller,
    update_supplier_type_controller
)
from schemas.billing_catalog import (
    CategoriesResponse,
    CategoryEdit,
    CategoryIn,
    CategoryOut,
    ProductSupplierIn,
    ProductSupplierNew,
    ProductSupplierOut,
    ProductSuppliersResponse,
    SupplierEdit,
    SupplierIn,
    SupplierOut,
    SupplierPatch,
    SupplierTypeEdit,
    SupplierTypeIn,
    SupplierTypeOut,
    SupplierTypePatch,
    SupplierTypesResponse,
    SuppliersResponse
)

router = APIRouter(prefix = '/v1/billing', tags = ['Billing — Catalogue'])

# Same pair that runs the shop in `routes/billing.py`.
MANAGERS = ('ADMIN', 'MANAGER')


def supplier_type_edit(
    body: SupplierTypePatch = Body(...),
    supplier_type_id: int = Path(..., ge = 1)
) -> SupplierTypeEdit:
    '''
        The supplier type the request names, with what it sends.

        Args:
            body (SupplierTypePatch): What the request sends.
            supplier_type_id (int): The supplier type.

        Returns:
            SupplierTypeEdit: What the controller receives.
    '''
    return SupplierTypeEdit(supplier_type_id = supplier_type_id,
                            **body.model_dump(exclude_unset = True))


def supplier_edit(
    body: SupplierPatch = Body(...),
    supplier_id: int = Path(..., ge = 1)
) -> SupplierEdit:
    '''
        The supplier the request names, with what it sends.

        Args:
            body (SupplierPatch): What the request sends.
            supplier_id (int): The supplier.

        Returns:
            SupplierEdit: What the controller receives.
    '''
    return SupplierEdit(supplier_id = supplier_id, **body.model_dump(exclude_unset = True))


def category_edit(
    body: CategoryIn = Body(...),
    category_id: int = Path(..., ge = 1)
) -> CategoryEdit:
    '''
        The category the request names, with what it sends.

        Args:
            body (CategoryIn): What the request sends.
            category_id (int): The category.

        Returns:
            CategoryEdit: What the controller receives.
    '''
    return CategoryEdit(category_id = category_id, **body.model_dump(exclude_unset = True))


def new_product_supplier(
    body: ProductSupplierIn = Body(...),
    sku: str = Path(..., min_length = 1, max_length = 40)
) -> ProductSupplierNew:
    '''
        The product the request names, with what it sends.

        Args:
            body (ProductSupplierIn): What the request sends.
            sku (str): The product.

        Returns:
            ProductSupplierNew: What the controller receives.
    '''
    return ProductSupplierNew(sku = sku, **body.model_dump(exclude_unset = True))


@router.get('/supplier-types', response_model = SupplierTypesResponse)
async def list_supplier_types_endpoint(
    request: Request,
    db: Session = Depends(GET_DB_TRANSACTION, scope = 'function'),
    owner: str = Depends(get_current_owner),
    current_user: str = Depends(get_current_user)
) -> SupplierTypesResponse:
    ''' Endpoint: the shop's supplier types. '''
    return await list_supplier_types_controller(
        db = db, owner = owner,
        request = request, current_user = current_user
    )


@router.post('/supplier-types', response_model = SupplierTypeOut)
async def create_supplier_type_endpoint(
    request: Request,
    data: SupplierTypeIn,
    db: Session = Depends(GET_DB_TRANSACTION, scope = 'function'),
    owner: str = Depends(require_roles(*MANAGERS)),
    current_user: str = Depends(get_current_user)
) -> SupplierTypeOut:
    ''' Endpoint: adds a supplier type. '''
    message = f'Shop {owner}: {current_user} calls create_supplier_type.'
    logger.info(message)
    return await create_supplier_type_controller(
        db = db, owner = owner, data = data,
        request = request, current_user = current_user
    )


@router.patch('/supplier-types/{supplier_type_id}', response_model = SupplierTypeOut)
async def update_supplier_type_endpoint(
    request: Request,
    data: SupplierTypeEdit = Depends(supplier_type_edit),
    db: Session = Depends(GET_DB_TRANSACTION, scope = 'function'),
    owner: str = Depends(require_roles(*MANAGERS)),
    current_user: str = Depends(get_current_user)
) -> SupplierTypeOut:
    ''' Endpoint: changes a supplier type. '''
    message = f'Shop {owner}: {current_user} calls update_supplier_type.'
    logger.info(message)
    return await update_supplier_type_controller(
        db = db, owner = owner, data = data,
        request = request, current_user = current_user
    )


@router.get('/suppliers', response_model = SuppliersResponse)
async def list_suppliers_endpoint(
    request: Request,
    db: Session = Depends(GET_DB_TRANSACTION, scope = 'function'),
    owner: str = Depends(get_current_owner),
    current_user: str = Depends(get_current_user)
) -> SuppliersResponse:
    ''' Endpoint: the shop's suppliers. '''
    return await list_suppliers_controller(
        db = db, owner = owner,
        request = request, current_user = current_user
    )


@router.post('/suppliers', response_model = SupplierOut)
async def create_supplier_endpoint(
    request: Request,
    data: SupplierIn,
    db: Session = Depends(GET_DB_TRANSACTION, scope = 'function'),
    owner: str = Depends(require_roles(*MANAGERS)),
    current_user: str = Depends(get_current_user)
) -> SupplierOut:
    ''' Endpoint: adds a supplier. '''
    message = f'Shop {owner}: {current_user} calls create_supplier.'
    logger.info(message)
    return await create_supplier_controller(
        db = db, owner = owner, data = data,
        request = request, current_user = current_user
    )


@router.patch('/suppliers/{supplier_id}', response_model = SupplierOut)
async def update_supplier_endpoint(
    request: Request,
    data: SupplierEdit = Depends(supplier_edit),
    db: Session = Depends(GET_DB_TRANSACTION, scope = 'function'),
    owner: str = Depends(require_roles(*MANAGERS)),
    current_user: str = Depends(get_current_user)
) -> SupplierOut:
    ''' Endpoint: changes a supplier. '''
    message = f'Shop {owner}: {current_user} calls update_supplier.'
    logger.info(message)
    return await update_supplier_controller(
        db = db, owner = owner, data = data,
        request = request, current_user = current_user
    )


@router.get('/categories', response_model = CategoriesResponse)
async def list_categories_endpoint(
    request: Request,
    db: Session = Depends(GET_DB_TRANSACTION, scope = 'function'),
    owner: str = Depends(get_current_owner),
    current_user: str = Depends(get_current_user)
) -> CategoriesResponse:
    ''' Endpoint: the shop's categories. '''
    return await list_categories_controller(
        db = db, owner = owner,
        request = request, current_user = current_user
    )


@router.post('/categories', response_model = CategoryOut)
async def create_category_endpoint(
    request: Request,
    data: CategoryIn,
    db: Session = Depends(GET_DB_TRANSACTION, scope = 'function'),
    owner: str = Depends(require_roles(*MANAGERS)),
    current_user: str = Depends(get_current_user)
) -> CategoryOut:
    ''' Endpoint: adds a category. '''
    message = f'Shop {owner}: {current_user} calls create_category.'
    logger.info(message)
    return await create_category_controller(
        db = db, owner = owner, data = data,
        request = request, current_user = current_user
    )


@router.patch('/categories/{category_id}', response_model = CategoryOut)
async def rename_category_endpoint(
    request: Request,
    data: CategoryEdit = Depends(category_edit),
    db: Session = Depends(GET_DB_TRANSACTION, scope = 'function'),
    owner: str = Depends(require_roles(*MANAGERS)),
    current_user: str = Depends(get_current_user)
) -> CategoryOut:
    ''' Endpoint: renames a category. '''
    message = f'Shop {owner}: {current_user} calls rename_category.'
    logger.info(message)
    return await rename_category_controller(
        db = db, owner = owner, data = data,
        request = request, current_user = current_user
    )


@router.get('/products/{sku}/suppliers', response_model = ProductSuppliersResponse)
async def list_product_suppliers_endpoint(
    request: Request,
    sku: str = Path(..., min_length = 1, max_length = 40),
    db: Session = Depends(GET_DB_TRANSACTION, scope = 'function'),
    owner: str = Depends(get_current_owner),
    current_user: str = Depends(get_current_user)
) -> ProductSuppliersResponse:
    ''' Endpoint: who offers one product. '''
    return await list_product_suppliers_controller(
        db = db, owner = owner, sku = sku,
        request = request, current_user = current_user
    )


@router.post('/products/{sku}/suppliers', response_model = ProductSupplierOut)
async def add_product_supplier_endpoint(
    request: Request,
    data: ProductSupplierNew = Depends(new_product_supplier),
    db: Session = Depends(GET_DB_TRANSACTION, scope = 'function'),
    owner: str = Depends(require_roles(*MANAGERS)),
    current_user: str = Depends(get_current_user)
) -> ProductSupplierOut:
    ''' Endpoint: records that a supplier offers a product. '''
    message = f'Shop {owner}: {current_user} calls add_product_supplier.'
    logger.info(message)
    return await add_product_supplier_controller(
        db = db, owner = owner, data = data,
        request = request, current_user = current_user
    )
