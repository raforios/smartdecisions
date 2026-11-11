'''
    Billing Models: the catalogue and the suppliers.

    One table of suppliers, with types the shop defines: the laboratory that
    makes a product is a supplier whose type can manufacture, and the one the
    shop buys from is a supplier too (Rafael, 10-nov-2026). Which supplier
    offers which product is kept whether or not it was ever bought.
'''
from sqlalchemy import Boolean, Column, DateTime, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import relationship

from core.db_connection import Base
from models.billing_columns import created_stamp, money, parent, units


class SupplierType(Base):  # pylint: disable=too-few-public-methods
    '''
        A kind of supplier the shop names (laboratory, drugstore,
        distributor). `is_manufacturer` says whether a supplier of this kind
        can be the maker of a product.
    '''
    __tablename__ = 'billing_supplier_types'
    __table_args__ = (UniqueConstraint('shop_id', 'name'),)

    id = Column(Integer, primary_key = True, index = True)
    shop_id = parent('billing_shops')
    name = Column(String(80), nullable = False)
    is_manufacturer = Column(Boolean, nullable = False, default = False)
    is_active = Column(Boolean, nullable = False, default = True)
    created_at = created_stamp()

    suppliers = relationship('Supplier', back_populates = 'supplier_type')


class Supplier(Base):  # pylint: disable=too-few-public-methods
    '''
        A supplier of the shop: who makes a product, who it buys from, or
        both. `credit_days` 0 means it is paid on the spot.
    '''
    __tablename__ = 'billing_suppliers'
    __table_args__ = (UniqueConstraint('shop_id', 'document'),)

    id = Column(Integer, primary_key = True, index = True)
    shop_id = parent('billing_shops')
    supplier_type_id = parent('billing_supplier_types')
    # Empty for a laboratory named from a product before its NIT is known.
    document = Column(String(40), nullable = True)
    name = Column(String(200), nullable = False)
    address = Column(String(300), nullable = True)
    contact_name = Column(String(200), nullable = True)
    phone = Column(String(40), nullable = True)
    email = Column(String(254), nullable = True)
    credit_days = Column(Integer, nullable = False, default = 0)
    notes = Column(Text, nullable = True)
    is_active = Column(Boolean, nullable = False, default = True)
    created_at = created_stamp()
    updated_at = Column(DateTime(timezone = True), nullable = True)

    supplier_type = relationship('SupplierType', back_populates = 'suppliers')
    products_offered = relationship('ProductSupplier', back_populates = 'supplier')


class Category(Base):  # pylint: disable=too-few-public-methods
    '''
        How the shop groups its products.
    '''
    __tablename__ = 'billing_categories'
    __table_args__ = (UniqueConstraint('shop_id', 'name'),)

    id = Column(Integer, primary_key = True, index = True)
    shop_id = parent('billing_shops')
    name = Column(String(80), nullable = False)
    created_at = created_stamp()

    products = relationship('Product', back_populates = 'category')


class Product(Base):  # pylint: disable=too-few-public-methods
    '''
        A product of the shop's catalogue. `min_stock` is what triggers a
        purchase order; the SIN codes are its homologation. Its stock is not
        here: it is the sum of its lots in each branch.
    '''
    __tablename__ = 'billing_products'
    __table_args__ = (UniqueConstraint('shop_id', 'sku'),)

    id = Column(Integer, primary_key = True, index = True)
    shop_id = parent('billing_shops')
    sku = Column(String(40), nullable = False)
    description = Column(String(200), nullable = False)
    brand = Column(String(120), nullable = True)
    manufacturer_id = parent('billing_suppliers', nullable = True)
    category_id = parent('billing_categories', nullable = True)
    unit = Column(String(20), nullable = False)
    barcode = Column(String(60), nullable = True)
    min_stock = Column(units(), nullable = False, default = 0)
    suggested_price = Column(money(), nullable = True)
    requires_prescription = Column(Boolean, nullable = False, default = False)
    is_active = Column(Boolean, nullable = False, default = True)
    sin_activity_code = Column(String(20), nullable = True)
    sin_product_code = Column(String(20), nullable = True)
    sin_unit_code = Column(Integer, nullable = True)
    created_at = created_stamp()
    updated_at = Column(DateTime(timezone = True), nullable = True)

    manufacturer = relationship('Supplier')
    category = relationship('Category', back_populates = 'products')
    suppliers = relationship('ProductSupplier', back_populates = 'product')
    lots = relationship('Lot', back_populates = 'product')


class ProductSupplier(Base):  # pylint: disable=too-few-public-methods
    '''
        A supplier offers a product, and what it calls it.
    '''
    __tablename__ = 'billing_product_suppliers'
    __table_args__ = (UniqueConstraint('product_id', 'supplier_id'),)

    id = Column(Integer, primary_key = True, index = True)
    product_id = parent('billing_products', cascade = True)
    supplier_id = parent('billing_suppliers')
    supplier_code = Column(String(60), nullable = True)
    created_at = created_stamp()

    product = relationship('Product', back_populates = 'suppliers')
    supplier = relationship('Supplier', back_populates = 'products_offered')
