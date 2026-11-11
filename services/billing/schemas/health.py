'''
    Health of the service's tables (ADMIN only).
'''
from datetime import datetime
from enum import Enum
from pydantic import BaseModel, Field


class TableState(str, Enum):
    '''
        The state of one table: there and readable, missing, or unreadable.
    '''
    ACTIVE = 'ACTIVE'
    MISSING = 'MISSING'
    UNREACHABLE = 'UNREACHABLE'


class TableHealth(BaseModel):
    '''
        One table the service uses, as its PostgreSQL database sees it: the
        rows counted when asked, the size with its indexes.
    '''
    name: str = Field(..., description = 'Table name.')
    status: TableState = Field(..., description = 'Table state.')
    item_count: int | None = Field(None, description = 'Number of rows.')
    size_bytes: int | None = Field(None, description = 'Size in bytes, with indexes.')


class TablesHealthResponse(BaseModel):
    '''
        Every table the service uses and whether all of them are active.
    '''
    service: str = Field(..., description = 'Service code.')
    healthy: bool = Field(..., description = 'True when every table is ACTIVE.')
    checked_at: datetime = Field(..., description = 'When the tables were read.')
    tables: list[TableHealth] = Field(..., description = 'One entry per table.')
