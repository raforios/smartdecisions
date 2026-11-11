'''
    The automatic contingencies on the relational model: opened with the CUFD
    they entered with, updated with the event's code and the invoices cut off,
    found by the scheduler across shops, and closed — never deleted.
'''
from datetime import timedelta

from core.utils import get_current_time_gmt
from schemas.billing_siat import SignificantEvent
from services import billing_contingency_records as records
from services.billing_siat import siat_stamp
from services.billing_siat_client import Emitter
from tests.test_billing import OWNER, _database # pylint: disable=unused-import

EMITTER = Emitter(nit = '1234567', branch = 0, point_of_sale = 0)
CODES = {'cuis': 'CUIS1', 'cuis_valid_until': '2027-11-11T00:00:00-04:00', 'cufd': 'CUFD1',
         'control_code': 'CTRL', 'address': 'Calle 1',
         'cufd_valid_until': '2026-11-12T00:00:00-04:00'}


def _record(minutes_ago: int = 0) -> dict:
    '''A contingency as the logic builds it, started some minutes ago.'''
    moment = siat_stamp(get_current_time_gmt() - timedelta(minutes = minutes_ago))
    return {'owner': OWNER, 'event': int(SignificantEvent.SIN_UNREACHABLE),
            'started_at': moment, 'last_check_at': moment, 'uncertain_cufs': [], **CODES}


def test_a_contingency_opens_with_its_codes_and_reads_back(db):
    '''The CUFD it entered with is kept; the record reads as the logic wrote it.'''
    saved = records.save_contingency(db, OWNER, EMITTER, _record())
    opened = records.open_contingency(db, OWNER, EMITTER)
    assert opened['contingency_id'] == saved['contingency_id']
    assert (opened['cufd'], opened['control_code'], opened['cuis']) == ('CUFD1', 'CTRL', 'CUIS1')
    assert opened['started_at'] == saved['started_at']


def test_saving_again_keeps_the_event_and_each_uncertain_cuf_once(db):
    '''The event's code and every invoice cut off, without repeating one.'''
    record = records.save_contingency(db, OWNER, EMITTER, _record())
    record.update(event_reception_code = 77, uncertain_cufs = ['CUF-A', 'CUF-A', 'CUF-B'])
    records.save_contingency(db, OWNER, EMITTER, record)
    opened = records.open_contingency(db, OWNER, EMITTER)
    assert (opened['event_reception_code'], opened['uncertain_cufs']) == (77, ['CUF-A', 'CUF-B'])


def test_the_scheduler_finds_the_ones_due_and_an_ended_one_is_gone(db):
    '''Due when last checked before the moment; closed, nothing is open.'''
    records.save_contingency(db, OWNER, EMITTER, _record(minutes_ago = 30))
    due = records.contingencies_due(db, get_current_time_gmt() - timedelta(minutes = 15))
    assert [record['owner'] for record in due] == [OWNER]
    assert not records.contingencies_due(db, get_current_time_gmt() - timedelta(hours = 1))
    records.end_contingency(db, due[0])
    assert records.open_contingency(db, OWNER, EMITTER) is None
