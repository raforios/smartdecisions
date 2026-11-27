'''
    WMS Models: the inside of a warehouse.

    Its plan (where it starts and how it turns), the doors and windows on
    its walls, the kinds of element the client uses, the aisles, and the
    elements with their levels. Each level
    is a location: its code comes from where the element stands (computed,
    never stored) and its label id never changes, so a printed label keeps
    leading to the right place after a rack moves.
'''
from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Column,
    Integer,
    Numeric,
    String,
    UniqueConstraint
)
from sqlalchemy.orm import relationship

from core.db_connection import Base
from models.wms_columns import coordinate, created_stamp, degrees, enum_of, metres, parent, user
from schemas.wms_layout import OpeningKind


def capacity() -> Column:
    '''
        What a level holds (pallets or kilograms), when it is known.
    '''
    return Column(Numeric(10, 2), nullable = True)


class WarehousePlan(Base):  # pylint: disable=too-few-public-methods
    '''
        A warehouse's own plan, fixed the first time its layout is read: the
        corner it starts at and the angle of its x axis (its longest wall).
        Not derived on the fly from the walls on purpose: reshaping them must
        not move what stands inside.
    '''
    __tablename__ = 'wms_warehouse_plans'

    id = Column(Integer, primary_key = True)
    warehouse_id = parent('wms_warehouses', cascade = True)
    origin_lat = coordinate()
    origin_lng = coordinate()
    angle_deg = Column(Numeric(9, 6), nullable = False)

    __table_args__ = (UniqueConstraint('warehouse_id'),)


class ElementType(Base):  # pylint: disable=too-few-public-methods
    '''
        A kind of element a client uses. The client starts with the common
        ones and adds its own without touching the code.
    '''
    __tablename__ = 'wms_element_types'
    __table_args__ = (UniqueConstraint('client', 'code'), UniqueConstraint('client', 'code_letter'))

    id = Column(Integer, primary_key = True, index = True)
    client = Column(String(120), nullable = False, index = True)
    code = Column(String(20), nullable = False)
    name = Column(String(60), nullable = False)
    code_letter = Column(String(2), nullable = False)
    has_levels = Column(Boolean, nullable = False)
    color = Column(String(7), nullable = False)
    created_at = created_stamp()


class Coding(Base):  # pylint: disable=too-few-public-methods
    '''
        How a client codes its locations: the prefix of
        its aisles and of its levels and the separator between the parts. A
        client without a row codes with the starter coding.
    '''
    __tablename__ = 'wms_codings'

    id = Column(Integer, primary_key = True, index = True)
    client = Column(String(120), nullable = False, unique = True)
    aisle_prefix = Column(String(5), nullable = False)
    level_prefix = Column(String(5), nullable = False)
    separator = Column(String(1), nullable = False, default = '')
    updated_by = user()
    created_at = created_stamp()


class PlacedColumns:  # pylint: disable=too-few-public-methods
    '''
        Where an aisle or element stands on the plan, live or as it was in a
        version: its top-left corner and size before turning, and its turn.
    '''
    pos_x_m = metres()
    pos_y_m = metres()
    width_m = metres()
    length_m = metres()
    rotation_deg = degrees()


class Aisle(PlacedColumns, Base):  # pylint: disable=too-few-public-methods
    '''
        An aisle of a warehouse, on its plan: its number (P3 in the codes), a
        free name and the length of its modules, entered by the user (one
        side may be full and the other have gaps).
    '''
    __tablename__ = 'wms_aisles'
    __table_args__ = (UniqueConstraint('warehouse_id', 'number'),)

    id = Column(Integer, primary_key = True, index = True)
    warehouse_id = parent('wms_warehouses', cascade = True)
    number = Column(Integer, nullable = False)
    name = Column(String(60), nullable = True)
    bay_m = metres()


class Element(PlacedColumns, Base):  # pylint: disable=too-few-public-methods
    '''
        A rack, shelf, pallet or floor area, placed on the
        warehouse's plan, with the aisle it belongs to and its number there.
        Its height is the sum of its levels.
    '''
    __tablename__ = 'wms_elements'

    id = Column(Integer, primary_key = True, index = True)
    warehouse_id = parent('wms_warehouses', cascade = True)
    element_type_id = parent('wms_element_types')
    aisle_id = parent('wms_aisles', nullable = True)
    number = Column(Integer, nullable = False)
    created_by = user()
    created_at = created_stamp()

    element_type = relationship('ElementType')
    aisle = relationship('Aisle')
    levels = relationship('ElementLevel', order_by = 'ElementLevel.level',
                          cascade = 'all, delete-orphan')


class ElementLevel(Base):  # pylint: disable=too-few-public-methods
    '''
        One level of an element, numbered from 1 at the floor: a location.
        Its height is the one the user gave for that level.
    '''
    __tablename__ = 'wms_element_levels'
    __table_args__ = (UniqueConstraint('element_id', 'level'),
                      CheckConstraint('height_m > 0', name = 'ck_wms_level_height'))

    id = Column(Integer, primary_key = True)
    element_id = parent('wms_elements', cascade = True)
    level = Column(Integer, nullable = False)
    height_m = metres()
    capacity_pallets = capacity()
    capacity_weight_kg = capacity()
    label_id = Column(String(36), nullable = False, unique = True)


class OpeningColumns:  # pylint: disable=too-few-public-methods
    '''
        A door or window on a wall, live or as it was in a version: the wall
        from vertex n to the next, how far from vertex n it starts, and its
        measures; only a window has a sill. On the wall, not on the plan, so
        it keeps to its wall when the walls are reshaped.
    '''
    kind = Column(enum_of(OpeningKind), nullable = False)
    name = Column(String(60), nullable = True)
    wall = Column(Integer, nullable = False)
    offset_m = metres()
    width_m = metres()
    height_m = metres()
    sill_m = Column(Numeric(8, 2), nullable = True)


class Opening(OpeningColumns, Base):  # pylint: disable=too-few-public-methods
    '''
        A door or window of a warehouse.
    '''
    __tablename__ = 'wms_openings'
    __table_args__ = (CheckConstraint('wall >= 1', name = 'ck_wms_opening_wall'),
                      CheckConstraint('width_m > 0 AND height_m > 0',
                                      name = 'ck_wms_opening_size'))

    id = Column(Integer, primary_key = True, index = True)
    warehouse_id = parent('wms_warehouses', cascade = True)
