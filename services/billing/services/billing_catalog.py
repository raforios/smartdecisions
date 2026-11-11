'''
    Pharmacy billing: the catalogue's masters — supplier types, suppliers,
    categories and who offers each product — and how a product reads.

    One table of suppliers with types the shop defines (Rafael, 10-nov-2026):
    the laboratory of a product is a supplier whose type can manufacture. A
    product names its laboratory and its category by name, as the API always
    took them; the one that does not exist yet is created then, the type of
    a first laboratory included (`BILLING_MANUFACTURER_TYPE_NAME`).
'''
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from core.exceptions import RegisterAlreadyExistsError, RegisterNotFoundError
from core.logger_config import custom_logger as logger
from core.utils import get_current_time_gmt, load_parameters
from models.billing import Shop
from models.billing_catalog import Category, Product, ProductSupplier, Supplier, SupplierType
from schemas.billing import BillingError
from schemas.billing_catalog import (
    CatalogError,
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
from services.billing_shop import shop_of

MANUFACTURER_TYPE_NAME = load_parameters(
    {'BILLING_MANUFACTURER_TYPE_NAME': str})['BILLING_MANUFACTURER_TYPE_NAME']

# What a product says about itself, as the services read it.
PRODUCT_FIELDS = ('sku', 'description', 'unit', 'barcode', 'min_stock', 'suggested_price',
                  'requires_prescription', 'is_active', 'sin_activity_code',
                  'sin_product_code', 'sin_unit_code')


def find_product(
    db: Session,
    shop: Shop,
    sku: str
) -> Product | None:
    '''
        One product of the shop, or None.

        Args:
            db (Session): The database session.
            shop (Shop): The shop.
            sku (str): The product.

        Returns:
            Product | None: The product.
    '''
    return db.execute(select(Product).where(Product.shop_id == shop.id,
                                            Product.sku == sku)).scalar_one_or_none()


def shop_products(
    db: Session,
    shop: Shop
) -> list[Product]:
    '''
        The shop's whole catalogue, by SKU.

        Args:
            db (Session): The database session.
            shop (Shop): The shop.

        Returns:
            list[Product]: The products.
    '''
    return list(db.execute(select(Product).where(Product.shop_id == shop.id)
                           .order_by(Product.sku)).scalars())


def product_record(product: Product) -> dict[str, Any]:
    '''
        A product as the services read it: its laboratory and category by
        name, its times as ISO strings.

        Args:
            product (Product): The product.

        Returns:
            dict[str, Any]: The record.
    '''
    record = {field: getattr(product, field) for field in PRODUCT_FIELDS}
    record.update(
        laboratory = product.manufacturer.name if product.manufacturer else '',
        category = product.category.name if product.category else None,
        created_at = product.created_at.isoformat(timespec = 'seconds'),
        updated_at = (product.updated_at.isoformat(timespec = 'seconds')
                      if product.updated_at else None)
    )
    return record


def manufacturer_named(
    db: Session,
    shop: Shop,
    name: str
) -> Supplier:
    '''
        The laboratory of that name, created when the shop does not have it
        yet — with the manufacturer type, created too if it is the first.

        Args:
            db (Session): The database session.
            shop (Shop): The shop.
            name (str): The laboratory's name.

        Returns:
            Supplier: The laboratory.
    '''
    found = db.execute(select(Supplier).join(SupplierType).where(
        Supplier.shop_id == shop.id, Supplier.name == name,
        SupplierType.is_manufacturer.is_(True))).scalars().first()
    if found is not None:
        return found
    kind = db.execute(select(SupplierType).where(
        SupplierType.shop_id == shop.id, SupplierType.is_manufacturer.is_(True))
        .order_by(SupplierType.id)).scalars().first()
    if kind is None:
        kind = SupplierType(shop_id = shop.id, name = MANUFACTURER_TYPE_NAME,
                            is_manufacturer = True)
    laboratory = Supplier(shop_id = shop.id, supplier_type = kind, name = name)
    db.add(laboratory)
    db.flush()
    message = f'Laboratory {name} registered for shop {shop.id} from a product.'
    logger.info(message)
    return laboratory


def category_named(
    db: Session,
    shop: Shop,
    name: str | None
) -> Category | None:
    '''
        The category of that name, created when the shop does not have it.

        Args:
            db (Session): The database session.
            shop (Shop): The shop.
            name (str | None): The category's name, or none.

        Returns:
            Category | None: The category.
    '''
    if not name:
        return None
    found = db.execute(select(Category).where(Category.shop_id == shop.id,
                                              Category.name == name)).scalar_one_or_none()
    if found is not None:
        return found
    category = Category(shop_id = shop.id, name = name)
    db.add(category)
    db.flush()
    return category


def list_supplier_types(
    db: Session,
    owner: str
) -> SupplierTypesResponse:
    '''
        The shop's supplier types, by name.

        Args:
            db (Session): The database session.
            owner (str): The `client` of the token.

        Returns:
            SupplierTypesResponse: The types.
    '''
    shop = shop_of(db, owner)
    kinds = db.execute(select(SupplierType).where(SupplierType.shop_id == shop.id)
                       .order_by(SupplierType.name)).scalars()
    items = [SupplierTypeOut.model_validate(kind, from_attributes = True) for kind in kinds]
    return SupplierTypesResponse(items = items, total = len(items))


def create_supplier_type(
    db: Session,
    owner: str,
    data: SupplierTypeIn
) -> SupplierTypeOut:
    '''
        Adds a supplier type.

        Args:
            db (Session): The database session.
            owner (str): The `client` of the token.
            data (SupplierTypeIn): The type.

        Returns:
            SupplierTypeOut: The type as stored.

        Raises:
            RegisterAlreadyExistsError: The shop has a type of that name.
    '''
    shop = shop_of(db, owner)
    if db.execute(select(SupplierType.id).where(SupplierType.shop_id == shop.id,
                                                SupplierType.name == data.name)).first():
        raise RegisterAlreadyExistsError(detail = CatalogError.SUPPLIER_TYPE_ALREADY_EXISTS.value)
    kind = SupplierType(shop_id = shop.id, **data.model_dump())
    db.add(kind)
    db.flush()
    return SupplierTypeOut.model_validate(kind, from_attributes = True)


def update_supplier_type(
    db: Session,
    owner: str,
    edit: SupplierTypeEdit
) -> SupplierTypeOut:
    '''
        Changes a supplier type.

        Args:
            db (Session): The database session.
            owner (str): The `client` of the token.
            edit (SupplierTypeEdit): The type and the fields to change.

        Returns:
            SupplierTypeOut: The type as stored.

        Raises:
            RegisterNotFoundError: SUPPLIER_TYPE_NOT_FOUND.
    '''
    kind = _supplier_type_of(db, shop_of(db, owner), edit.supplier_type_id)
    for field, value in edit.model_dump(exclude_unset = True,
                                        exclude = {'supplier_type_id'}).items():
        setattr(kind, field, value)
    db.flush()
    return SupplierTypeOut.model_validate(kind, from_attributes = True)


def list_suppliers(
    db: Session,
    owner: str
) -> SuppliersResponse:
    '''
        The shop's suppliers, by name.

        Args:
            db (Session): The database session.
            owner (str): The `client` of the token.

        Returns:
            SuppliersResponse: The suppliers.
    '''
    shop = shop_of(db, owner)
    suppliers = db.execute(select(Supplier).where(Supplier.shop_id == shop.id)
                           .order_by(Supplier.name)).scalars()
    items = [SupplierOut.model_validate(supplier, from_attributes = True)
             for supplier in suppliers]
    return SuppliersResponse(items = items, total = len(items))


def create_supplier(
    db: Session,
    owner: str,
    data: SupplierIn
) -> SupplierOut:
    '''
        Adds a supplier of a type of the shop.

        Args:
            db (Session): The database session.
            owner (str): The `client` of the token.
            data (SupplierIn): The supplier.

        Returns:
            SupplierOut: The supplier as stored.

        Raises:
            RegisterNotFoundError: SUPPLIER_TYPE_NOT_FOUND.
            RegisterAlreadyExistsError: The shop has a supplier with that NIT.
    '''
    shop = shop_of(db, owner)
    _supplier_type_of(db, shop, data.supplier_type_id)
    _refuse_repeated_document(db, shop, data.document)
    supplier = Supplier(shop_id = shop.id, **data.model_dump())
    db.add(supplier)
    db.flush()
    message = f'Supplier {data.name} registered for {owner}.'
    logger.info(message)
    return SupplierOut.model_validate(supplier, from_attributes = True)


def update_supplier(
    db: Session,
    owner: str,
    edit: SupplierEdit
) -> SupplierOut:
    '''
        Changes a supplier.

        Args:
            db (Session): The database session.
            owner (str): The `client` of the token.
            edit (SupplierEdit): The supplier and the fields to change.

        Returns:
            SupplierOut: The supplier as stored.

        Raises:
            RegisterNotFoundError: SUPPLIER_NOT_FOUND or SUPPLIER_TYPE_NOT_FOUND.
            RegisterAlreadyExistsError: Another supplier has that NIT.
    '''
    shop = shop_of(db, owner)
    supplier = _supplier_of(db, shop, edit.supplier_id)
    changes = edit.model_dump(exclude_unset = True, exclude = {'supplier_id'})
    if 'supplier_type_id' in changes:
        _supplier_type_of(db, shop, changes['supplier_type_id'])
    if changes.get('document') and changes['document'] != supplier.document:
        _refuse_repeated_document(db, shop, changes['document'])
    for field, value in changes.items():
        setattr(supplier, field, value)
    supplier.updated_at = get_current_time_gmt()
    db.flush()
    return SupplierOut.model_validate(supplier, from_attributes = True)


def list_categories(
    db: Session,
    owner: str
) -> CategoriesResponse:
    '''
        The shop's categories, by name.

        Args:
            db (Session): The database session.
            owner (str): The `client` of the token.

        Returns:
            CategoriesResponse: The categories.
    '''
    shop = shop_of(db, owner)
    categories = db.execute(select(Category).where(Category.shop_id == shop.id)
                            .order_by(Category.name)).scalars()
    items = [CategoryOut.model_validate(category, from_attributes = True)
             for category in categories]
    return CategoriesResponse(items = items, total = len(items))


def create_category(
    db: Session,
    owner: str,
    data: CategoryIn
) -> CategoryOut:
    '''
        Adds a category.

        Args:
            db (Session): The database session.
            owner (str): The `client` of the token.
            data (CategoryIn): The category.

        Returns:
            CategoryOut: The category as stored.

        Raises:
            RegisterAlreadyExistsError: The shop has a category of that name.
    '''
    shop = shop_of(db, owner)
    if db.execute(select(Category.id).where(Category.shop_id == shop.id,
                                            Category.name == data.name)).first():
        raise RegisterAlreadyExistsError(detail = CatalogError.CATEGORY_ALREADY_EXISTS.value)
    category = Category(shop_id = shop.id, name = data.name)
    db.add(category)
    db.flush()
    return CategoryOut.model_validate(category, from_attributes = True)


def rename_category(
    db: Session,
    owner: str,
    edit: CategoryEdit
) -> CategoryOut:
    '''
        Renames a category; its products follow it.

        Args:
            db (Session): The database session.
            owner (str): The `client` of the token.
            edit (CategoryEdit): The category and its new name.

        Returns:
            CategoryOut: The category as stored.

        Raises:
            RegisterNotFoundError: CATEGORY_NOT_FOUND.
    '''
    shop = shop_of(db, owner)
    category = db.execute(select(Category).where(
        Category.shop_id == shop.id, Category.id == edit.category_id)).scalar_one_or_none()
    if category is None:
        raise RegisterNotFoundError(detail = CatalogError.CATEGORY_NOT_FOUND.value)
    category.name = edit.name
    db.flush()
    return CategoryOut.model_validate(category, from_attributes = True)


def list_product_suppliers(
    db: Session,
    owner: str,
    sku: str
) -> ProductSuppliersResponse:
    '''
        Who offers one product.

        Args:
            db (Session): The database session.
            owner (str): The `client` of the token.
            sku (str): The product.

        Returns:
            ProductSuppliersResponse: Its suppliers.

        Raises:
            RegisterNotFoundError: PRODUCT_NOT_FOUND.
    '''
    product = _product_of(db, shop_of(db, owner), sku)
    items = [_product_supplier_out(link) for link in product.suppliers]
    return ProductSuppliersResponse(items = items, total = len(items))


def add_product_supplier(
    db: Session,
    owner: str,
    data: ProductSupplierNew
) -> ProductSupplierOut:
    '''
        Records that a supplier offers a product.

        Args:
            db (Session): The database session.
            owner (str): The `client` of the token.
            data (ProductSupplierNew): The product, the supplier and its code.

        Returns:
            ProductSupplierOut: The link as stored.

        Raises:
            RegisterNotFoundError: PRODUCT_NOT_FOUND or SUPPLIER_NOT_FOUND.
            RegisterAlreadyExistsError: The supplier already offers it.
    '''
    shop = shop_of(db, owner)
    product = _product_of(db, shop, data.sku)
    supplier = _supplier_of(db, shop, data.supplier_id)
    if any(link.supplier_id == supplier.id for link in product.suppliers):
        raise RegisterAlreadyExistsError(
            detail = CatalogError.PRODUCT_SUPPLIER_ALREADY_EXISTS.value)
    link = ProductSupplier(supplier = supplier, supplier_code = data.supplier_code)
    product.suppliers.append(link)
    db.flush()
    return _product_supplier_out(link)


def _product_of(
    db: Session,
    shop: Shop,
    sku: str
) -> Product:
    '''
        One product of the shop, or PRODUCT_NOT_FOUND.

        Args:
            db (Session): The database session.
            shop (Shop): The shop.
            sku (str): The product.

        Returns:
            Product: The product.
    '''
    product = find_product(db, shop, sku)
    if product is None:
        raise RegisterNotFoundError(detail = BillingError.PRODUCT_NOT_FOUND.value)
    return product


def _supplier_type_of(
    db: Session,
    shop: Shop,
    supplier_type_id: int
) -> SupplierType:
    '''
        One supplier type of the shop, or SUPPLIER_TYPE_NOT_FOUND.

        Args:
            db (Session): The database session.
            shop (Shop): The shop.
            supplier_type_id (int): The type.

        Returns:
            SupplierType: The type.
    '''
    kind = db.execute(select(SupplierType).where(
        SupplierType.shop_id == shop.id, SupplierType.id == supplier_type_id)
        ).scalar_one_or_none()
    if kind is None:
        raise RegisterNotFoundError(detail = CatalogError.SUPPLIER_TYPE_NOT_FOUND.value)
    return kind


def _supplier_of(
    db: Session,
    shop: Shop,
    supplier_id: int
) -> Supplier:
    '''
        One supplier of the shop, or SUPPLIER_NOT_FOUND: another shop's
        answers the same.

        Args:
            db (Session): The database session.
            shop (Shop): The shop.
            supplier_id (int): The supplier.

        Returns:
            Supplier: The supplier.
    '''
    supplier = db.execute(select(Supplier).where(
        Supplier.shop_id == shop.id, Supplier.id == supplier_id)).scalar_one_or_none()
    if supplier is None:
        raise RegisterNotFoundError(detail = CatalogError.SUPPLIER_NOT_FOUND.value)
    return supplier


def _refuse_repeated_document(
    db: Session,
    shop: Shop,
    document: str | None
) -> None:
    '''
        Refuses a NIT another supplier of the shop already has.

        Args:
            db (Session): The database session.
            shop (Shop): The shop.
            document (str | None): The NIT, or none.

        Raises:
            RegisterAlreadyExistsError: SUPPLIER_ALREADY_EXISTS.
    '''
    if document and db.execute(select(Supplier.id).where(
            Supplier.shop_id == shop.id, Supplier.document == document)).first():
        raise RegisterAlreadyExistsError(detail = CatalogError.SUPPLIER_ALREADY_EXISTS.value)


def _product_supplier_out(link: ProductSupplier) -> ProductSupplierOut:
    '''
        A supplier of a product as the API returns it.

        Args:
            link (ProductSupplier): The link.

        Returns:
            ProductSupplierOut: With the supplier's name.
    '''
    return ProductSupplierOut(id = link.id, supplier_id = link.supplier_id,
                              supplier_code = link.supplier_code,
                              supplier_name = link.supplier.name)
