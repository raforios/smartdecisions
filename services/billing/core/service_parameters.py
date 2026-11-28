'''
    The service's business values, read from its own parameters table
    once per container (the SERVICE PARAMETERS block of the boilerplate).
    In a service on PostgreSQL, the codes its release ships and the table
    lacks are inserted on startup, before the table is read.
'''
import decimal
import re
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.engine import Engine
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from core.logger_config import custom_logger as logger
from core.db_connection import ENGINE
from models.billing import Parameter


# ---------------------------------------------------------------------------
# SERVICE PARAMETERS: the standard block for a service with business values
# ---------------------------------------------------------------------------
#
# Every microservice keeps its own parameters in its own
# tables and starts without depending on any other service. The values that
# are the same for every company live in `<service>_parameters`, one item per
# code; what each company changes lives in a table of the service that ties
# the parameter to the company. The `.env` keeps only the configuration.
#
# The table is read with the Lambda's own role, once per container, the first
# time a module asks: no HTTP, no token, no other service. In a service on
# PostgreSQL the table is the model's, in its own
# database, read through the service's engine. A value changed in
# the table is used by every container that starts after the change, with no
# release. Like an environment variable, a missing or malformed value stops
# the service instead of running on a number nobody chose. The definition and
# the seed are the service's rows of `docs/parametros.md`
# (`tools/seeds/seed_service_parameters.py`).
#
# The same block, word for word, in every service that has business values.

# {code: value} as stored, read once per container.
_SERVICE_PARAMETERS: dict[str, Any] = {}


def _read_service_parameters() -> dict[str, Any]:
    '''
        Every item of the service's parameters table, by code.

        Returns:
            dict[str, Any]: {code: value} as the table stores it, a LIST
                split on spaces.
    '''
    # Read on import, before the service creates its tables on startup: on a
    # first deploy the table is created here. The codes the release brings
    # and the table lacks go in first (`seed_service_parameters`).
    Parameter.__table__.create(ENGINE, checkfirst = True)
    seed_service_parameters(ENGINE)
    with Session(ENGINE) as db:
        rows = db.execute(select(Parameter.code, Parameter.value_type, Parameter.value)).all()
    message = f'Read {len(rows)} parameter(s) from {Parameter.__tablename__}.'
    logger.info(message)
    # A column holds text: a LIST is stored with its items separated by spaces.
    return {code: value.split() if kind == 'LIST' else value for code, kind, value in rows}


def _typed_parameter(
    code: str,
    raw: Any,
    kind: type
) -> Any:
    '''
        One stored value in the type its module reads: int, float, str or list.

        Raises:
            ValueError: When the stored value is not of that type.
    '''
    if kind is list:
        if not isinstance(raw, list):
            raise ValueError(f'{code} must be a list, got {raw}')
        return [str(item) for item in raw]
    if kind is int:
        number = decimal.Decimal(str(raw))
        if number != number.to_integral_value():
            raise ValueError(f'{code} must be a whole number, got {raw}')
        return int(number)
    if kind is float:
        return float(decimal.Decimal(str(raw)))
    if kind is str:
        return str(raw)
    raise ValueError(f'{code}: unsupported type {kind.__name__}')


def load_parameters(spec: dict[str, type]) -> dict[str, Any]:
    '''
        The business values a module needs, all of them typed, or the service
        stops.

        Args:
            spec (dict[str, type]): {code: int, float, str or list}.

        Returns:
            dict[str, Any]: {code: value}.

        Raises:
            ValueError: When a code is missing from the table or malformed.
    '''
    if not _SERVICE_PARAMETERS:
        _SERVICE_PARAMETERS.update(_read_service_parameters())
    missing = [code for code in spec if _SERVICE_PARAMETERS.get(code) is None]
    if missing:
        error_msg = f'Parameters missing in the service\'s table: {missing}.'
        logger.critical(error_msg)
        raise ValueError(error_msg)
    return {code: _typed_parameter(code, _SERVICE_PARAMETERS[code], kind)
            for code, kind in spec.items()}


# ---------------------------------------------------------------------------
# SERVICE PARAMETERS SEED: what a release brings, on startup
# ---------------------------------------------------------------------------
#
# A release that reads a new parameter used to need its row loaded by hand
# before deploying, or the service stopped. The service ships its
# `models/<service>_parameters.sql`, generated from docs/parametros.md: on
# startup, before the table is read, every code of that file the table
# lacks is inserted. A code already there is never rewritten: a value
# changed in the table stays, and changing one is still a deliberate act
# (psql with that file, or an UPDATE).
#
# The same block, word for word, in every service whose parameters live in
# PostgreSQL.

# The file the service ships, named like its table.
_SEED_FILE = Path(__file__).resolve().parents[1] / 'models' / f'{Parameter.__tablename__}.sql'
# A text between single quotes as SQL writes it, a quote inside doubled.
_SQL_TEXT = re.compile(r"'((?:[^']|'')*)'")


def seed_service_parameters(engine: Engine) -> list[str]:
    '''
        Inserts the parameters the service ships that its table lacks.

        Args:
            engine (Engine): The service's engine.

        Returns:
            list[str]: The codes inserted; none when the table had them all.
    '''
    if not _SEED_FILE.is_file():
        return []
    rows = [[text.replace("''", "'") for text in _SQL_TEXT.findall(line)]
            for line in _SEED_FILE.read_text(encoding = 'utf-8').splitlines()
            if line.startswith('VALUES (')]
    with Session(engine) as db:
        present = set(db.scalars(select(Parameter.code)))
        added = [Parameter(code = code, value_type = kind, value = value,
                           description = description)
                 for code, kind, value, description in rows if code not in present]
        if not added:
            return []
        db.add_all(added)
        try:
            db.commit()
        except IntegrityError:
            # Another container starting at the same time inserted them first.
            db.rollback()
            error_msg = f'Parameters seeded by another container: {[one.code for one in added]}.'
            logger.warning(error_msg)
            return []
        codes = [one.code for one in added]
    message = f'Seeded {len(codes)} parameter(s) into {Parameter.__tablename__}: {codes}.'
    logger.info(message)
    return codes
