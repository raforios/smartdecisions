'''
    Health of the service's tables: the answer for each state the database
    can be in.
'''
from sqlalchemy import create_engine, insert

from core.db_connection import ENGINE, Base
from main import tables_health
from models import MODEL_TABLES
from models.wms import Parameter
from schemas.health import TableState
from schemas.wms import ParameterType


def test_all_tables_there_are_healthy_with_their_rows():
    '''Every table created: healthy, each with the rows it holds.'''
    Base.metadata.create_all(ENGINE, tables = MODEL_TABLES)
    try:
        with ENGINE.begin() as connection:
            connection.execute(insert(Parameter).values(
                code = 'SAMPLE', value_type = ParameterType.TEXT, value = 'x'))
        health = tables_health(ENGINE, 'wms', MODEL_TABLES)
    finally:
        Base.metadata.drop_all(ENGINE, tables = MODEL_TABLES)
    assert health.healthy is True
    rows = {table.name: table.item_count for table in health.tables}
    assert rows[Parameter.__tablename__] == 1


def test_a_table_not_created_is_missing():
    '''A schema not applied answers MISSING, not an error.'''
    health = tables_health(ENGINE, 'wms', MODEL_TABLES)
    assert health.healthy is False
    assert {table.status for table in health.tables} == {TableState.MISSING}


def test_a_database_out_of_reach_is_unreachable():
    '''No connection: every table UNREACHABLE, and the check still answers.'''
    unreachable = create_engine('postgresql+psycopg2://nobody@127.0.0.1:1/none')
    health = tables_health(unreachable, 'wms', MODEL_TABLES[:1])
    assert health.healthy is False
    assert health.tables[0].status == TableState.UNREACHABLE


def test_every_table_carries_the_service_prefix():
    '''The tables of the WMS are named wms_* (CLAUDE.md §4).'''
    assert MODEL_TABLES and all(table.name.startswith('wms_') for table in MODEL_TABLES)
