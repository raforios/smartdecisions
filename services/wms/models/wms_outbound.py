'''
    WMS Models: the dispatch orders VENDER sends, their lines and what was
    set aside for each line in which location.

    A line keeps the SKU, presentation and lot as VENDER sent them, besides
    the product when it is known: an order is accepted even for a product the
    warehouse never received (an inventory break), and its line must still
    say what was asked.
'''
from sqlalchemy import CheckConstraint, Column, Date, DateTime, Integer, Numeric, String
from sqlalchemy import UniqueConstraint
from sqlalchemy.orm import relationship

from core.db_connection import Base
from models.wms_columns import created_stamp, enum_of, parent, user
from schemas.wms_outbound import OutboundStatus


class OutboundOrder(Base):  # pylint: disable=too-few-public-methods
    '''
        A dispatch order from VENDER, for a city. Like a receipt, the
        idempotency key and the hash of what arrived make a resend harmless.
    '''
    __tablename__ = 'wms_outbound_orders'
    __table_args__ = (UniqueConstraint('client', 'idempotency_key'),)

    id = Column(Integer, primary_key = True, index = True)
    client = Column(String(120), nullable = False, index = True)
    city = Column(String(80), nullable = False)
    order_number = Column(String(60), nullable = False)
    document_date = Column(Date, nullable = False)
    delivery_date = Column(Date, nullable = True)
    customer_code = Column(String(40), nullable = True)
    customer_name = Column(String(120), nullable = True)
    route_code = Column(String(40), nullable = True)
    truck_code = Column(String(40), nullable = True)
    idempotency_key = Column(String(120), nullable = False)
    request_hash = Column(String(64), nullable = False)
    status = Column(enum_of(OutboundStatus), nullable = False, default = OutboundStatus.RECEIVED)
    received_by = user()
    received_at = created_stamp()
    completed_at = Column(DateTime(timezone = True), nullable = True)

    lines = relationship('OutboundLine', order_by = 'OutboundLine.line_number',
                         cascade = 'all, delete-orphan')


class OutboundLine(Base):  # pylint: disable=too-few-public-methods
    '''
        One line of an order, as VENDER sent it, with its product and
        presentation when the warehouse knows them.
    '''
    __tablename__ = 'wms_outbound_lines'
    __table_args__ = (UniqueConstraint('order_id', 'line_number'),
                      CheckConstraint('quantity > 0', name = 'ck_wms_outbound_quantity'))

    id = Column(Integer, primary_key = True)
    order_id = parent('wms_outbound_orders', cascade = True)
    line_number = Column(Integer, nullable = False)
    sku = Column(String(60), nullable = False)
    unit_name = Column(String(20), nullable = False)
    lot_code = Column(String(60), nullable = True)
    quantity = Column(Numeric(14, 3), nullable = False)
    product_id = parent('wms_products', nullable = True)
    unit_id = parent('wms_product_units', nullable = True)

    product = relationship('Product')
    unit = relationship('ProductUnit')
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
