'''
    The sales on the relational model: stored with their ids, found by them,
    read back as the logic wrote them, and windowed by the day they happened.
'''
from core.utils import get_current_time_gmt
from schemas.billing import PurchaseLineIn, SaleLineIn
from services import billing_sale_records as records
from tests.test_billing import ( # pylint: disable=unused-import
    LATER,
    OWNER,
    _database,
    _receive,
    _register,
    _sell as _sell_note
)
from tests.test_billing_sale_invoice import ( # pylint: disable=unused-import
    _invoicing_shop,
    _sell,
    _sent
)


def _note_sale(db) -> str:
    '''Sells two units without invoice; returns the sale id.'''
    _register(db)
    _receive(db, [PurchaseLineIn(sku = 'PARA500', quantity = 10, unit_cost = 3.0,
                                 sale_price = 6.0, expiry_date = LATER)])
    return _sell_note(db, [SaleLineIn(sku = 'PARA500', quantity = 2)]).sale_id


def test_a_sale_reads_back_with_its_lines_and_the_movement_each_unit_left_with(db):
    '''find_sale and sale_record: the amounts rebuilt, the stock card kept.'''
    sale = records.find_sale(db, OWNER, _note_sale(db))
    line = sale['lines'][0]
    assert (sale['status'], sale['total'], sale['invoice']) == ('ISSUED', 12.0, None)
    assert (line['quantity'], line['total'], line['cost']) == (2.0, 12.0, 6)
    assert line['allocations'][0]['movement_id']


def test_an_unknown_or_foreign_sale_is_not_found(db):
    '''A sale id that is no number, or no sale, answers None.'''
    _note_sale(db)
    assert records.find_sale(db, OWNER, 'A-1') is None
    assert records.find_sale(db, OWNER, '999') is None


def test_the_window_takes_the_days_the_sales_happened(db):
    '''sales_between: today's sale is in today's window, not in tomorrow's.'''
    sale_id = _note_sale(db)
    today = get_current_time_gmt().date().isoformat()
    assert [sale['sale_id'] for sale in records.sales_between(
        db, OWNER, {'from': today, 'to': today})] == [sale_id]
    assert not records.sales_between(db, OWNER, {'from': '2999-01-01'})


def test_saving_a_stored_sale_updates_it(db):
    '''save_sale: a known sale is updated, not duplicated.'''
    sale = records.find_sale(db, OWNER, _note_sale(db))
    sale['status'] = 'CANCELLED'
    records.save_sale(db, OWNER, sale)
    assert [one['status'] for one in records.sales_between(db, OWNER)] == ['CANCELLED']


def test_an_invoice_is_kept_on_its_sale(
    db,
    sent # pylint: disable=unused-argument
):
    '''The invoice row reads back with its number and buyer.'''
    _invoicing_shop(db)
    sale = records.find_sale(db, OWNER, _sell(db).sale_id)
    assert sale['invoice']['number'] and sale['invoice_xml']
