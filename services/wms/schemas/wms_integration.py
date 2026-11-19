'''
    WMS Schemas: the record of what VENDER sends — each message, what entered
    and what was set aside, or why it was refused whole — as the client
    reads it to follow its integration.
'''
from datetime import date, datetime
from enum import Enum

from pydantic import BaseModel, ConfigDict, Field

from schemas.wms_inbound import InboundError, LineRejected


class MessageKind(str, Enum):
    '''
        What a message brings: suppliers, warehouses, the catalog, a receipt
        (the contract's INGRESO) or an order (its SALIDA).
    '''
    SUPPLIER = 'SUPPLIER'
    WAREHOUSE = 'WAREHOUSE'
    CATALOG = 'CATALOG'
    RECEIPT = 'RECEIPT'
    ORDER = 'ORDER'


class MessageChannel(str, Enum):
    '''
        How it came: by the API or in the template uploaded through FILES.
    '''
    API = 'API'
    FILE = 'FILE'


class MessageFrom(BaseModel):
    '''
        Whose message it is: the company, VENDER's user that sent it, what it
        brings and how it came.
    '''
    model_config = ConfigDict(frozen = True)

    client: str
    user: str
    kind: MessageKind
    channel: MessageChannel = MessageChannel.API


class MessageOut(BaseModel):
    '''
        A message received: when, from whom, how many of its items entered,
        and those set aside with their reason; `refused` is why a receipt or
        an order was refused whole.
    '''
    message_id: int
    kind: MessageKind
    channel: MessageChannel
    received_by: str
    received_at: datetime
    accepted: int
    withdrawn: int | None = Field(..., description = 'Products the catalog no longer had.')
    document_id: int | None = Field(..., description = 'The receipt or order it created.')
    refused: InboundError | None
    rejected: list[LineRejected]


class MessagesResponse(BaseModel):
    '''
        The messages of a day, the latest first.
    '''
    day: date
    items: list[MessageOut]
