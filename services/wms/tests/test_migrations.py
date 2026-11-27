'''
    The database at startup: Alembic brings it to the last migration.

    What they protect: an empty database is created and sealed at the last
    revision; a database made before Alembic (without the rotation) is
    adopted and migrated, keeping what it held; a database already sealed is
    left as it is.
'''
from sqlalchemy import inspect, text

from core.db_connection import ENGINE, Base
from main import prepare_database
from models import MODEL_TABLES

VERSION = 'SELECT version_num FROM wms_alembic_version'


def _drop_all() -> None:
    with ENGINE.begin() as connection:
        connection.execute(text('DROP TABLE IF EXISTS wms_alembic_version'))
    Base.metadata.drop_all(ENGINE, tables = MODEL_TABLES)


def test_an_empty_database_is_created_at_the_last_revision():
    '''Every table, sealed at the last revision; a second start migrates nothing.'''
    try:
        assert prepare_database(ENGINE) == 'CREATED'
        with ENGINE.connect() as connection:
            assert connection.execute(text(VERSION)).scalar_one() == '0019_receipt_replacements'
        assert prepare_database(ENGINE) == 'MIGRATED'
    finally:
        _drop_all()


def test_a_database_from_before_alembic_is_adopted_and_migrated():
    '''The aisles table without its rotation: adopted, the column added, the row kept.'''
    try:
        with ENGINE.begin() as connection:
            connection.execute(text(
                'CREATE TABLE wms_aisles (id INTEGER PRIMARY KEY, warehouse_id INTEGER, '
                'number INTEGER, name VARCHAR(60), pos_x_m NUMERIC, pos_y_m NUMERIC, '
                'width_m NUMERIC, length_m NUMERIC, bay_m NUMERIC)'))
            connection.execute(text(
                "INSERT INTO wms_aisles VALUES (1, 1, 1, 'Galletas', 2, 10, 40, 3.5, 6)"))
        assert prepare_database(ENGINE) == 'ADOPTED'
        with ENGINE.connect() as connection:
            assert connection.execute(text(VERSION)).scalar_one() == '0019_receipt_replacements'
            assert connection.execute(text(
                'SELECT name, rotation_deg FROM wms_aisles')).one() == ('Galletas', 0)
        assert 'rotation_deg' in {column['name']
                                  for column in inspect(ENGINE).get_columns('wms_elements')}
        assert 'vender_warehouse_id' in {
            column['name'] for column in inspect(ENGINE).get_columns('wms_warehouses')}
    finally:
        _drop_all()
