'''
    BILLING's PostgreSQL tables: every table keeps the shop in its key, and
    the models build on the test database as on PostgreSQL.
'''
from sqlalchemy import inspect

from core.db_connection import ENGINE, Base
from models.billing_tables import TABLES


def test_every_shop_table_has_the_owner_in_its_primary_key():
    '''A row of one shop cannot even be named without the shop.'''
    shop_tables = [table for table in TABLES if table.name != 'billing_parameters']
    assert len(shop_tables) == 8
    for table in shop_tables:
        assert 'owner' in [column.name for column in table.primary_key.columns], table.name


def test_the_tables_are_created_on_the_test_database():
    '''The models build on SQLite as they do on PostgreSQL.'''
    Base.metadata.create_all(ENGINE, tables = TABLES)
    created = set(inspect(ENGINE).get_table_names())
    assert {table.name for table in TABLES} <= created
    assert all(table.name.startswith('billing_') for table in TABLES)
