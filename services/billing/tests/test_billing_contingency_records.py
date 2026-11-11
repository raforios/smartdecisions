'''
    The contingencies on the relational model: an automatic one opened with
    the CUFD it entered with, updated with the event's code and the invoices
    cut off, found by the scheduler across shops, and closed — never deleted;
    a manual one under its CAFC with the sales it transcribed; and a package
    pending until the SIN settles it.
'''
from datetime import timedelta

from core.utils import get_current_time_gmt
from models.billing_siat import Cafc
from schemas.billing_siat import SignificantEvent
from services import billing_contingency_records as records
from services.billing_shop import shop_of
from services.billing_siat import siat_stamp
from services.billing_siat_client import Emitter
from tests.test_billing import OWNER, _database # pylint: disable=unused-import
from tests.test_billing_sale_invoice import ( # pylint: disable=unused-import
    _invoicing_shop,
    _sell,
    _sent
)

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


def _manual(db) -> dict:
    '''A manual contingency as the logic builds it, under a registered CAFC.'''
    db.add(Cafc(shop_id = shop_of(db, OWNER).id, code = 'CAFC1', first_number = 1,
                last_number = 50))
    db.flush()
    moment = siat_stamp(get_current_time_gmt())
    return {'cafc': 'CAFC1', 'event': int(SignificantEvent.POWER_CUT),
            'started_at': moment, 'ended_at': moment, 'status': 'OPEN', 'sale_ids': [],
            'created_by': OWNER, **CODES}


def test_a_manual_contingency_reads_back_and_lists_newest_first(db):
    '''save_manual, find_manual and manual_contingencies.'''
    first = records.save_manual(db, OWNER, _manual(db))
    second = records.save_manual(db, OWNER, _manual_again(first))
    found = records.find_manual(db, OWNER, first['contingency_id'])
    assert (found['cafc'], found['cufd'], found['status']) == ('CAFC1', 'CUFD1', 'OPEN')
    assert [one['contingency_id'] for one in records.manual_contingencies(db, OWNER)] == \
        [second['contingency_id'], first['contingency_id']]
    assert records.find_manual(db, OWNER, 'nope') is None


def _manual_again(first: dict) -> dict:
    '''Another contingency under the same CAFC.'''
    return {key: value for key, value in first.items() if key != 'contingency_id'}


def test_a_manual_contingency_keeps_its_status_its_event_and_its_sales(
    db,
    sent # pylint: disable=unused-argument
):
    '''The sales it lists are those whose invoices point to it.'''
    _invoicing_shop(db)
    sale_id = _sell(db).sale_id
    record = records.save_manual(db, OWNER, _manual(db))
    record.update(status = 'SENT', event_reception_code = 88, sale_ids = [sale_id])
    records.save_manual(db, OWNER, record)
    found = records.find_manual(db, OWNER, record['contingency_id'])
    assert (found['status'], found['event_reception_code'], found['sale_ids']) == \
        ('SENT', 88, [sale_id])


def test_a_package_is_pending_until_the_sin_settles_it(
    db,
    sent # pylint: disable=unused-argument
):
    '''keep_package, pending_packages and settle_package_state.'''
    _invoicing_shop(db)
    sale_ids = [_sell(db).sale_id, _sell(db).sale_id]
    records.keep_package(db, 'PKG1', sale_ids)
    assert records.pending_packages(db) == [
        {'owner': OWNER, 'reception_code': 'PKG1', 'sale_ids': sale_ids}]
    records.settle_package_state(db, 'PKG1', observed = False)
    assert not records.pending_packages(db)
