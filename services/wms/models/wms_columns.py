'''
    WMS Models: the column types every table of the service shares — its
    enums as PostgreSQL ENUM types, its stamps, its keys and its measures.
    Apart from the tables so any of them can use them without importing the
    others.
'''
import re
from enum import Enum as PyEnum

from sqlalchemy import Column, Date, DateTime, Enum, ForeignKey, Integer, Numeric, String, Text
from sqlalchemy import func

from core.utils import get_current_time_gmt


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


def degrees() -> Column:
    '''
        A rotation in degrees around the item's own centre, 0 when drawn
        straight; any angle, to follow walls that are not at right angles.
    '''
    return Column(Numeric(7, 3), nullable = False, default = 0, server_default = '0')


class VenderColumns:  # pylint: disable=too-few-public-methods
    '''
        What VENDER keeps of a supplier or a warehouse: the client, VENDER's
        id and the code documents name it by (the contract of 18-nov-2026).
    '''
    id = Column(Integer, primary_key = True, index = True)
    client = Column(String(120), nullable = False, index = True)
    vender_id = Column(Integer, nullable = False)
    code = Column(String(40), nullable = False)


class DocumentColumns:  # pylint: disable=too-few-public-methods
    '''
        What a receipt and an order share: the client, the warehouse and the
        supplier, the date and description VENDER sent, and the idempotency
        key and hash that make a resend harmless.
    '''
    id = Column(Integer, primary_key = True, index = True)
    client = Column(String(120), nullable = False, index = True)
    warehouse_id = parent('wms_warehouses')
    supplier_id = parent('wms_suppliers')
    document_date = Column(Date, nullable = False)
    description = Column(Text, nullable = True)
    idempotency_key = Column(String(120), nullable = True)
    request_hash = Column(String(64), nullable = False)
