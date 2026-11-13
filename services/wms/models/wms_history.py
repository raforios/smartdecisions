'''
    WMS Models: the history of the layout.

    Each save of a facility's plan writes a version: who, when and why, each
    change one by one, and the warehouses as they were. That copy is the one
    redundancy of the model, and on purpose: the history is what the plan
    was at that moment, which the live tables no longer say once a warehouse
    is reshaped or removed. It is never updated.
'''
from sqlalchemy import Column, Integer, String, UniqueConstraint
from sqlalchemy.orm import relationship

from core.db_connection import Base
from models.wms_columns import coordinate, created_stamp, enum_of, metres, parent, user
from schemas.wms import LayoutAction, LayoutEntity


class LayoutVersion(Base):  # pylint: disable=too-few-public-methods
    '''
        One save of a facility's plan, numbered from 1 per facility.
    '''
    __tablename__ = 'wms_layout_versions'
    __table_args__ = (UniqueConstraint('facility_id', 'number'),)

    id = Column(Integer, primary_key = True, index = True)
    facility_id = parent('wms_facilities')
    number = Column(Integer, nullable = False)
    note = Column(String(200), nullable = True)
    created_by = user()
    created_at = created_stamp()

    changes = relationship('LayoutChange', order_by = 'LayoutChange.id',
                           cascade = 'all, delete-orphan')
    warehouses = relationship('VersionWarehouse', order_by = 'VersionWarehouse.number',
                              cascade = 'all, delete-orphan')


class LayoutChange(Base):  # pylint: disable=too-few-public-methods
    '''
        One change of a version: what it touched, what it did, and the code
        before and after.
    '''
    __tablename__ = 'wms_layout_changes'

    id = Column(Integer, primary_key = True)
    version_id = parent('wms_layout_versions', cascade = True)
    entity = Column(enum_of(LayoutEntity), nullable = False)
    entity_id = Column(Integer, nullable = False)
    action = Column(enum_of(LayoutAction), nullable = False)
    old_code = Column(String(40), nullable = True)
    new_code = Column(String(40), nullable = True)


class VersionWarehouse(Base):  # pylint: disable=too-few-public-methods
    '''
        A warehouse as it was in a version.
    '''
    __tablename__ = 'wms_version_warehouses'
    __table_args__ = (UniqueConstraint('version_id', 'warehouse_id'),)

    id = Column(Integer, primary_key = True)
    version_id = parent('wms_layout_versions', cascade = True)
    warehouse_id = parent('wms_warehouses')
    number = Column(Integer, nullable = False)
    name = Column(String(120), nullable = False)
    height_m = metres()

    vertices = relationship('VersionWarehouseVertex', order_by = 'VersionWarehouseVertex.position',
                            cascade = 'all, delete-orphan')


class VersionWarehouseVertex(Base):  # pylint: disable=too-few-public-methods
    '''
        One vertex of a warehouse as it was in a version.
    '''
    __tablename__ = 'wms_version_warehouse_vertices'
    __table_args__ = (UniqueConstraint('version_warehouse_id', 'position'),)

    id = Column(Integer, primary_key = True)
    version_warehouse_id = parent('wms_version_warehouses', cascade = True)
    position = Column(Integer, nullable = False)
    lat = coordinate()
    lng = coordinate()
