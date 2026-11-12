'''
    WMS Models: the service's tables on its own PostgreSQL database.

    Every table carries the `wms_` prefix and every state is a native
    PostgreSQL ENUM (CLAUDE.md §4). The tables are created by SQLAlchemy when
    the service starts; the only SQL applied by hand is the parameters INSERT.
'''
import re
from enum import Enum as PyEnum

from sqlalchemy import Column, DateTime, Enum, Integer, String, Text, func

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


MODEL_TABLES = [table for table in Base.metadata.sorted_tables
                if table.name.startswith('wms_')]
