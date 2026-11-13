'''
    WMS Models: the column types every table of the service shares — its
    enums as PostgreSQL ENUM types, its stamps, its keys and its measures.
    Apart from the tables so any of them can use them without importing the
    others.
'''
import re
from enum import Enum as PyEnum

from sqlalchemy import Column, DateTime, Enum, ForeignKey, Integer, Numeric, String, func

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
