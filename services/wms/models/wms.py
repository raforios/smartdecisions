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
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    text
)
from sqlalchemy.orm import relationship

from core.db_connection import Base
from models.wms_columns import VenderColumns, coordinate, created_stamp, enum_of, metres, parent
from models.wms_columns import user
from schemas.wms import FacilityRole, ParameterType, WarehouseStatus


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



class ClientParameter(Base):  # pylint: disable=too-few-public-methods
    '''
        The value one client gives a parameter of wms_parameters, in place of
        the one every client shares: the portal's brand of a company that
        comes through VENDER, for instance.
    '''
    __tablename__ = 'wms_client_parameters'
    __table_args__ = (UniqueConstraint('client', 'code'),)

    id = Column(Integer, primary_key = True, index = True)
    client = Column(String(120), nullable = False, index = True)
    code = Column(String(120), ForeignKey('wms_parameters.code'), nullable = False)
    value = Column(Text, nullable = False)
    created_at = created_stamp()


class ClientSubdomain(Base):  # pylint: disable=too-few-public-methods
    '''
        The subdomain of the portal a company is reached by, for a company
        that has its own: its users enter only through it, and through it
        nobody else enters. One subdomain per company and one company per
        subdomain. A company with its own database names it here; this
        registry lives in the shared database (`core/db_connection.py`).
    '''
    __tablename__ = 'wms_client_subdomains'

    id = Column(Integer, primary_key = True)
    client = Column(String(120), nullable = False, unique = True)
    subdomain = Column(String(63), nullable = False, unique = True)
    database_name = Column(String(63), nullable = True, unique = True)
    created_by = user()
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
        code is the client's own, unique among the
        warehouses that stand: a deleted one keeps its row (inactive) for the
        plan's history, which holds its own copy of the code, and its code is
        free again. While it is being built it can be deleted with everything
        inside; once in use, it cannot. At most one standing warehouse is
        each of VENDER's.
    '''
    __tablename__ = 'wms_warehouses'
    __table_args__ = (Index('uq_wms_warehouses_active_code', 'facility_id', 'code',
                            unique = True, postgresql_where = text('is_active'),
                            sqlite_where = text('is_active')),
                      Index('uq_wms_warehouses_active_vender', 'vender_warehouse_id',
                            unique = True, postgresql_where = text('is_active'),
                            sqlite_where = text('is_active')),
                      CheckConstraint('height_m > 0', name = 'ck_wms_warehouse_height'))

    id = Column(Integer, primary_key = True, index = True)
    facility_id = parent('wms_facilities')
    code = Column(String(10), nullable = False)
    name = Column(String(120), nullable = False)
    # VENDER's warehouse this one is: its code is what
    # receipts and orders name; ours stays for the layout and the labels.
    vender_warehouse_id = parent('wms_vender_warehouses', nullable = True)
    height_m = metres()
    is_active = Column(Boolean, nullable = False, default = True)
    status = Column(enum_of(WarehouseStatus), nullable = False, default = WarehouseStatus.BUILDING,
                    server_default = WarehouseStatus.BUILDING.value)
    created_by = user()
    created_at = created_stamp()
    updated_by = user()
    updated_at = Column(DateTime(timezone = True), nullable = True)

    facility = relationship('Facility', back_populates = 'warehouses')
    vender_warehouse = relationship('VenderWarehouse')
    vertices = relationship('WarehouseVertex', order_by = 'WarehouseVertex.position',
                            cascade = 'all, delete-orphan')


class VenderWarehouse(VenderColumns, Base):  # pylint: disable=too-few-public-methods
    '''
        A warehouse as VENDER keeps it (the contract with VENDER): its id
        in VENDER, the code receipts and orders name, its description, its
        point when given, and whether what it holds is for sale. Only a
        reference: a warehouse of the layout is matched to it.
    '''
    __tablename__ = 'wms_vender_warehouses'
    __table_args__ = (UniqueConstraint('client', 'vender_id'), UniqueConstraint('client', 'code'))

    description = Column(String(120), nullable = False)
    lat = Column(Numeric(10, 7), nullable = True)
    lng = Column(Numeric(10, 7), nullable = True)
    # False: prizes, exchanges, expired… no order is served from it.
    sale = Column(Boolean, nullable = False)
    created_at = created_stamp()
    updated_at = Column(DateTime(timezone = True), nullable = True)


class FacilityMember(Base):  # pylint: disable=too-few-public-methods
    '''
        Who works in a facility and as what: its person in charge, who also designs its layout, or
        an operator. A user works in one facility at a time; leaving it keeps
        the row, inactive. The company's managers need no row: they see all.
    '''
    __tablename__ = 'wms_facility_members'
    __table_args__ = (Index('uq_wms_facility_members_active_user', 'client', 'user_email',
                            unique = True, postgresql_where = text('active'),
                            sqlite_where = text('active')),)

    facility_id = Column(Integer, ForeignKey('wms_facilities.id', ondelete = 'CASCADE'),
                         primary_key = True)
    user_email = Column(String(120), primary_key = True)
    # Repeats the facility's client on purpose: the rule «one facility per
    # user» holds within each company, and an index cannot reach the facility.
    # A company's rows never block nor reveal another's users.
    client = Column(String(120), nullable = False)
    role = Column(enum_of(FacilityRole), nullable = False)
    active = Column(Boolean, nullable = False, default = True)
    created_by = user()
    created_at = created_stamp()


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
