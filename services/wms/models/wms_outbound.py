'''
    WMS Models: the dispatch orders VENDER sends, their lines and what was
    taken out for each line from which location: the guide.

    An order is of one supplier and from one of VENDER's warehouses. A line
    keeps the lot as VENDER asked for it: the lot may not be in stock, and
    what was taken out of another lot is said apart. The customer, route, truck and
    delivery date are kept when they come, though nothing uses them for now.
'''
from sqlalchemy import CheckConstraint, Column, Date, DateTime, Integer, Numeric, String
from sqlalchemy import UniqueConstraint
from sqlalchemy.orm import relationship

from core.db_connection import Base
from models.wms_columns import DocumentColumns, created_stamp, enum_of, parent, user
from schemas.wms_outbound import OutboundStatus


class OutboundOrder(DocumentColumns, Base):  # pylint: disable=too-few-public-methods
    '''
        A dispatch order from VENDER, of a supplier from a warehouse. It is
        taken out as it arrives, so a resend of its id is never applied.
    '''
    __tablename__ = 'wms_outbound_orders'
    __table_args__ = (UniqueConstraint('client', 'vender_id'),)

    delivery_date = Column(Date, nullable = True)
    customer_code = Column(String(40), nullable = True)
    customer_name = Column(String(120), nullable = True)
    route_code = Column(String(40), nullable = True)
    truck_code = Column(String(40), nullable = True)
    status = Column(enum_of(OutboundStatus), nullable = False, default = OutboundStatus.RECEIVED)
    received_by = user()
    received_at = created_stamp()
    completed_at = Column(DateTime(timezone = True), nullable = True)

    vender_warehouse = relationship('VenderWarehouse')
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
        What was taken out for a line from a location, in base units: one
        step of the guide the warehouse follows. The movement that took it
        out points to it. While a warehouse's initial load is walked, what
        is not found yet is taken out of its «to place», with no location:
        the line of the initial load it came from instead, and no movement.
    '''
    __tablename__ = 'wms_outbound_reservations'
    __table_args__ = (CheckConstraint('quantity > 0', name = 'ck_wms_reservation_quantity'),
                      CheckConstraint('(level_id IS NULL) <> (source_line_id IS NULL)',
                                      name = 'ck_wms_reservation_source'))

    id = Column(Integer, primary_key = True)
    line_id = parent('wms_outbound_lines', cascade = True)
    level_id = parent('wms_element_levels', nullable = True)
    source_line_id = parent('wms_inbound_lines', nullable = True)
    lot_id = parent('wms_lots', nullable = True)
    quantity = Column(Numeric(14, 3), nullable = False)

    lot = relationship('Lot')
