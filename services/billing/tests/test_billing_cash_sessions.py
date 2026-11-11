'''
    The tills on the relational model: opened at the point of sale the shop
    sells from, read by the shop that owns them, listed by business day and
    closed with what was counted — never with what they should hold, which
    is calculated.
'''
from schemas.billing_shop import ShopIn
from services import billing_cash_sessions as tills
from services import billing_shop
from tests.test_billing import CASHIER, OTHER_OWNER, OWNER, _database # pylint: disable=unused-import

SECOND = 'segunda@farmacia.bo'


def test_a_till_opens_where_the_shop_sells_and_reads_as_a_record(db):
    '''Its point of sale is the working one; its id is the API's.'''
    opened = tills.new_session(db, OWNER, SECOND, 50.0)
    row = tills.find_session(db, OWNER, opened['session_id'])
    _branch, point = billing_shop.working_point(billing_shop.shop_of(db, OWNER))
    assert row.point_of_sale_id == point.id
    record = tills.session_record(row)
    # SQLite keeps no time zone; PostgreSQL does: compare what does not depend on it.
    assert {key: value for key, value in record.items() if key != 'opened_at'} == {
        key: value for key, value in opened.items() if key != 'opened_at'}
    assert opened['business_day'] == opened['opened_at'][:10]


def test_another_shop_does_not_find_a_till(db):
    '''A till of another shop answers like one that does not exist.'''
    opened = tills.new_session(db, OWNER, SECOND, 0)
    billing_shop.save_shop(db, OTHER_OWNER, ShopIn(trade_name = 'Otra'), OTHER_OWNER)
    assert tills.find_session(db, OTHER_OWNER, opened['session_id']) is None
    assert tills.find_session(db, OWNER, 'not-a-number') is None


def test_open_tills_and_tills_of_a_day_are_listed(db):
    '''The fixture's cashier and a second user, newest first by day.'''
    opened = tills.new_session(db, OWNER, SECOND, 0)
    assert [till['user_email'] for till in tills.open_sessions(db, OWNER)] == [CASHIER, SECOND]
    day = opened['business_day']
    listed = tills.sessions_between(db, OWNER, None, None)
    assert [till['user_email'] for till in listed] == [SECOND, CASHIER]
    assert not tills.sessions_between(db, OWNER, None, day.replace(day[:4], '2000'))


def test_a_closed_till_keeps_what_was_counted(db):
    '''Status, who closed it and the count; nothing it should have held.'''
    opened = tills.new_session(db, OWNER, SECOND, 10)
    closed = tills.close(db, tills.find_session(db, OWNER, opened['session_id']), {
        'closed_at': '2026-11-11T20:00:00-04:00', 'closed_by': SECOND,
        'counted_cash': 12.5, 'note': None})
    assert (closed['status'], closed['counted_cash']) == ('CLOSED', 12.5)
    assert 'expected_cash' not in closed
