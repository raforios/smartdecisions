'''
    WMS Models: the record of what VENDER sends. Each message is kept with
    what entered and, one row each, the items set aside with their reason;
    the message itself is not stored.
'''
from sqlalchemy import Column, Integer, String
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
