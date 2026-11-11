'''
    Health of the service's tables: the answer for each state the database
    can be in.
'''
from datetime import datetime

from sqlalchemy import create_engine, insert

from core.db_connection import ENGINE, Base
from main import tables_health
from models.billing_tables import TABLES, PurchaseRow
from schemas.health import TableState


def test_all_tables_there_are_healthy_with_their_rows():
    '''Every table created: healthy, each with the rows it holds.'''
    Base.metadata.create_all(ENGINE, tables = TABLES)
    try:
        with ENGINE.begin() as connection:
            connection.execute(insert(PurchaseRow).values(
                owner = 'shop', purchase_id = 'P1', number = 'C-1', supplier_name = 'Lab',
                lines = [], total_cost = 0, created_by = 'x',
                created_at = datetime(2026, 11, 11, 10)))
        health = tables_health(ENGINE, 'billing', TABLES)
    finally:
        Base.metadata.drop_all(ENGINE, tables = TABLES)
    assert health.healthy is True
    rows = {table.name: table.item_count for table in health.tables}
    assert rows[PurchaseRow.__tablename__] == 1
    assert sum(rows.values()) == 1


def test_a_table_not_created_is_missing():
    '''A schema not applied answers MISSING, not an error.'''
    health = tables_health(ENGINE, 'billing', TABLES)
    assert health.healthy is False
    assert {table.status for table in health.tables} == {TableState.MISSING}


def test_a_database_out_of_reach_is_unreachable():
    '''No connection: every table UNREACHABLE, and the check still answers.'''
    unreachable = create_engine('postgresql+psycopg2://nobody@127.0.0.1:1/none')
    health = tables_health(unreachable, 'billing', TABLES[:1])
    assert health.healthy is False
    assert health.tables[0].status == TableState.UNREACHABLE
