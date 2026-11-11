'''
    Billing Models: what the SIAT keeps per shop and per point of sale — the
    catalogues it synchronises, the contingencies, the packages of offline
    invoices and the CAFC of paper invoices.

    A package and a manual contingency do not list their sales: their
    invoices point to them. The numbers used of a CAFC come from the invoices
    of its manual contingencies.
'''
from sqlalchemy import Column, DateTime, Index, Integer, String, UniqueConstraint
from sqlalchemy.orm import relationship

from core.db_connection import Base
from models.billing_columns import created_stamp, enum_of, parent, user
from schemas.billing_manual import ManualContingencyStatus
from schemas.billing_siat import PackageState, SiatCatalog, SignificantEvent


class SyncedCatalog(Base):  # pylint: disable=too-few-public-methods
    '''
        A SIN catalogue as last synchronised for the shop.
    '''
    __tablename__ = 'billing_siat_catalogs'
    __table_args__ = (UniqueConstraint('shop_id', 'catalog'),)

    id = Column(Integer, primary_key = True, index = True)
    shop_id = parent('billing_shops')
    catalog = Column(enum_of(SiatCatalog), nullable = False)
    synced_at = Column(DateTime(timezone = True), nullable = False)
    created_at = created_stamp()

    entries = relationship('SyncedCatalogEntry', back_populates = 'catalog',
                           cascade = 'all, delete-orphan')


class SyncedCatalogEntry(Base):  # pylint: disable=too-few-public-methods
    '''
        One entry of a synchronised catalogue, as the SIN sent it.
    '''
    __tablename__ = 'billing_siat_catalog_entries'
    # Not unique: the legends catalogue has many entries without a code, told
    # apart by their activity and their text.
    __table_args__ = (Index('ix_billing_siat_catalog_entries_code', 'catalog_id', 'code'),)

    id = Column(Integer, primary_key = True, index = True)
    catalog_id = parent('billing_siat_catalogs', cascade = True)
    code = Column(String(40), nullable = False)
    description = Column(String(500), nullable = False)
    activity_code = Column(String(20), nullable = True)
    created_at = created_stamp()

    catalog = relationship('SyncedCatalog', back_populates = 'entries')


class Contingency(Base):  # pylint: disable=too-few-public-methods
    '''
        A point of sale invoicing offline, with the CUFD it entered with.
        Open while `ended_at` is empty.
    '''
    __tablename__ = 'billing_contingencies'

    id = Column(Integer, primary_key = True, index = True)
    point_of_sale_id = parent('billing_points_of_sale')
    cufd_id = parent('billing_cufds')
    event = Column(enum_of(SignificantEvent), nullable = False)
    started_at = Column(DateTime(timezone = True), nullable = False)
    last_check_at = Column(DateTime(timezone = True), nullable = False)
    ended_at = Column(DateTime(timezone = True), nullable = True)
    # Kept as soon as the SIN gives it: a sending cut halfway must not
    # register the same event twice.
    event_reception_code = Column(Integer, nullable = True)
    created_at = created_stamp()

    cufd = relationship('Cufd')
    uncertain_cufs = relationship('ContingencyUncertainCuf', back_populates = 'contingency',
                                  cascade = 'all, delete-orphan')


class ContingencyUncertainCuf(Base):  # pylint: disable=too-few-public-methods
    '''
        An invoice cut off with no answer: the SIN may have registered it.
        It is settled when the SIN answers again.
    '''
    __tablename__ = 'billing_contingency_uncertain_cufs'

    id = Column(Integer, primary_key = True, index = True)
    contingency_id = parent('billing_contingencies', cascade = True)
    cuf = Column(String(120), nullable = False)
    created_at = created_stamp()

    contingency = relationship('Contingency', back_populates = 'uncertain_cufs')


class SiatPackage(Base):  # pylint: disable=too-few-public-methods
    '''
        A package of offline invoices sent by a point of sale.
    '''
    __tablename__ = 'billing_siat_packages'

    id = Column(Integer, primary_key = True, index = True)
    point_of_sale_id = parent('billing_points_of_sale')
    reception_code = Column(String(60), nullable = False, unique = True)
    state = Column(enum_of(PackageState), nullable = False, default = PackageState.PENDING)
    created_at = created_stamp()

    invoices = relationship('Invoice', back_populates = 'package')


class Cafc(Base):  # pylint: disable=too-few-public-methods
    '''
        A CAFC the SIN gave the shop for paper invoices, with its range.
    '''
    __tablename__ = 'billing_cafcs'
    __table_args__ = (UniqueConstraint('shop_id', 'code'),)

    id = Column(Integer, primary_key = True, index = True)
    shop_id = parent('billing_shops')
    code = Column(String(60), nullable = False)
    first_number = Column(Integer, nullable = False)
    last_number = Column(Integer, nullable = False)
    created_at = created_stamp()

    manual_contingencies = relationship('ManualContingency', back_populates = 'cafc')


class ManualContingency(Base):  # pylint: disable=too-few-public-methods
    '''
        Paper invoices issued under a CAFC while the system was down, with
        the CUFD in force when it began. Its invoices point to it.
    '''
    __tablename__ = 'billing_manual_contingencies'

    id = Column(Integer, primary_key = True, index = True)
    cafc_id = parent('billing_cafcs')
    cufd_id = parent('billing_cufds')
    event = Column(enum_of(SignificantEvent), nullable = False)
    started_at = Column(DateTime(timezone = True), nullable = False)
    ended_at = Column(DateTime(timezone = True), nullable = False)
    status = Column(enum_of(ManualContingencyStatus), nullable = False,
                    default = ManualContingencyStatus.OPEN)
    event_reception_code = Column(Integer, nullable = True)
    created_by = user()
    created_at = created_stamp()

    cafc = relationship('Cafc', back_populates = 'manual_contingencies')
    cufd = relationship('Cufd')
    invoices = relationship('Invoice', back_populates = 'manual_contingency')
