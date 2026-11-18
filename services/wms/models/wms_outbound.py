'''
    WMS Models: the dispatch orders VENDER sends, their lines and what was
    set aside for each line in which location.

    An order is of one supplier and from one warehouse (the contract of
    18-nov-2026). A line keeps the lot as VENDER asked for it: the lot may
    not be in stock, and what was set aside from another lot is said apart.
    The customer, route, truck and delivery date are kept when they come,
    though nothing uses them for now (Rafael, 18-nov-2026).
'''
from sqlalchemy import CheckConstraint, Column, Date, DateTime, Integer, Numeric, String, Text
from sqlalchemy import UniqueConstraint
from sqlalchemy.orm import relationship

from core.db_connection import Base
from models.wms_columns import DocumentColumns, created_stamp, enum_of, parent, user
from schemas.wms_outbound import OutboundStatus


class OutboundOrder(DocumentColumns, Base):  # pylint: disable=too-few-public-methods
    '''
        A dispatch order from VENDER, of a supplier from a warehouse. Like a
        receipt, an idempotency key, when sent, and the hash of what arrived
        make a resend harmless.
    '''
    __tablename__ = 'wms_outbound_orders'
    __table_args__ = (UniqueConstraint('client', 'idempotency_key'),)

    delivery_date = Column(Date, nullable = True)
    customer_code = Column(String(40), nullable = True)
    customer_name = Column(String(120), nullable = True)
    route_code = Column(String(40), nullable = True)
    truck_code = Column(String(40), nullable = True)
    status = Column(enum_of(OutboundStatus), nullable = False, default = OutboundStatus.RECEIVED)
    received_by = user()
    received_at = created_stamp()
    completed_at = Column(DateTime(timezone = True), nullable = True)

    warehouse = relationship('Warehouse')
    supplier = relationship('Supplier')
    lines = relationship('OutboundLine', order_by = 'OutboundLine.line_number',
                         cascade = 'all, delete-orphan')


class OutboundLine(Base):  # pylint: disable=too-few-public-methods
    '''
        One line of an order: the product, the lot asked for, and how many
        units and packages; in units, the packages times the product's
        factor plus the units.
    '''
    __tablename__ = 'wms_outbound_lines'
    __table_args__ = (UniqueConstraint('order_id', 'line_number'),
                      CheckConstraint('units >= 0 AND packages >= 0 AND units + packages > 0',
                                      name = 'ck_wms_outbound_quantity'))

    id = Column(Integer, primary_key = True)
    order_id = parent('wms_outbound_orders', cascade = True)
    line_number = Column(Integer, nullable = False)
    product_id = parent('wms_products')
    lot_code = Column(String(60), nullable = True)
    units = Column(Numeric(14, 3), nullable = False)
    packages = Column(Numeric(14, 3), nullable = False)

    product = relationship('Product')
    reservations = relationship('Reservation', order_by = 'Reservation.id',
                                cascade = 'all, delete-orphan')


class Reservation(Base):  # pylint: disable=too-few-public-methods
    '''
        What was set aside for a line in a location, in base units, so no
        other order counts on it. What is still set aside is this quantity
        minus the picks that point to it.
    '''
    __tablename__ = 'wms_outbound_reservations'
    __table_args__ = (CheckConstraint('quantity > 0', name = 'ck_wms_reservation_quantity'),)

    id = Column(Integer, primary_key = True)
    line_id = parent('wms_outbound_lines', cascade = True)
    level_id = parent('wms_element_levels')
    lot_id = parent('wms_lots', nullable = True)
    quantity = Column(Numeric(14, 3), nullable = False)

    lot = relationship('Lot')
    picks = relationship('Movement', viewonly = True)
