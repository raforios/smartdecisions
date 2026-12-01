'''
    WMS: how near what a location holds is to expiring, as a light.

    A company sets two ranges of days, kept as its own values of
    wms_parameters: more days than the first to expire is green, from there
    down to above the second yellow, the second or fewer red —what already
    expired too—. A location shows the light of its lot that expires first; a
    location whose lots carry no date has no light.
'''
from datetime import date, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from core.db_connection import TIMEZONE
from core.exceptions import InvalidInputError
from core.logger_config import custom_logger as logger
from core.service_parameters import load_parameters
from models.wms import ClientParameter
from schemas.wms_stock import ExpiryError, ExpiryLight, ExpiryRanges
from services.wms_members import client_value

GREEN_DAYS = 'WMS_EXPIRY_GREEN_DAYS'
RED_DAYS = 'WMS_EXPIRY_RED_DAYS'
PARAMETERS = load_parameters({GREEN_DAYS: int, RED_DAYS: int})


def expiry_ranges(
    db: Session,
    client: str
) -> ExpiryRanges:
    '''
        A company's expiry ranges: its own values, or the shared ones.

        Args:
            db (Session): The database session.
            client (str): The company the token names.

        Returns:
            ExpiryRanges: The days that split the lights.
    '''
    return ExpiryRanges(**{field: int(client_value(db, client, code) or PARAMETERS[code])
                           for field, code in (('green_days', GREEN_DAYS),
                                               ('red_days', RED_DAYS))})


def save_expiry_ranges(
    db: Session,
    client: str,
    ranges: ExpiryRanges
) -> ExpiryRanges:
    '''
        Keeps a company's own expiry ranges.

        Args:
            db (Session): The database session.
            client (str): The company the token names.
            ranges (ExpiryRanges): The new days.

        Returns:
            ExpiryRanges: The ranges kept.

        Raises:
            InvalidInputError: RANGES_OUT_OF_ORDER, when red is not below green.
    '''
    if ranges.red_days >= ranges.green_days:
        raise InvalidInputError(detail = ExpiryError.RANGES_OUT_OF_ORDER.value)
    for code, value in ((GREEN_DAYS, ranges.green_days), (RED_DAYS, ranges.red_days)):
        row = db.scalar(select(ClientParameter).where(ClientParameter.client == client,
                                                      ClientParameter.code == code))
        if row is None:
            db.add(ClientParameter(client = client, code = code, value = str(value)))
        else:
            row.value = str(value)
    db.flush()
    message = (f'{client} keeps its expiry ranges: green above {ranges.green_days} days, '
               f'red at {ranges.red_days} or fewer.')
    logger.info(message)
    return ranges


def today() -> date:
    '''
        The date in the warehouses' time zone, against which days to expire
        are counted.

        Returns:
            date: Today.
    '''
    return datetime.now(TIMEZONE).date()


def expiry_light(
    expiries: list[date | None],
    ranges: ExpiryRanges,
    day: date
) -> ExpiryLight | None:
    '''
        The light of what a location holds, from its lot that expires first.

        Args:
            expiries (list[date | None]): The expiry date of each lot it holds.
            ranges (ExpiryRanges): The company's ranges.
            day (date): The day days are counted from.

        Returns:
            ExpiryLight | None: The light, or None when no lot has a date.
    '''
    dated = [one for one in expiries if one is not None]
    if not dated:
        return None
    left = (min(dated) - day).days
    if left <= ranges.red_days:
        return ExpiryLight.RED
    return ExpiryLight.GREEN if left > ranges.green_days else ExpiryLight.YELLOW
