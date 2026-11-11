'''
    Billing: the column types every table of the relational model shares, so
    money, quantities, times and states are stored the same way everywhere.

    Money is exact in the database and float in Python, as the services use
    it. A state is a PostgreSQL ENUM type named after its schema enum
    (Rafael, 11-nov-2026): adding a value to one already created is a schema
    change, done with Alembic when it comes.
'''
import re
from datetime import datetime
from enum import Enum as PyEnum

from sqlalchemy import Column, DateTime, Enum, ForeignKey, Integer, Numeric, String, func

from core.utils import get_current_time_gmt

# An AUTH e-mail, or the company (`client`) of the token.
USER_LENGTH = 120


def money() -> Numeric:
    '''Exact in the database, float in Python.'''
    return Numeric(14, 4, asdecimal = False)


def units() -> Numeric:
    '''Units, which a fractioned sale (a blister of a box) makes non-integer.'''
    return Numeric(14, 3, asdecimal = False)


def enum_of(kind: type[PyEnum]) -> Enum:
    '''
        A state of one of the schemas' enums, as a PostgreSQL ENUM type
        named `billing_<enum>`: one type per enum, shared by every table that
        uses it.

        Args:
            kind (type[PyEnum]): The enum.

        Returns:
            Enum: The column type.
    '''
    snake = re.sub(r'(?<!^)(?=[A-Z])', '_', kind.__name__).lower()
    return Enum(kind, name = f'billing_{snake}')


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
    nullable: bool = False,
    unique: bool = False
) -> Column:
    '''
        The foreign key to the row this one belongs to.

        Args:
            table (str): The parent table.
            cascade (bool): Deleted with its parent (the detail of a document).
            nullable (bool): Optional link.
            unique (bool): One row per parent (a 1:1 relation).

        Returns:
            Column: An indexed integer foreign key.
    '''
    return Column(Integer, ForeignKey(f'{table}.id', ondelete = 'CASCADE' if cascade
                                      else 'RESTRICT'),
                  nullable = nullable, index = True, unique = unique)


def user() -> Column:
    '''Who did it: an AUTH e-mail.'''
    return Column(String(USER_LENGTH), nullable = True)


def stored_time(stamp: datetime | None) -> str | None:
    '''
        A stored time as the services read it: ISO, with its zone. A time read
        back without one (SQLite, the tests' database, keeps none) is in the
        service's zone, the one it was written in.

        Args:
            stamp (datetime | None): The time as the column returns it.

        Returns:
            str | None: ISO 8601 with its offset.
    '''
    if stamp is None:
        return None
    if stamp.tzinfo is None:
        stamp = stamp.replace(tzinfo = get_current_time_gmt().tzinfo)
    return stamp.isoformat()
