'''
    What every BILLING test needs before anything is imported: its business
    values, loaded in memory from the `billing` rows of docs/parametros.md
    (the rows the real table is seeded from), with no AWS and no simulated
    table.
'''
import importlib.util
from datetime import datetime
from typing import Any
from pathlib import Path


_DOCUMENT_READER = (Path(__file__).resolve().parents[3] / 'tools' / 'seeds'
                    / 'parameters_document.py')
_SPEC = importlib.util.spec_from_file_location('parameters_document', _DOCUMENT_READER)
_DOCUMENT = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(_DOCUMENT)
# The same reader, for the tests that compare the seed file with the document.
PARAMETERS_DOCUMENT = _DOCUMENT

# The business values live in the service's parameters table. The tests load
# the same rows in memory, from docs/parametros.md, before any module reads
# them on import: no AWS and no simulated table. That is why the service's
# modules are imported here, after the values, and not with the others.
# pylint: disable=wrong-import-position,ungrouped-imports
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.sql.functions import now

from core import service_parameters as _service_parameters
from core.db_connection import TIMEZONE

_service_parameters._SERVICE_PARAMETERS.update(_DOCUMENT.values('billing'))  # pylint: disable=protected-access


# pylint: enable=wrong-import-position,ungrouped-imports

# PostgreSQL stamps a row in the service's zone (`core/db_connection.py`);
# SQLite's CURRENT_TIMESTAMP is UTC without a zone. The tests' database stamps
# in the service's zone too, so a stamp compares with the service's clock.
_OFFSET_HOURS = datetime.now(TIMEZONE).utcoffset().total_seconds() / 3600


@compiles(now, 'sqlite')
def _now_in_service_zone(
    element: now,  # pylint: disable=unused-argument
    compiler: Any,  # pylint: disable=unused-argument
    **kwargs: Any
) -> str:
    '''
        `now()` on SQLite, in the service's zone.

        Args:
            element (now): The function being compiled.
            compiler (Any): SQLAlchemy's compiler.
            **kwargs (Any): The compiler's options.
    '''
    return f"(datetime('now', '{_OFFSET_HOURS:+g} hours'))"
