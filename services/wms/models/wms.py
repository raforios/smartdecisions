'''
    WMS Models: the service's tables on its own PostgreSQL database.

    Every table carries the `wms_` prefix and every state is a native
    PostgreSQL ENUM (CLAUDE.md §4). The tables are created by SQLAlchemy when
    the service starts; the only SQL applied by hand is the parameters INSERT.
'''
import re
from enum import Enum as PyEnum

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Column,
    DateTime,
    Enum,
    ForeignKey,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    func
)
from sqlalchemy.orm import relationship

from core.db_connection import Base
from core.utils import get_current_time_gmt
from schemas.wms import ParameterType


def enum_of(kind: type[PyEnum]) -> Enum:
    '''
        A state of one of the schemas' enums, as a PostgreSQL ENUM type
        named `wms_<enum>`: one type per enum, shared by every table that
        uses it.

        Args:
            kind (type[PyEnum]): The enum.

        Returns:
            Enum: The column type.
    '''
    snake = re.sub(r'(?<!^)(?=[A-Z])', '_', kind.__name__).lower()
    return Enum(kind, name = f'wms_{snake}')


def created_stamp() -> Column:
    '''
        When the row was written, in the target timezone; the database's own
        clock when a row comes from SQL applied by hand (the parameters seed).
    '''
    return Column(DateTime(timezone = True), nullable = False, default = get_current_time_gmt,
                  server_default = func.now())


def parent(
    table: str,
    cascade: bool = False,
    nullable: bool = False
) -> Column:
    '''
        The key to a row of another table of the service, indexed.

        Args:
            table (str): The parent table.
            cascade (bool): Whether the row goes when its parent goes.
            nullable (bool): Whether the row may have no parent.
    '''
    return Column(Integer, ForeignKey(f'{table}.id', ondelete = 'CASCADE' if cascade else None),
                  nullable = nullable, index = True)


def user() -> Column:
    '''
        Who did it: the e-mail of the AUTH user, never a user of the WMS.
    '''
    return Column(String(120), nullable = True)


def coordinate() -> Column:
    '''
        A latitude or a longitude: seven decimals are about a centimetre.
    '''
    return Column(Numeric(10, 7), nullable = False)


def metres() -> Column:
    '''
        A length to two decimals: metres on the plans (to the centimetre),
        centimetres on a presentation; the column's name says which.
    '''
    return Column(Numeric(8, 2), nullable = False)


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
        code is `A` and its number, which never repeats within the facility:
        a removed warehouse keeps its row (inactive) so the history and old
        labels still name it.
    '''
    __tablename__ = 'wms_warehouses'
    __table_args__ = (UniqueConstraint('facility_id', 'number'),
                      CheckConstraint('height_m > 0', name = 'ck_wms_warehouse_height'))

    id = Column(Integer, primary_key = True, index = True)
    facility_id = parent('wms_facilities')
    number = Column(Integer, nullable = False)
    name = Column(String(120), nullable = False)
    height_m = metres()
    is_active = Column(Boolean, nullable = False, default = True)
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
# pylint: disable=wrong-import-position,cyclic-import,unused-import
from models import wms_history, wms_inbound, wms_layout, wms_layout_history
# pylint: enable=wrong-import-position,cyclic-import,unused-import

MODEL_TABLES = [table for table in Base.metadata.sorted_tables
                if table.name.startswith('wms_')]
