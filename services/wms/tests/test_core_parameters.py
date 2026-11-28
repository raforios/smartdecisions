'''
    The parameters a release brings, seeded on startup.

    What they protect: every code of the service's parameters file the table
    lacks goes in; a value already in the table is never rewritten; a second
    start inserts nothing.
'''
from sqlalchemy import select

from core.db_connection import ENGINE
from core.service_parameters import seed_service_parameters
from models.wms import Parameter
from tests.layout_fixtures import _database  # pylint: disable=unused-import


def test_the_parameters_a_release_brings_are_seeded_without_rewriting_any(db):
    '''The brand changed in the table stays; the rest go in, once.'''
    db.add(Parameter(code = 'WMS_BRAND', value_type = 'TEXT', value = 'VENDER'))
    db.commit()

    added = seed_service_parameters(ENGINE)
    assert 'WMS_EXPIRY_WARNING_DAYS' in added and 'WMS_BRAND' not in added
    db.expire_all()
    stored = dict(db.execute(select(Parameter.code, Parameter.value)).all())
    assert (stored['WMS_BRAND'], stored['WMS_EXPIRY_WARNING_DAYS']) == ('VENDER', '30')
    assert seed_service_parameters(ENGINE) == []
