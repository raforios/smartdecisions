'''
    Pharmacy billing: the suppliers, their types and the categories of the
    catalogue — step 2 of the shop's flow, before the inventory.
'''
from datetime import datetime
from enum import Enum

from pydantic import BaseModel, Field


class CatalogError(str, Enum):
    '''
        Why a request about suppliers or categories could not be served.
    '''
    SUPPLIER_TYPE_NOT_FOUND = 'SUPPLIER_TYPE_NOT_FOUND'
    SUPPLIER_TYPE_ALREADY_EXISTS = 'SUPPLIER_TYPE_ALREADY_EXISTS'
    SUPPLIER_NOT_FOUND = 'SUPPLIER_NOT_FOUND'
    SUPPLIER_ALREADY_EXISTS = 'SUPPLIER_ALREADY_EXISTS'
    CATEGORY_NOT_FOUND = 'CATEGORY_NOT_FOUND'
    CATEGORY_ALREADY_EXISTS = 'CATEGORY_ALREADY_EXISTS'
    PRODUCT_SUPPLIER_ALREADY_EXISTS = 'PRODUCT_SUPPLIER_ALREADY_EXISTS'
    MANUFACTURER_NOT_FOUND = 'MANUFACTURER_NOT_FOUND'


class SupplierTypeIn(BaseModel):
    '''
        A kind of supplier the shop names. `is_manufacturer`: a supplier of
        this kind can be the maker of a product (a laboratory).
    '''
    name: str = Field(..., min_length = 1, max_length = 80)
    is_manufacturer: bool = False


class SupplierTypePatch(BaseModel):
    '''
        What changes on a supplier type.
    '''
    name: str | None = Field(None, min_length = 1, max_length = 80)
    is_manufacturer: bool | None = None
    is_active: bool | None = None


class SupplierTypeEdit(SupplierTypePatch):
    '''
        Which supplier type changes, and how.
    '''
    supplier_type_id: int


class SupplierTypeOut(SupplierTypeIn):
    '''
        A supplier type as stored.
    '''
    id: int
    is_active: bool


class SupplierTypesResponse(BaseModel):
    '''
        The shop's supplier types.
    '''
    items: list[SupplierTypeOut]
    total: int


class SupplierIn(BaseModel):
    '''
        A supplier of the shop. `credit_days` 0 means it is paid on the spot.
    '''
    supplier_type_id: int
    name: str = Field(..., min_length = 1, max_length = 200)
    document: str = Field(..., min_length = 1, max_length = 40, description = 'NIT.')
    address: str | None = Field(None, max_length = 300)
    contact_name: str | None = Field(None, max_length = 200)
    phone: str | None = Field(None, max_length = 40)
    email: str | None = Field(None, max_length = 254, pattern = r'^[^@\s]+@[^@\s]+\.[^@\s]+$')
    credit_days: int = Field(0, ge = 0)
    notes: str | None = Field(None, max_length = 500)


class SupplierPatch(BaseModel):
    '''
        What changes on a supplier.
    '''
    supplier_type_id: int | None = None
    name: str | None = Field(None, min_length = 1, max_length = 200)
    document: str | None = Field(None, min_length = 1, max_length = 40)
    address: str | None = Field(None, max_length = 300)
    contact_name: str | None = Field(None, max_length = 200)
    phone: str | None = Field(None, max_length = 40)
    email: str | None = Field(None, max_length = 254, pattern = r'^[^@\s]+@[^@\s]+\.[^@\s]+$')
    credit_days: int | None = Field(None, ge = 0)
    notes: str | None = Field(None, max_length = 500)
    is_active: bool | None = None


class SupplierEdit(SupplierPatch):
    '''
        Which supplier changes, and how.
    '''
    supplier_id: int


class SupplierOut(SupplierIn):
    '''
        A supplier as stored.
    '''
    id: int
    is_active: bool
    created_at: datetime
    updated_at: datetime | None = None


class SuppliersResponse(BaseModel):
    '''
        The shop's suppliers.
    '''
    items: list[SupplierOut]
    total: int


class CategoryIn(BaseModel):
    '''
        How the shop groups its products.
    '''
    name: str = Field(..., min_length = 1, max_length = 80)


class CategoryEdit(CategoryIn):
    '''
        Which category is renamed.
    '''
    category_id: int


class CategoryOut(CategoryIn):
    '''
        A category as stored.
    '''
    id: int


class CategoriesResponse(BaseModel):
    '''
        The shop's categories.
    '''
    items: list[CategoryOut]
    total: int


class ProductSupplierIn(BaseModel):
    '''
        A supplier offers a product, and what it calls it.
    '''
    supplier_id: int
    supplier_code: str | None = Field(None, max_length = 60)


class ProductSupplierNew(ProductSupplierIn):
    '''
        Which product the supplier offers.
    '''
    sku: str = Field(..., min_length = 1, max_length = 40)


class ProductSupplierOut(ProductSupplierIn):
    '''
        A supplier of a product, by name.
    '''
    id: int
    supplier_name: str


class ProductSuppliersResponse(BaseModel):
    '''
        Who offers one product.
    '''
    items: list[ProductSupplierOut]
    total: int
