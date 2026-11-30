'''
    WMS Models: the movements of products between locations — the kárdex.

    Stock is not kept as a number anywhere: what a location holds is what
    moved into it minus what moved out. Every movement is immutable and says
    who did it and what it came from. A facility's vehicles say how many
    trips a move takes.
'''
from sqlalchemy import Boolean, CheckConstraint, Column, DateTime, Integer, Numeric, String
from sqlalchemy.orm import relationship

from core.db_connection import Base
from models.wms_columns import created_stamp, enum_of, parent, user
from schemas.wms_stock import MovementKind


class Movement(Base):  # pylint: disable=too-few-public-methods
    '''
        A quantity of a product and lot, in its base unit, from a location,
        to a location, or both. A placement only has a destination; a pick
        only an origin.
    '''
    __tablename__ = 'wms_movements'
    __table_args__ = (
        CheckConstraint('quantity > 0', name = 'ck_wms_movement_quantity'),
        CheckConstraint('from_level_id IS NOT NULL OR to_level_id IS NOT NULL',
                        name = 'ck_wms_movement_somewhere'),
    )

    id = Column(Integer, primary_key = True, index = True)
    client = Column(String(120), nullable = False, index = True)
    kind = Column(enum_of(MovementKind), nullable = False)
    product_id = parent('wms_products')
    lot_id = parent('wms_lots', nullable = True)
    from_level_id = parent('wms_element_levels', nullable = True)
    to_level_id = parent('wms_element_levels', nullable = True)
    quantity = Column(Numeric(14, 3), nullable = False)
    inbound_line_id = parent('wms_inbound_lines', nullable = True)
    reservation_id = parent('wms_outbound_reservations', nullable = True)
    # What the walk registered by mistake is taken back by an ADJUST out of
    # the same location that names it: the kárdex keeps both.
    reverses_id = parent('wms_movements', nullable = True)
    created_by = user()
    created_at = created_stamp()

    product = relationship('Product')
    lot = relationship('Lot')


class ArchivedMovement(Base):  # pylint: disable=too-few-public-methods
    '''
        A movement of a warehouse that went back to being built: its kárdex
        stays though its racks change or go. The locations are copied as
        their codes, the only thing left of them; the product and lot stay
        keys, they are never deleted.
    '''
    __tablename__ = 'wms_archived_movements'

    id = Column(Integer, primary_key = True, index = True)
    warehouse_id = parent('wms_warehouses', cascade = True)
    kind = Column(enum_of(MovementKind), nullable = False)
    product_id = parent('wms_products')
    lot_id = parent('wms_lots', nullable = True)
    from_code = Column(String(60), nullable = True)
    to_code = Column(String(60), nullable = True)
    quantity = Column(Numeric(14, 3), nullable = False)
    created_by = user()
    moved_at = Column(DateTime(timezone = True), nullable = False)
    archived_by = user()
    archived_at = created_stamp()

    product = relationship('Product')
    lot = relationship('Lot')


class Vehicle(Base):  # pylint: disable=too-few-public-methods
    '''
        A forklift or similar vehicle of a facility, with how much it carries
        by weight (it replaces the pivot area, and a move made with it says how
        many trips it takes). Taken out of use, the row stays, inactive.
    '''
    __tablename__ = 'wms_vehicles'
    __table_args__ = (CheckConstraint('capacity_kg > 0', name = 'ck_wms_vehicle_capacity'),)

    id = Column(Integer, primary_key = True, index = True)
    facility_id = parent('wms_facilities', cascade = True)
    name = Column(String(60), nullable = False)
    capacity_kg = Column(Numeric(10, 3), nullable = False)
    active = Column(Boolean, nullable = False, default = True)
    created_by = user()
    created_at = created_stamp()
