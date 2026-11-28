'''
    Tests for the business values read from the service's parameters table
    (`core/service_parameters.py`).

    The values of `docs/parametros.md` are loaded in memory before the modules
    are imported (tests/conftest.py); here the reading itself is tested, on
    the service's own table in the test database.
'''
from decimal import Decimal
from pathlib import Path

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session


from core import service_parameters
from core.db_connection import ENGINE
from core.service_parameters import load_parameters
from models.billing import Parameter
from schemas.billing import ParameterType
from tests.conftest import PARAMETERS_DOCUMENT


def test_the_values_come_typed_from_the_table():
    '''A NUMBER stored as Decimal comes back as the type the module reads.'''
    values = load_parameters({'BILLING_EXPIRY_ALERT_DAYS': int, 'BILLING_TOP_ROWS': float})
    assert values == {'BILLING_EXPIRY_ALERT_DAYS': 60, 'BILLING_TOP_ROWS': 5.0}


def test_a_missing_value_stops_the_service():
    '''A code nobody seeded is not replaced by a number nobody chose.'''
    with pytest.raises(ValueError, match = 'NOT_SEEDED'):
        load_parameters({'NOT_SEEDED': int})


def test_a_whole_number_must_be_whole(monkeypatch: pytest.MonkeyPatch):
    '''2.5 days is refused where the module counts whole days.'''
    monkeypatch.setitem(service_parameters._SERVICE_PARAMETERS, 'HALF', Decimal('2.5')) # pylint: disable=protected-access
    with pytest.raises(ValueError, match = 'whole number'):
        load_parameters({'HALF': int})


def test_the_table_is_read_by_code():
    '''Missing, the table is created with the release's values; every row comes back by its
    code, and a value changed in the table is never rewritten by the next start.'''
    try:
        seeded = service_parameters._read_service_parameters()  # pylint: disable=protected-access
        assert seeded['BILLING_TOP_ROWS'] == '5'
        with Session(ENGINE) as db:
            db.add_all([Parameter(code = 'A', value_type = ParameterType.NUMBER, value = '1'),
                        Parameter(code = 'B', value_type = ParameterType.TEXT, value = 'x')])
            db.scalar(select(Parameter).where(Parameter.code == 'BILLING_TOP_ROWS')).value = '8'
            db.commit()
        stored = service_parameters._read_service_parameters()  # pylint: disable=protected-access
        assert stored == {**seeded, 'A': '1', 'B': 'x', 'BILLING_TOP_ROWS': '8'}
        assert service_parameters.seed_service_parameters(ENGINE) == []
    finally:
        Parameter.__table__.drop(ENGINE)


def test_a_list_is_read_split_on_spaces():
    '''The table stores a LIST as text; it comes back as the list a module reads.'''
    try:
        service_parameters._read_service_parameters()  # pylint: disable=protected-access
        with Session(ENGINE) as db:
            db.add(Parameter(code = 'L', value_type = ParameterType.LIST, value = '24 48'))
            db.commit()
        stored = service_parameters._read_service_parameters()  # pylint: disable=protected-access
    finally:
        Parameter.__table__.drop(ENGINE)
    assert service_parameters._typed_parameter('L', stored['L'], list) == ['24', '48']  # pylint: disable=protected-access


SEED_FILE = Path(__file__).resolve().parents[1] / 'models' / 'billing_parameters.sql'


def test_the_seed_file_is_the_document():
    '''Regenerate it with seed_service_parameters.py billing --sql when the document changes.'''
    assert SEED_FILE.read_text(encoding = 'utf-8') == PARAMETERS_DOCUMENT.parameters_sql(
        Parameter.__tablename__, PARAMETERS_DOCUMENT.read_rows('billing'))


def test_the_seed_file_loads_every_value_in_its_type():
    '''Applied to the table, each value reads back as the document defines it.'''
    Parameter.__table__.create(ENGINE)
    try:
        with ENGINE.begin() as connection:
            for statement in SEED_FILE.read_text(encoding = 'utf-8').split(';\n')[:-1]:
                connection.exec_driver_sql(statement)
        stored = service_parameters._read_service_parameters()  # pylint: disable=protected-access
    finally:
        Parameter.__table__.drop(ENGINE)
    assert stored == {row.code: row.raw.split() if row.kind == 'LIST' else row.raw
                      for row in PARAMETERS_DOCUMENT.read_rows('billing')}
