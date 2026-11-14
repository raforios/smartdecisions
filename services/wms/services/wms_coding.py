'''
    How each client codes its locations (Rafael, 14-nov-2026): the warehouse
    code it writes, the prefix of its aisles and of its levels, the letter of
    each kind of element, and a separator between the parts. The numbers are
    sequential. Codes are computed, never stored: once one of the client's
    warehouses is in use its labels are printed, and the coding is locked.
'''
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from core.exceptions import InvalidInputError
from core.logger_config import custom_logger as logger
from models.wms import Facility, Warehouse
from models.wms_layout import Coding
from schemas.wms import WarehouseStatus, WmsError
from schemas.wms_layout import CodingIn, CodingOut

# What a client codes with until it writes its own coding.
STARTER_CODING = CodingIn(aisle_prefix = 'P', level_prefix = 'N', separator = '')


@dataclass(frozen = True)
class Codes:
    '''
        A client's coding, ready to build codes: with `P`, `N` and `-`, the
        location A1-P3-R5-N2.
    '''
    aisle_prefix: str
    level_prefix: str
    separator: str

    def join(
        self,
        *parts: str
    ) -> str:
        '''
            The parts that are there, with the separator between them.

            Args:
                parts (str): The parts, empty ones left out.
        '''
        return self.separator.join(part for part in parts if part)

    def aisle(
        self,
        warehouse_code: str,
        number: int
    ) -> str:
        '''
            An aisle's code: `A1P3`.

            Args:
                warehouse_code (str): Its warehouse's code.
                number (int): Its number.
        '''
        return self.join(warehouse_code, f'{self.aisle_prefix}{number}')

    def element(
        self,
        warehouse_code: str,
        letter: str,
        number: int,
        aisle_number: int | None
    ) -> str:
        '''
            An element's own code: `A1P3R5`, or `A1R5` away from any aisle.

            Args:
                warehouse_code (str): Its warehouse's code.
                letter (str): Its kind's letter.
                number (int): Its number.
                aisle_number (int | None): Its aisle's number, if any.
        '''
        aisle = f'{self.aisle_prefix}{aisle_number}' if aisle_number else ''
        return self.join(warehouse_code, aisle, f'{letter}{number}')

    def location(
        self,
        element_code: str,
        has_levels: bool,
        level: int
    ) -> str:
        '''
            A location's code: the element's and its level (`A1P3R5N2`), or
            the element's alone when its kind has no levels.

            Args:
                element_code (str): The element's code.
                has_levels (bool): Whether its kind has levels.
                level (int): The level.
        '''
        if not has_levels:
            return element_code
        return self.join(element_code, f'{self.level_prefix}{level}')


def coding_of(
    db: Session,
    client: str
) -> Codes:
    '''
        The client's coding, or the starter one while it has written none.

        Args:
            db (Session): The database session.
            client (str): The company the token names.
    '''
    row = db.scalar(select(Coding).where(Coding.client == client))
    source = row if row is not None else STARTER_CODING
    return Codes(aisle_prefix = source.aisle_prefix, level_prefix = source.level_prefix,
                 separator = source.separator)


def client_in_use(
    db: Session,
    client: str
) -> bool:
    '''
        Whether one of the client's warehouses is in use: its labels are
        printed and its coding no longer changes.

        Args:
            db (Session): The database session.
            client (str): The company the token names.
    '''
    return db.scalar(select(Warehouse.id).join(Facility).where(
        Facility.client == client, Warehouse.is_active.is_(True),
        Warehouse.status == WarehouseStatus.IN_USE).limit(1)) is not None


def get_coding(
    db: Session,
    client: str
) -> CodingOut:
    '''
        The client's coding and whether it can still change.

        Args:
            db (Session): The database session.
            client (str): The company the token names.

        Returns:
            CodingOut: The prefixes, the separator and whether it is locked.
    '''
    codes = coding_of(db, client)
    return CodingOut(aisle_prefix = codes.aisle_prefix, level_prefix = codes.level_prefix,
                     separator = codes.separator, locked = client_in_use(db, client))


def set_coding(
    db: Session,
    client: str,
    data: CodingIn,
    user: str
) -> CodingOut:
    '''
        Writes the client's coding, while none of its warehouses is in use.

        Args:
            db (Session): The database session.
            client (str): The company the token names.
            data (CodingIn): The prefixes and the separator.
            user (str): Who writes it.

        Returns:
            CodingOut: The coding as stored.

        Raises:
            InvalidInputError: CODE_LOCKED once a warehouse is in use.
    '''
    if client_in_use(db, client):
        raise InvalidInputError(detail = WmsError.CODE_LOCKED.value)
    row = db.scalar(select(Coding).where(Coding.client == client))
    if row is None:
        row = Coding(client = client)
        db.add(row)
    row.aisle_prefix = data.aisle_prefix
    row.level_prefix = data.level_prefix
    row.separator = data.separator
    row.updated_by = user
    db.flush()
    message = (f'{user} set the coding of {client}: aisles {data.aisle_prefix}, '
               f'levels {data.level_prefix}, separator "{data.separator}".')
    logger.info(message)
    return get_coding(db, client)
