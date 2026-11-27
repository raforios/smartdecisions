'''
    WMS Models: the history of a warehouse's layout.

    Each save writes a version: who, when and why, each change, and the
    aisles, elements, doors and windows as they were. Like the facility plan's history, the
    copy is the model's redundancy on purpose: the history is what the
    layout was then. The copies name the live rows by id without a key: a
    removed element is gone from the live tables, never from its history.
'''
from sqlalchemy import Column, Integer, String, UniqueConstraint
from sqlalchemy.orm import relationship

from core.db_connection import Base
from models.wms_columns import created_stamp, enum_of, metres, parent, user
from models.wms_layout import OpeningColumns, PlacedColumns, capacity
from schemas.wms_layout import ItemAction, LayoutItem


class WarehouseLayoutVersion(Base):  # pylint: disable=too-few-public-methods
    '''
        One save of a warehouse's layout, numbered from 1 per warehouse.
    '''
    __tablename__ = 'wms_warehouse_layout_versions'
    __table_args__ = (UniqueConstraint('warehouse_id', 'number'),)

    id = Column(Integer, primary_key = True, index = True)
    warehouse_id = parent('wms_warehouses', cascade = True)
    number = Column(Integer, nullable = False)
    note = Column(String(200), nullable = True)
    created_by = user()
    created_at = created_stamp()

    changes = relationship('WarehouseLayoutChange', order_by = 'WarehouseLayoutChange.id',
                           cascade = 'all, delete-orphan')
    aisles = relationship('VersionAisle', order_by = 'VersionAisle.number',
                          cascade = 'all, delete-orphan')
    elements = relationship('VersionElement', order_by = 'VersionElement.id',
                            cascade = 'all, delete-orphan')
    openings = relationship('VersionOpening', order_by = 'VersionOpening.id',
                            cascade = 'all, delete-orphan')


class WarehouseLayoutChange(Base):  # pylint: disable=too-few-public-methods
    '''
        One change of a version: what it touched, what it did, and the code
        before and after.
    '''
    __tablename__ = 'wms_warehouse_layout_changes'

    id = Column(Integer, primary_key = True)
    version_id = parent('wms_warehouse_layout_versions', cascade = True)
    entity = Column(enum_of(LayoutItem), nullable = False)
    entity_id = Column(Integer, nullable = False)
    action = Column(enum_of(ItemAction), nullable = False)
    old_code = Column(String(40), nullable = True)
    new_code = Column(String(40), nullable = True)


class VersionAisle(PlacedColumns, Base):  # pylint: disable=too-few-public-methods
    '''
        An aisle as it was in a version.
    '''
    __tablename__ = 'wms_version_aisles'

    id = Column(Integer, primary_key = True)
    version_id = parent('wms_warehouse_layout_versions', cascade = True)
    aisle_id = Column(Integer, nullable = False)
    number = Column(Integer, nullable = False)
    name = Column(String(60), nullable = True)
    bay_m = metres()


class VersionElement(PlacedColumns, Base):  # pylint: disable=too-few-public-methods
    '''
        An element as it was in a version, with its code then.
    '''
    __tablename__ = 'wms_version_elements'

    id = Column(Integer, primary_key = True)
    version_id = parent('wms_warehouse_layout_versions', cascade = True)
    element_id = Column(Integer, nullable = False)
    element_type_id = parent('wms_element_types')
    aisle_id = Column(Integer, nullable = True)
    number = Column(Integer, nullable = False)
    code = Column(String(40), nullable = False)

    levels = relationship('VersionElementLevel', order_by = 'VersionElementLevel.level',
                          cascade = 'all, delete-orphan')


class VersionElementLevel(Base):  # pylint: disable=too-few-public-methods
    '''
        One level of an element as it was in a version.
    '''
    __tablename__ = 'wms_version_element_levels'

    id = Column(Integer, primary_key = True)
    version_element_id = parent('wms_version_elements', cascade = True)
    level = Column(Integer, nullable = False)
    height_m = metres()
    capacity_pallets = capacity()
    capacity_weight_kg = capacity()
    label_id = Column(String(36), nullable = False)


class VersionOpening(OpeningColumns, Base):  # pylint: disable=too-few-public-methods
    '''
        A door or window as it was in a version.
    '''
    __tablename__ = 'wms_version_openings'

    id = Column(Integer, primary_key = True)
    version_id = parent('wms_warehouse_layout_versions', cascade = True)
    opening_id = Column(Integer, nullable = False)
