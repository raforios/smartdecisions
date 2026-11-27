'''
    WMS Models: the column types every table of the service shares — its
    enums as PostgreSQL ENUM types, its stamps, its keys and its measures.
    Apart from the tables so any of them can use them without importing the
    others.
'''
import re
from enum import Enum as PyEnum

from sqlalchemy import Boolean, Column, Date, DateTime, Enum, ForeignKey, Integer, Numeric, String
from sqlalchemy import Text, false, func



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
        When the row was written, by the database's own clock, in the
        service's zone (the session's, `core/db_connection.py`).
    '''
    return Column(DateTime(timezone = True), nullable = False, server_default = func.now())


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
        id and the code documents name it by (the contract with VENDER).
    '''
    id = Column(Integer, primary_key = True, index = True)
    client = Column(String(120), nullable = False, index = True)
    vender_id = Column(Integer, nullable = False)
    code = Column(String(40), nullable = False)


class DocumentColumns:  # pylint: disable=too-few-public-methods
    '''
        What a receipt and an order share: the client, VENDER's warehouse
        it names and the warehouse of the layout it ran in, the supplier,
        and VENDER's id, date and description of the document; the id,
        unique per kind of document, tells a resend from a new one. The
        warehouse it ran in is kept, not derived from VENDER's: it is empty
        while the document waits for a warehouse in use, and the match may
        change after it ran. Documents from before VENDER sent the id have
        none. A direct one is registered in the warehouse when VENDER cannot
        be reached: it has no id until VENDER confirms it.
    '''
    id = Column(Integer, primary_key = True, index = True)
    client = Column(String(120), nullable = False, index = True)
    vender_warehouse_id = parent('wms_vender_warehouses')
    warehouse_id = parent('wms_warehouses', nullable = True)
    supplier_id = parent('wms_suppliers')
    document_date = Column(Date, nullable = False)
    description = Column(Text, nullable = True)
    vender_id = Column(String(60), nullable = True)
    direct = Column(Boolean, nullable = False, default = False, server_default = false())
