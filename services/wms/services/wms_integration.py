'''
    The record of what VENDER sends, so the client sees its integration at
    work: each message with how many of its items entered, those set aside
    with their reason, and the code of one refused whole.

    A message that enters is recorded in its own transaction, with what it
    did. One refused whole would roll its transaction back with its record,
    so the refusal is the one case a service ends the transaction itself:
    what the refused operation did is rolled back, the record is committed
    alone, and the refusal goes on to VENDER. It uses the operation's own
    session: the Lambda's pool holds a single connection, and a second
    session would wait for it. A message the API cannot even read (a field missing or of the
    wrong type) never reaches the service and is not recorded.
'''
from collections.abc import Callable
from datetime import date, datetime, time, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from core.db_connection import TIMEZONE
from core.exceptions import (
    InvalidInputError,
    RegisterAlreadyExistsError,
    RegisterNotFoundError,
    ResourceNotFoundError
)
from core.logger_config import custom_logger as logger
from models.wms_integration import IntegrationMessage, MessageIssue
from schemas.wms_inbound import CatalogAccepted, InboundAccepted, LineRejected, MastersAccepted
from schemas.wms_integration import MessageFrom, MessageOut, MessagesResponse
from schemas.wms_outbound import OutboundAccepted

type Accepted = MastersAccepted | CatalogAccepted | InboundAccepted | OutboundAccepted

# What refuses a message whole: its detail is the code of the reason.
_REFUSALS = (InvalidInputError, RegisterAlreadyExistsError, RegisterNotFoundError,
             ResourceNotFoundError)


def _record(
    sender: MessageFrom,
    result: Accepted | None
) -> IntegrationMessage:
    '''
        The record of a message, from what the service answered.

        Args:
            sender (MessageFrom): The client, who sent it, its kind and channel.
            result (Accepted | None): What it did; None when it was refused.

        Returns:
            IntegrationMessage: The row, not yet added.
    '''
    message = IntegrationMessage(client = sender.client, kind = sender.kind,
                                 channel = sender.channel, received_by = sender.user,
                                 accepted = 0)
    rejected: list[LineRejected] = []
    if isinstance(result, (MastersAccepted, CatalogAccepted)):
        message.accepted = result.created + result.updated
        rejected = result.rejected
    if isinstance(result, CatalogAccepted):
        message.withdrawn = result.withdrawn
    if isinstance(result, (InboundAccepted, OutboundAccepted)):
        message.accepted = result.lines_received
        rejected = result.lines_rejected
        document = result.request_id if isinstance(result, InboundAccepted) else result.order_id
        message.document_id = int(document) if document else None
    message.issues = [MessageIssue(line_number = one.line_number, code = one.code[:60],
                                   reason = one.reason) for one in rejected]
    return message


def take_message[T: Accepted](
    db: Session,
    sender: MessageFrom,
    receive: Callable[[], T]
) -> T:
    '''
        Runs the service that takes a message and records what it did; a
        refusal is committed alone, after rolling back what the refused
        operation did, and goes on to VENDER.

        Args:
            db (Session): The operation's session.
            sender (MessageFrom): The client, who sent it, its kind and channel.
            receive (Callable[[], T]): The service, ready to take the message.

        Returns:
            T: What the service answered, unchanged.
    '''
    try:
        result = receive()
    except _REFUSALS as refusal:
        refused = _record(sender, None)
        refused.refused = str(refusal.detail)[:60]
        db.rollback()
        db.add(refused)
        db.commit()
        raise
    db.add(_record(sender, result))
    db.flush()
    return result


def list_messages(
    db: Session,
    client: str,
    day: date | None
) -> MessagesResponse:
    '''
        The messages the client received on a day, in the service's zone.

        Args:
            db (Session): The database session.
            client (str): The company the token names.
            day (date | None): The day; today when not given.

        Returns:
            MessagesResponse: Each message, the latest first.
    '''
    day = day or datetime.now(TIMEZONE).date()
    start = datetime.combine(day, time.min, tzinfo = TIMEZONE)
    rows = db.scalars(select(IntegrationMessage).where(
        IntegrationMessage.client == client, IntegrationMessage.received_at >= start,
        IntegrationMessage.received_at < start + timedelta(days = 1)
    ).order_by(IntegrationMessage.id.desc())).all()
    message = f'{client} read {len(rows)} integration message(s) of {day}.'
    logger.info(message)
    return MessagesResponse(day = day, items = [MessageOut(
        message_id = row.id, kind = row.kind, channel = row.channel,
        received_by = row.received_by or '', received_at = row.received_at,
        accepted = row.accepted, withdrawn = row.withdrawn, document_id = row.document_id,
        refused = row.refused,
        rejected = [LineRejected(line_number = one.line_number, code = one.code,
                                 reason = one.reason) for one in row.issues]
    ) for row in rows])
