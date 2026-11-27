'''
    WMS Models: what VENDER describes (its suppliers and its catalog of
    products), the lots, and the receipts it sends.

    Each supplier and each product keeps VENDER's id beside its code, so a
    code changed in VENDER reaches the same row and stays traced. A product lives
    once per client, in two presentations: the unit and the package of
    `factor` units, each with its outer measures. A receipt is for one
    supplier and one warehouse.
'''
from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Column,
    Date,
    DateTime,
    Integer,
    Numeric,
    String,
    UniqueConstraint,
    true
)
from sqlalchemy.orm import relationship

from core.db_connection import Base
from models.wms_columns import DocumentColumns, VenderColumns, created_stamp, enum_of, metres
from models.wms_columns import parent, user
from schemas.wms_codes import CodeKind, CodePresentation
from schemas.wms_inbound import InboundStatus


def _kilograms() -> Column:
    '''
        A weight in kilograms (0.3 is 300 g), never empty.
    '''
    return Column(Numeric(10, 3), nullable = False)


class Supplier(VenderColumns, Base):  # pylint: disable=too-few-public-methods
    '''
        A supplier of the client, as VENDER keeps it: its id in VENDER, the
        code receipts and orders name it by, and its trade name.
    '''
    __tablename__ = 'wms_suppliers'
    __table_args__ = (UniqueConstraint('client', 'vender_id'), UniqueConstraint('client', 'code'))

    name = Column(String(120), nullable = False)
    created_at = created_stamp()
    updated_at = Column(DateTime(timezone = True), nullable = True)


class Product(Base):  # pylint: disable=too-few-public-methods
    '''
        A product of the client's catalog, by its id and SKU in VENDER, of
        one supplier. Its stock is kept in units; a package holds `factor`
        of them (1 when it is sold by the unit, and then both presentations
        measure the same). Withdrawn when the catalog no longer has it, never
        deleted: what it left in stock is still dispatched.
    '''
    __tablename__ = 'wms_products'
    __table_args__ = (UniqueConstraint('client', 'vender_id'), UniqueConstraint('client', 'sku'),
                      CheckConstraint('factor >= 1', name = 'ck_wms_product_factor'))

    id = Column(Integer, primary_key = True, index = True)
    client = Column(String(120), nullable = False, index = True)
    vender_id = Column(Integer, nullable = False)
    sku = Column(String(60), nullable = False)
    # VENDER's catalog may not give it: the screens then show the SKU alone.
    name = Column(String(160), nullable = True)
    supplier_id = parent('wms_suppliers')
    factor = Column(Integer, nullable = False)
    barcode = Column(String(40), nullable = True)
    length_cm_uni = metres()
    width_cm_uni = metres()
    height_cm_uni = metres()
    weight_kg_uni = _kilograms()
    length_cm_pack = metres()
    width_cm_pack = metres()
    height_cm_pack = metres()
    weight_kg_pack = _kilograms()
    # The stock to keep between, in units, when VENDER gives it.
    stock_min_uni = Column(Numeric(14, 3), nullable = True)
    stock_max_uni = Column(Numeric(14, 3), nullable = True)
    active = Column(Boolean, nullable = False, server_default = true())
    created_at = created_stamp()
    updated_at = Column(DateTime(timezone = True), nullable = True)

    supplier = relationship('Supplier')


class Lot(Base):  # pylint: disable=too-few-public-methods
    '''
        A lot of a product, with the expiry VENDER gave it.
    '''
    __tablename__ = 'wms_lots'
    __table_args__ = (UniqueConstraint('product_id', 'lot_code'),)

    id = Column(Integer, primary_key = True)
    product_id = parent('wms_products', cascade = True)
    lot_code = Column(String(60), nullable = False)
    expiry_date = Column(Date, nullable = True)


class InboundRequest(DocumentColumns, Base):  # pylint: disable=too-few-public-methods
    '''
        A receipt from VENDER, of one supplier into one warehouse (the one
        of the layout matched to VENDER's warehouse it names). A resend of
        its id with other quantities replaces its lines. The initial load
        of a warehouse that already works (VENDER marks it) is never placed
        by itself: its lines wait «to place» until the walk finds them.
    '''
    __tablename__ = 'wms_inbound_requests'
    __table_args__ = (UniqueConstraint('client', 'vender_id'),)

    initial_load = Column(Boolean, nullable = False, default = False)

    status = Column(enum_of(InboundStatus), nullable = False, default = InboundStatus.RECEIVED)
    received_by = user()
    received_at = created_stamp()
    completed_at = Column(DateTime(timezone = True), nullable = True)
    notified_at = Column(DateTime(timezone = True), nullable = True)

    vender_warehouse = relationship('VenderWarehouse')
    warehouse = relationship('Warehouse')
    supplier = relationship('Supplier')
    lines = relationship('InboundLine', order_by = 'InboundLine.line_number',
                         cascade = 'all, delete-orphan')


class InboundLine(Base):  # pylint: disable=too-few-public-methods
    '''
        One line of a receipt: the product, its lot, and how many units and
        packages came, as VENDER sent them; in units, the packages times the
        product's factor plus the units. A line a resend left out stays,
        with nothing, so its movements keep the line they came from.
    '''
    __tablename__ = 'wms_inbound_lines'
    __table_args__ = (UniqueConstraint('request_id', 'line_number'),
                      CheckConstraint('units >= 0 AND packages >= 0',
                                      name = 'ck_wms_inbound_quantity'))

    id = Column(Integer, primary_key = True)
    request_id = parent('wms_inbound_requests', cascade = True)
    line_number = Column(Integer, nullable = False)
    product_id = parent('wms_products')
    lot_id = parent('wms_lots', nullable = True)
    units = Column(Numeric(14, 3), nullable = False)
    packages = Column(Numeric(14, 3), nullable = False)

    product = relationship('Product')
    lot = relationship('Lot')
    # What was placed for the line and, when a resend lowered it, taken back.
    placements = relationship('Movement', viewonly = True)
    # What orders took of an initial load's line before it was found.
    unlocated = relationship('Reservation', viewonly = True)


class ProductCode(Base):  # pylint: disable=too-few-public-methods
    '''
        A code a product is read by, besides VENDER's barcode: the
        presentation it stands for and how it is written. Unique per client.
    '''
    __tablename__ = 'wms_product_codes'
    __table_args__ = (UniqueConstraint('client', 'code'),)

    id = Column(Integer, primary_key = True)
    client = Column(String(120), nullable = False, index = True)
    product_id = parent('wms_products', cascade = True)
    code = Column(String(60), nullable = False)
    presentation = Column(enum_of(CodePresentation), nullable = False)
    kind = Column(enum_of(CodeKind), nullable = False)
    created_by = user()
    created_at = created_stamp()

    product = relationship('Product')
