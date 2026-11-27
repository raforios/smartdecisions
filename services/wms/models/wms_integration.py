'''
    WMS Models: the record of what VENDER sends. Each message is kept with
    what entered and, one row each, the items set aside with their reason;
    the message itself is not stored. A resend that could not be applied
    is kept apart, with its differences: an inconsistency to settle.
'''
from sqlalchemy import CheckConstraint, Column, Integer, Numeric, String
from sqlalchemy.orm import relationship

from core.db_connection import Base
from models.wms_columns import created_stamp, enum_of, parent, user
from schemas.wms_inbound import InboundError
from schemas.wms_integration import MessageChannel, MessageKind


class IntegrationMessage(Base):  # pylint: disable=too-few-public-methods
    '''
        A message received: its kind, how it came, who sent it, how many of
        its items entered and, for a catalog, how many products it withdrew.
        `document_id` is the receipt or order it created, without a key: a
        receipt or order deleted with its warehouse leaves the record.
        `refused` is why a receipt or an order was refused whole.
    '''
    __tablename__ = 'wms_integration_messages'

    id = Column(Integer, primary_key = True)
    client = Column(String(120), nullable = False, index = True)
    kind = Column(enum_of(MessageKind), nullable = False)
    channel = Column(enum_of(MessageChannel), nullable = False)
    received_by = user()
    received_at = created_stamp()
    accepted = Column(Integer, nullable = False)
    withdrawn = Column(Integer, nullable = True)
    document_id = Column(Integer, nullable = True)
    refused = Column(enum_of(InboundError), nullable = True)

    issues = relationship('MessageIssue', order_by = 'MessageIssue.line_number',
                          cascade = 'all, delete-orphan')


class MessageIssue(Base):  # pylint: disable=too-few-public-methods
    '''
        An item of a message that was set aside: its place in the message,
        its SKU or code as it came, and why.
    '''
    __tablename__ = 'wms_integration_issues'

    id = Column(Integer, primary_key = True)
    message_id = parent('wms_integration_messages', cascade = True)
    line_number = Column(Integer, nullable = False)
    code = Column(String(60), nullable = False)
    reason = Column(enum_of(InboundError), nullable = False)


class Discrepancy(Base):  # pylint: disable=too-few-public-methods
    '''
        An inconsistency: a resend of a receipt or an order with other
        quantities that the WMS did not apply, why, and who sent it. An
        order was already taken out (RESENT_WITH_DIFFERENCES); a receipt
        lowered below what is left of it (STOCK_ALREADY_TAKEN). What VENDER
        took out of more comes back; what it took out of less is settled
        with a document made in the WMS.
    '''
    __tablename__ = 'wms_discrepancies'
    __table_args__ = (CheckConstraint('(inbound_request_id IS NULL) <> (outbound_order_id IS NULL)',
                                      name = 'ck_wms_discrepancy_document'),)

    id = Column(Integer, primary_key = True)
    client = Column(String(120), nullable = False, index = True)
    inbound_request_id = parent('wms_inbound_requests', cascade = True, nullable = True)
    outbound_order_id = parent('wms_outbound_orders', cascade = True, nullable = True)
    reason = Column(enum_of(InboundError), nullable = False)
    received_by = user()
    received_at = created_stamp()

    lines = relationship('DiscrepancyLine', order_by = 'DiscrepancyLine.id',
                         cascade = 'all, delete-orphan')


class DiscrepancyLine(Base):  # pylint: disable=too-few-public-methods
    '''
        A product and lot of an inconsistency, in units: what the document
        had and what the resend brought. The lot is its code, as VENDER
        names it: an order's lot may not be in stock.
    '''
    __tablename__ = 'wms_discrepancy_lines'

    id = Column(Integer, primary_key = True)
    discrepancy_id = parent('wms_discrepancies', cascade = True)
    product_id = parent('wms_products')
    lot_code = Column(String(60), nullable = True)
    quantity_recorded = Column(Numeric(14, 3), nullable = False)
    quantity_sent = Column(Numeric(14, 3), nullable = False)

    product = relationship('Product')
