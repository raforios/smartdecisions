'''
    WMS Models: the service's tables on its own PostgreSQL database.

    Every table carries the `wms_` prefix and every state is a native
    PostgreSQL ENUM (CLAUDE.md §4). The tables are created by SQLAlchemy when
    the service starts; the only SQL applied by hand is the parameters INSERT.
'''
from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Column,
    DateTime,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    text
)
from sqlalchemy.orm import relationship

from core.db_connection import Base
from models.wms_columns import coordinate, created_stamp, enum_of, metres, parent, user
from schemas.wms import ParameterType, WarehouseStatus


class Parameter(Base):  # pylint: disable=too-few-public-methods
    '''
        One of the WMS's business values (docs/parametros.md), the same for
        every client. It belongs to the service, not to a client: it has no
        relation on purpose.
    '''
    __tablename__ = 'wms_parameters'

    id = Column(Integer, primary_key = True, index = True)
    code = Column(String(120), nullable = False, unique = True)
    value_type = Column(enum_of(ParameterType), nullable = False)
    value = Column(Text, nullable = False)
    description = Column(Text, nullable = True)
    created_at = created_stamp()


class Facility(Base):  # pylint: disable=too-few-public-methods
    '''
        A client's site: its data, where it is, and its ground outlined by
        its vertices. The client is the company the token names. Its
        surface and sides are measured from the vertices, never stored.
    '''
    __tablename__ = 'wms_facilities'
    __table_args__ = (UniqueConstraint('client', 'code'),)

    id = Column(Integer, primary_key = True, index = True)
    client = Column(String(120), nullable = False, index = True)
    code = Column(String(40), nullable = False)
    name = Column(String(120), nullable = False)
    city = Column(String(80), nullable = False)
    address = Column(String(200), nullable = True)
    phone = Column(String(40), nullable = True)
    email = Column(String(120), nullable = True)
    lat = coordinate()
    lng = coordinate()
    created_by = user()
    created_at = created_stamp()
    updated_by = user()
    updated_at = Column(DateTime(timezone = True), nullable = True)

    vertices = relationship('FacilityVertex', order_by = 'FacilityVertex.position',
                            cascade = 'all, delete-orphan')
    warehouses = relationship('Warehouse', back_populates = 'facility')


class FacilityVertex(Base):  # pylint: disable=too-few-public-methods
    '''
        One vertex of a facility's ground, in drawing order from 1.
    '''
    __tablename__ = 'wms_facility_vertices'
    __table_args__ = (UniqueConstraint('facility_id', 'position'),
                      CheckConstraint('position >= 1', name = 'ck_wms_facility_vertex_position'))

    id = Column(Integer, primary_key = True)
    facility_id = parent('wms_facilities', cascade = True)
    position = Column(Integer, nullable = False)
    lat = coordinate()
    lng = coordinate()


class Warehouse(Base):  # pylint: disable=too-few-public-methods
    '''
        A warehouse inside its facility's ground, outlined by its walls. Its
        code is the client's own (Rafael, 14-nov-2026), unique among the
        warehouses that stand: a deleted one keeps its row (inactive) for the
        plan's history, which holds its own copy of the code, and its code is
        free again. While it is being built it can be deleted with everything
        inside; once in use, it cannot.
    '''
    __tablename__ = 'wms_warehouses'
    __table_args__ = (Index('uq_wms_warehouses_active_code', 'facility_id', 'code',
                            unique = True, postgresql_where = text('is_active'),
                            sqlite_where = text('is_active')),
                      CheckConstraint('height_m > 0', name = 'ck_wms_warehouse_height'))

    id = Column(Integer, primary_key = True, index = True)
    facility_id = parent('wms_facilities')
    code = Column(String(10), nullable = False)
    name = Column(String(120), nullable = False)
    height_m = metres()
    is_active = Column(Boolean, nullable = False, default = True)
    status = Column(enum_of(WarehouseStatus), nullable = False, default = WarehouseStatus.BUILDING,
                    server_default = WarehouseStatus.BUILDING.value)
    created_by = user()
    created_at = created_stamp()
    updated_by = user()
    updated_at = Column(DateTime(timezone = True), nullable = True)

    facility = relationship('Facility', back_populates = 'warehouses')
    vertices = relationship('WarehouseVertex', order_by = 'WarehouseVertex.position',
                            cascade = 'all, delete-orphan')


class WarehouseVertex(Base):  # pylint: disable=too-few-public-methods
    '''
        One vertex of a warehouse's walls, in drawing order from 1.
    '''
    __tablename__ = 'wms_warehouse_vertices'
    __table_args__ = (UniqueConstraint('warehouse_id', 'position'),
                      CheckConstraint('position >= 1', name = 'ck_wms_warehouse_vertex_position'))

    id = Column(Integer, primary_key = True)
    warehouse_id = parent('wms_warehouses', cascade = True)
    position = Column(Integer, nullable = False)
    lat = coordinate()
    lng = coordinate()


# The complements register their tables on import: every table of the model
# exists once this module is loaded, whichever of them a caller imports.
# pylint: disable=wrong-import-position,cyclic-import,unused-import,ungrouped-imports
from models import wms_history, wms_inbound, wms_layout, wms_layout_history, wms_outbound
from models import wms_stock
# pylint: enable=wrong-import-position,cyclic-import,unused-import,ungrouped-imports

MODEL_TABLES = [table for table in Base.metadata.sorted_tables
                if table.name.startswith('wms_')]
