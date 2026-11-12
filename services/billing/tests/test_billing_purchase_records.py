'''
    The purchases on the relational model.

    What they protect: only a registered supplier is bought from; a purchase
    reads back with its lots as its lines, what each received and its total;
    and the window takes the days it was received.
'''
import pytest

from core.exceptions import RegisterNotFoundError
from core.utils import get_current_time_gmt
from schemas.billing import PaymentMethod, PurchaseLineIn, PurchaseNoteIn
from schemas.billing_catalog import CatalogError
from services import billing_purchases
from services import billing_purchase_records as records
from tests.test_billing import ( # pylint: disable=unused-import
    CASHIER,
    LATER,
    OWNER,
    _database,
    _laboratory,
    _receive,
    _register
)

LINES = [PurchaseLineIn(sku = 'PARA500', quantity = 10, unit_cost = 3.0, sale_price = 6.0,
                        lot_code = 'L-1', expiry_date = LATER),
         PurchaseLineIn(sku = 'PARA500', quantity = 4, unit_cost = 2.5, sale_price = 6.0)]


def test_only_a_registered_supplier_is_bought_from(db):
    '''An unknown supplier answers SUPPLIER_NOT_FOUND and nothing is received.'''
    _register(db)
    with pytest.raises(RegisterNotFoundError) as missing:
        billing_purchases.receive_purchase(db, OWNER, PurchaseNoteIn(
            supplier_id = 999, payment_method = PaymentMethod.BANK_TRANSFER,
            lines = LINES), CASHIER)
    assert missing.value.detail == CatalogError.SUPPLIER_NOT_FOUND.value
    assert not records.shop_purchases(db, OWNER)


def test_a_purchase_reads_back_with_its_lots_as_lines(db):
    '''find_purchase and purchase_record: received from the stock card, total from the lots.'''
    _register(db)
    received = _receive(db, LINES)
    stored = records.find_purchase(db, OWNER, received.purchase_id)
    assert (stored['supplier_id'], stored['total_cost']) == (_laboratory(db), 40.0)
    assert [(line['quantity'], line['lot_code']) for line in stored['lines']] == \
        [(10.0, 'L-1'), (4.0, None)]
    assert records.find_purchase(db, OWNER, 'C-1') is None


def test_the_window_takes_the_days_it_was_received(db):
    '''shop_purchases: today is in today's window, not in a later one.'''
    _register(db)
    received = _receive(db, LINES)
    today = get_current_time_gmt().date().isoformat()
    assert [row['purchase_id'] for row in records.shop_purchases(db, OWNER, (today, today))] == \
        [received.purchase_id]
    assert not records.shop_purchases(db, OWNER, ('2999-01-01', None))
