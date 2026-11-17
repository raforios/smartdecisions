'''
    WMS Models: the products VENDER describes, their presentations and lots,
    and the receipts it sends.

    A product lives once per client, in its catalog (Rafael, 16-nov-2026):
    the catalog creates it, corrects it and withdraws it. A receipt
    belongs to a city, never to a warehouse: VENDER does not know them.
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
from models.wms_columns import created_stamp, enum_of, metres, parent, user
from schemas.wms_inbound import InboundKind, InboundStatus



class Product(Base):  # pylint: disable=too-few-public-methods
    '''
        A product of the client, by its SKU in VENDER. Its stock is kept in
        its base unit.
    '''
    __tablename__ = 'wms_products'
    __table_args__ = (UniqueConstraint('client', 'sku'),)

    id = Column(Integer, primary_key = True, index = True)
    client = Column(String(120), nullable = False, index = True)
    sku = Column(String(60), nullable = False)
    description = Column(String(200), nullable = False)
    category = Column(String(80), nullable = True)
    brand = Column(String(80), nullable = True)
    tracks_lot = Column(Boolean, nullable = False)
    tracks_expiry = Column(Boolean, nullable = False)
    base_unit = Column(String(20), nullable = False)
    # Withdrawn from the catalog: no new receipts; its stock is still dispatched.
    active = Column(Boolean, nullable = False, server_default = true())
    created_at = created_stamp()
    updated_at = Column(DateTime(timezone = True), nullable = True)

    units = relationship('ProductUnit', order_by = 'ProductUnit.factor',
                         cascade = 'all, delete-orphan')


class ProductUnit(Base):  # pylint: disable=too-few-public-methods
    '''
        A presentation of a product (unit, box, sack, pallet): how many base
        units it holds and its outer measures, from which the capacity of a
        location is worked out.
    '''
    __tablename__ = 'wms_product_units'
    __table_args__ = (UniqueConstraint('product_id', 'unit'),
                      CheckConstraint('factor > 0', name = 'ck_wms_unit_factor'))

    id = Column(Integer, primary_key = True)
    product_id = parent('wms_products', cascade = True)
    unit = Column(String(20), nullable = False)
    factor = Column(Numeric(12, 3), nullable = False)
    barcode = Column(String(40), nullable = True)
    length_cm = metres()
    width_cm = metres()
    height_cm = metres()
    weight_kg = Column(Numeric(10, 3), nullable = False)


class Lot(Base):  # pylint: disable=too-few-public-methods
    '''
        A lot of a product, with its dates.
    '''
    __tablename__ = 'wms_lots'
    __table_args__ = (UniqueConstraint('product_id', 'lot_code'),)

    id = Column(Integer, primary_key = True)
    product_id = parent('wms_products', cascade = True)
    lot_code = Column(String(60), nullable = False)
    production_date = Column(Date, nullable = True)
    expiry_date = Column(Date, nullable = True)


class InboundRequest(Base):  # pylint: disable=too-few-public-methods
    '''
        A receipt from VENDER, for a city. The idempotency key makes a resend
        harmless; the hash of what arrived tells a resend from another
        message under the same key. That hash is kept, not derivable: the
        message itself is not stored whole.
    '''
    __tablename__ = 'wms_inbound_requests'
    __table_args__ = (UniqueConstraint('client', 'idempotency_key'),)

    id = Column(Integer, primary_key = True, index = True)
    client = Column(String(120), nullable = False, index = True)
    city = Column(String(80), nullable = False)
    kind = Column(enum_of(InboundKind), nullable = False)
    reference = Column(String(60), nullable = False)
    document_date = Column(Date, nullable = False)
    supplier_code = Column(String(40), nullable = True)
    supplier_name = Column(String(120), nullable = True)
    idempotency_key = Column(String(120), nullable = False)
    request_hash = Column(String(64), nullable = False)
    status = Column(enum_of(InboundStatus), nullable = False, default = InboundStatus.RECEIVED)
    received_by = user()
    received_at = created_stamp()
    completed_at = Column(DateTime(timezone = True), nullable = True)
    notified_at = Column(DateTime(timezone = True), nullable = True)

    lines = relationship('InboundLine', order_by = 'InboundLine.line_number',
                         cascade = 'all, delete-orphan')


class InboundLine(Base):  # pylint: disable=too-few-public-methods
    '''
        One line of a receipt: the product, the presentation it came in, the
        quantity in that presentation, and its lot.
    '''
    __tablename__ = 'wms_inbound_lines'
    __table_args__ = (UniqueConstraint('request_id', 'line_number'),
                      CheckConstraint('quantity > 0', name = 'ck_wms_inbound_quantity'))

    id = Column(Integer, primary_key = True)
    request_id = parent('wms_inbound_requests', cascade = True)
    line_number = Column(Integer, nullable = False)
    product_id = parent('wms_products')
    unit_id = parent('wms_product_units')
    lot_id = parent('wms_lots', nullable = True)
    quantity = Column(Numeric(14, 3), nullable = False)

    product = relationship('Product')
    unit = relationship('ProductUnit')
    lot = relationship('Lot')
    placements = relationship('Movement', viewonly = True)
