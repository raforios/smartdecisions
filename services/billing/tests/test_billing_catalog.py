'''
    The catalogue's masters: one table of suppliers with the shop's types, a
    laboratory named from a product becomes a supplier that manufactures, a
    NIT is not repeated, and one shop never reaches another's suppliers.
'''
import pytest

from core.exceptions import RegisterAlreadyExistsError, RegisterNotFoundError
from schemas.billing import ProductIn, ProductPatch
from schemas.billing_catalog import (
    CatalogError,
    CategoryEdit,
    CategoryIn,
    ProductSupplierNew,
    SupplierEdit,
    SupplierIn,
    SupplierTypeEdit,
    SupplierTypeIn
)
from schemas.billing_shop import ShopIn
from services import billing, billing_catalog, billing_shop
from tests.test_billing import OTHER_OWNER, OWNER, _database, _laboratory # pylint: disable=unused-import


def _distributor(db) -> int:
    '''A distributor type of the demo shop.'''
    return billing_catalog.create_supplier_type(db, OWNER, SupplierTypeIn(
        name = 'Droguería')).id


def test_a_product_points_to_a_registered_laboratory(db):
    '''Its laboratory is a supplier registered before, of a type that manufactures.'''
    billing.create_product(db, OWNER, ProductIn(sku = 'PARA500', description = 'Paracetamol',
                                                manufacturer_id = _laboratory(db),
                                                category = 'Analgésicos'))
    distributor = billing_catalog.create_supplier(db, OWNER, SupplierIn(
        supplier_type_id = _distributor(db), name = 'Droguería', document = '777'))
    with pytest.raises(RegisterNotFoundError) as not_a_maker:
        billing.create_product(db, OWNER, ProductIn(sku = 'IBU400', description = 'Ibuprofeno',
                                                    manufacturer_id = distributor.id))
    assert not_a_maker.value.detail == CatalogError.MANUFACTURER_NOT_FOUND.value
    assert [category.name for category in billing_catalog.list_categories(db, OWNER).items] == [
        'Analgésicos']


def test_a_product_reads_its_laboratory_and_category_by_name(db):
    '''What the rest of the service reads is the same record as before.'''
    billing.create_product(db, OWNER, ProductIn(sku = 'PARA500', description = 'Paracetamol',
                                                manufacturer_id = _laboratory(db)))
    billing.update_product(db, OWNER, 'PARA500', ProductPatch(category = 'Fiebre'))
    shop = billing_shop.shop_of(db, OWNER)
    record = billing_catalog.product_record(billing_catalog.find_product(db, shop, 'PARA500'))
    assert (record['laboratory'], record['category']) == ('Lab Demo', 'Fiebre')
    assert record['manufacturer_id'] == _laboratory(db)
    assert billing_catalog.manufacturer_of(db, shop, _laboratory(db)).name == 'Lab Demo'
    assert [product.sku for product in billing_catalog.shop_products(db, shop)] == ['PARA500']


def test_a_category_is_named_once_and_renamed(db):
    '''The same name is refused; renaming keeps its products.'''
    category = billing_catalog.create_category(db, OWNER, CategoryIn(name = 'Vitaminas'))
    with pytest.raises(RegisterAlreadyExistsError):
        billing_catalog.create_category(db, OWNER, CategoryIn(name = 'Vitaminas'))
    renamed = billing_catalog.rename_category(db, OWNER, CategoryEdit(
        category_id = category.id, name = 'Suplementos'))
    shop = billing_shop.shop_of(db, OWNER)
    assert renamed.name == billing_catalog.category_named(db, shop, 'Suplementos').name
    assert billing_catalog.category_named(db, shop, None) is None


def test_a_supplier_type_is_named_once_and_changes(db):
    '''The same name is refused; it can stop being used.'''
    type_id = _distributor(db)
    with pytest.raises(RegisterAlreadyExistsError) as repeated:
        billing_catalog.create_supplier_type(db, OWNER, SupplierTypeIn(name = 'Droguería'))
    assert repeated.value.detail == CatalogError.SUPPLIER_TYPE_ALREADY_EXISTS.value
    changed = billing_catalog.update_supplier_type(db, OWNER, SupplierTypeEdit(
        supplier_type_id = type_id, is_active = False))
    assert not changed.is_active


def test_a_supplier_keeps_its_details_and_its_nit_is_not_repeated(db):
    '''Contact and credit days stay; a second supplier with that NIT is refused.'''
    type_id = _distributor(db)
    supplier = billing_catalog.create_supplier(db, OWNER, SupplierIn(
        supplier_type_id = type_id, name = 'Droguería Demo', document = '1020304',
        contact_name = 'Ana', credit_days = 30))
    with pytest.raises(RegisterAlreadyExistsError) as repeated:
        billing_catalog.create_supplier(db, OWNER, SupplierIn(
            supplier_type_id = type_id, name = 'Otra', document = '1020304'))
    assert repeated.value.detail == CatalogError.SUPPLIER_ALREADY_EXISTS.value
    changed = billing_catalog.update_supplier(db, OWNER, SupplierEdit(
        supplier_id = supplier.id, phone = '2223344'))
    assert (changed.credit_days, changed.phone) == (30, '2223344')
    assert changed.updated_at is not None


def test_another_shop_does_not_reach_a_supplier_or_its_type(db):
    '''Another shop's supplier answers like one that does not exist.'''
    billing_shop.save_shop(db, OTHER_OWNER, ShopIn(trade_name = 'Otra'), OTHER_OWNER)
    supplier = billing_catalog.create_supplier(db, OWNER, SupplierIn(
        supplier_type_id = _distributor(db), name = 'Droguería Demo', document = '555'))
    with pytest.raises(RegisterNotFoundError) as foreign:
        billing_catalog.update_supplier(db, OTHER_OWNER, SupplierEdit(
            supplier_id = supplier.id, name = 'x'))
    assert foreign.value.detail == CatalogError.SUPPLIER_NOT_FOUND.value
    with pytest.raises(RegisterNotFoundError) as foreign_type:
        billing_catalog.create_supplier(db, OTHER_OWNER, SupplierIn(
            supplier_type_id = supplier.supplier_type_id, name = 'x', document = '1'))
    assert foreign_type.value.detail == CatalogError.SUPPLIER_TYPE_NOT_FOUND.value


def test_who_offers_a_product_is_recorded_once(db):
    '''A supplier offers a product once, with its own code for it.'''
    billing.create_product(db, OWNER, ProductIn(sku = 'PARA500', description = 'Paracetamol',
                                                manufacturer_id = _laboratory(db)))
    supplier = billing_catalog.create_supplier(db, OWNER, SupplierIn(
        supplier_type_id = _distributor(db), name = 'Droguería Demo', document = '555'))
    link = billing_catalog.add_product_supplier(db, OWNER, ProductSupplierNew(
        sku = 'PARA500', supplier_id = supplier.id, supplier_code = 'D-77'))
    assert (link.supplier_name, link.supplier_code) == ('Droguería Demo', 'D-77')
    with pytest.raises(RegisterAlreadyExistsError):
        billing_catalog.add_product_supplier(db, OWNER, ProductSupplierNew(
            sku = 'PARA500', supplier_id = supplier.id))
    assert billing_catalog.list_product_suppliers(db, OWNER, 'PARA500').total == 1
