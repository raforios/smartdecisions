'''
    BILLING's data access on PostgreSQL: the records the services know turn
    into rows and back unchanged, the owner bounds every read and counters
    cannot be taken twice.
'''
import pytest

from core.db_connection import ENGINE, GET_DB_DEPENDENCY, Base
from models.billing_records import SETTINGS_TABLE
from models.billing_tables import TABLES
from services import billing_store as store

SHOP, OTHER = 'shop@farmacia.bo', 'other@farmacia.bo'


@pytest.fixture(name = 'db')
def fixture_db():
    '''A session on empty tables; dropped after the test.'''
    Base.metadata.create_all(ENGINE, tables = TABLES)
    source = GET_DB_DEPENDENCY()
    session = next(source, None)
    yield session
    session.rollback()
    source.close()
    Base.metadata.drop_all(ENGINE, tables = TABLES)


def _setting(
    key: str,
    value: float = 10
) -> dict:
    '''A per-shop setting record: its keys and its document.'''
    return {'owner': SHOP, 'setting_key': key, 'value_in_bs': value,
            'synced_at': '2026-11-10T09:00:00-04:00'}


def test_a_record_comes_back_as_it_went_in(db):
    '''Whatever the document carries comes back as it was.'''
    store.write_item(db, SETTINGS_TABLE, _setting('cufd#0#0'))
    setting = store.get_item(db, SETTINGS_TABLE, SHOP, 'cufd#0#0')
    assert setting == _setting('cufd#0#0')


def test_another_shop_reads_nothing(db):
    '''The owner is part of every query.'''
    store.write_item(db, SETTINGS_TABLE, _setting('cufd#0#0'))
    assert store.get_item(db, SETTINGS_TABLE, OTHER, 'cufd#0#0') is None
    assert not store.read_partition(db, SETTINGS_TABLE, OTHER)


def test_writing_again_replaces_the_record(db):
    '''As a put did: the record stored is the one written last.'''
    store.write_item(db, SETTINGS_TABLE, _setting('cufd#0#0'))
    store.write_item(db, SETTINGS_TABLE, _setting('cufd#0#0', value = 7.5))
    assert store.get_item(db, SETTINGS_TABLE, SHOP, 'cufd#0#0')['value_in_bs'] == 7.5
    assert len(store.read_partition(db, SETTINGS_TABLE, SHOP)) == 1


def test_a_setting_keeps_every_field_it_carries(db):
    '''Settings are documents: whatever they hold comes back.'''
    store.write_item(db, SETTINGS_TABLE, {'owner': SHOP, 'setting_key': 'config',
                                          'trade_name': 'The Pharma', 'nit': '4746720010'})
    config = store.get_item(db, SETTINGS_TABLE, SHOP, 'config')
    assert (config['trade_name'], config['nit']) == ('The Pharma', '4746720010')
    store.delete_item(db, SETTINGS_TABLE, SHOP, 'config')
    assert store.get_item(db, SETTINGS_TABLE, SHOP, 'config') is None


def test_reads_narrow_by_prefix(db):
    '''The settings of one kind by the prefix of their key.'''
    store.write_item(db, SETTINGS_TABLE, _setting('cufd#0#0'))
    store.write_item(db, SETTINGS_TABLE, _setting('cuis#0#0'))
    found = store.read_partition(db, SETTINGS_TABLE, SHOP,
                                 store.SortBounds('setting_key', 'cufd#'))
    assert [setting['setting_key'] for setting in found] == ['cufd#0#0']


def test_a_counter_hands_out_each_number_once(db):
    '''1, 2, 3 for one shop; another shop starts at 1.'''
    assert [store.take_counter(db, SHOP, 'counter#sale') for _ in range(3)] == [1, 2, 3]
    assert store.take_counter(db, OTHER, 'counter#sale') == 1


def test_ensure_creates_once_and_keeps_what_exists(db):
    '''A second creation does not overwrite the first.'''
    store.ensure_item(db, SETTINGS_TABLE, _setting('cufd#0#0'))
    store.ensure_item(db, SETTINGS_TABLE, _setting('cufd#0#0', value = 99))
    assert store.get_item(db, SETTINGS_TABLE, SHOP, 'cufd#0#0')['value_in_bs'] == 10
