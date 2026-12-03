'''
    Exchanges of a sale, and the partial return of an internal note.

    What they protect: an exchange replaces the sale with what the buyer
    leaves with, worth the same or more, paid with what the first sale paid
    plus the difference; the till counts the first sale's money once, where
    it came in, and the new sale only for the difference, even when the
    first till is closed; an invoice replaced by more is cancelled at the SIN
    and the new sale gets its own, while one exchanged for the same amount is
    kept and only stock moves; the shop's switch and window rule, a sale on
    credit is never exchanged, and an exchange for less cancels nothing,
    except an internal note, whose difference goes back out of the till.
'''
import asyncio
from datetime import datetime, timedelta

import pytest

from core.exceptions import InvalidInputError
from controllers import billing_exchanges as controllers
from schemas.billing import (
    PaymentMethod,
    ProductIn,
    PurchaseLineIn,
    SaleLineIn,
    SaleNoteOut,
    SaleStatus
)
from schemas.billing_cash import CashCloseIn, CashOpenIn
from schemas.billing_exchanges import ExchangeError, SaleExchange, SaleExchangeIn
from schemas.billing_returns import ReturnError
from schemas.billing_siat import InvoiceState
from services import (
    billing,
    billing_cash,
    billing_exchanges,
    billing_sales,
    billing_shop,
    billing_stock
)
from services.billing_cash import Viewer
from tests.test_billing import ( # pylint: disable=unused-import
    CASHIER,
    LATER,
    OWNER,
    _database,
    _laboratory,
    _receive,
    _register,
    _sell,
    sent_to_sin
)
from tests.test_billing_receivables import _credit_sale
from tests.test_billing_sale_invoice import ( # pylint: disable=unused-import
    ACTIVITY,
    _cancelled_at_sin,
    _invoicing_shop,
    _sent
)
from tests.test_billing_sale_invoice import _sell as _sell_invoiced
from tests.test_controllers import _audited # pylint: disable=unused-import


def _shop(db) -> None:
    '''Exchanges on, within 48 hours; two products at Bs 6, ten units each.'''
    _register(db)
    billing.create_product(db, OWNER, ProductIn(sku = 'IBU400', description = 'Ibuprofeno 400',
                                                manufacturer_id = _laboratory(db)))
    _receive(db, [PurchaseLineIn(sku = sku, quantity = 10, unit_cost = 3.0, sale_price = 6.0,
                                 expiry_date = LATER) for sku in ('PARA500', 'IBU400')])
    _switch_on(db)


def _switch_on(db) -> None:
    '''The shop exchanges within 48 hours.'''
    shop = billing_shop.shop_of(db, OWNER)
    shop.exchanges_enabled, shop.return_window_hours = True, 48


def _exchange(
    db,
    sale_id: str,
    lines: list[SaleLineIn],
    **fields
) -> SaleNoteOut:
    '''The cashier exchanges a sale for the given lines.'''
    return sent_to_sin(db, billing_exchanges.exchange_sale(db, OWNER, SaleExchange(
        sale_id = sale_id, body = SaleExchangeIn(lines = lines, **fields)), CASHIER))


def _refused(call) -> str:
    '''The code an exchange was refused with.'''
    with pytest.raises(InvalidInputError) as refused:
        call()
    return refused.value.detail


def _available(
    db,
    sku: str
) -> float:
    '''Units of a product on the shelf.'''
    return billing_stock.get_product(db, OWNER, sku).available_quantity


def test_an_exchange_replaces_the_sale_and_the_buyer_pays_the_difference(db):
    '''Two paracetamol kept and an ibuprofen more: Bs 6 by wallet; the till counts each once.'''
    _shop(db)
    sale = _sell(db, [SaleLineIn(sku = 'PARA500', quantity = 2)])

    new = _exchange(db, sale.sale_id, [SaleLineIn(sku = 'PARA500', quantity = 2),
                                       SaleLineIn(sku = 'IBU400', quantity = 1)],
                    payment_method = PaymentMethod.MOBILE_WALLET)

    assert (new.total, new.replaces_sale_id) == (18.0, sale.sale_id)
    assert [(part.method, part.amount) for part in new.payments] == [
        (PaymentMethod.CASH, 12.0), (PaymentMethod.MOBILE_WALLET, 6.0)]
    old = billing_sales.get_sale(db, OWNER, sale.sale_id)
    assert (old.status, old.replaced_by_sale_id) == (SaleStatus.CANCELLED, new.sale_id)
    assert (_available(db, 'PARA500'), _available(db, 'IBU400')) == (8, 9)
    till = billing_cash.current_session(db, OWNER, CASHIER)
    assert [(row.payment_method, row.total) for row in till.income] == [(PaymentMethod.CASH, 12.0)]
    assert [(row.payment_method, row.total) for row in till.modified_sales] == [
        (PaymentMethod.MOBILE_WALLET, 6.0)]


def test_a_closed_till_keeps_what_it_counted(db):
    '''Exchanged the next shift: the first till still holds Bs 12, the new one only Bs 6.'''
    _shop(db)
    sale = _sell(db, [SaleLineIn(sku = 'PARA500', quantity = 2)])
    first = billing_cash.current_session(db, OWNER, CASHIER).session_id
    billing_cash.close_session(db, OWNER, Viewer(CASHIER, False), first,
                               CashCloseIn(counted_cash = 12))
    second = billing_cash.open_session(db, OWNER, CASHIER,
                                       CashOpenIn(opening_cash = 0)).session_id

    _exchange(db, sale.sale_id, [SaleLineIn(sku = 'IBU400', quantity = 3)])

    closed = billing_cash.get_session(db, OWNER, Viewer(CASHIER, False), first)
    assert (closed.expected_cash, closed.difference) == (12.0, 0.0)
    second_till = billing_cash.get_session(db, OWNER, Viewer(CASHIER, False), second)
    assert (second_till.income, second_till.modified_sales_total, second_till.expected_cash) == (
        [], 6.0, 6.0)


def test_an_invoice_replaced_is_cancelled_at_the_sin_and_the_new_sale_invoiced(
    db,
    sent,
    cancelled_at_sin
):
    '''Never for less; the first invoice cancelled with its reason, the new sale invoiced.'''
    _invoicing_shop(db)
    _switch_on(db)
    sale = _sell_invoiced(db)

    assert _refused(lambda: _exchange(db, sale.sale_id, [SaleLineIn(sku = 'CONS1', quantity = 1)],
                                      reason_code = 4)
                    ) == ExchangeError.EXCHANGE_FOR_LESS.value
    new = _exchange(db, sale.sale_id, [SaleLineIn(sku = 'CONS1', quantity = 3)],
                    reason_code = 4)

    assert (cancelled_at_sin[0].cuf, cancelled_at_sin[0].reason_code) == (sale.invoice.cuf, 4)
    assert billing_sales.get_sale(db, OWNER, sale.sale_id).invoice.state is \
        InvoiceState.CANCELLED
    assert (new.invoice.state, new.total, len(sent)) == (InvoiceState.ACCEPTED, 300.0, 2)


def test_an_exchange_for_the_same_amount_keeps_the_sale_and_its_invoice(
    db,
    sent,
    cancelled_at_sin
):
    '''Two consultancies for two others of the same price: only stock moves.'''
    _invoicing_shop(db)
    _switch_on(db)
    billing.create_product(db, OWNER, ProductIn(
        sku = 'CONS2', description = 'Soporte en TI', manufacturer_id = _laboratory(db),
        sin_activity_code = ACTIVITY, sin_product_code = '83131', sin_unit_code = 58))
    _receive(db, [PurchaseLineIn(sku = 'CONS2', quantity = 10, unit_cost = 50.0,
                                 sale_price = 100.0, expiry_date = LATER)])
    sale = _sell_invoiced(db)

    same = _exchange(db, sale.sale_id, [SaleLineIn(sku = 'CONS2', quantity = 2)])

    assert (same.sale_id, same.status, same.total) == (sale.sale_id, SaleStatus.ISSUED, 200.0)
    assert (same.invoice.cuf, same.invoice.state) == (sale.invoice.cuf, InvoiceState.ACCEPTED)
    assert [line.sku for line in same.lines] == ['CONS2']
    assert (cancelled_at_sin, len(sent)) == ([], 1)
    assert (_available(db, 'CONS1'), _available(db, 'CONS2')) == (10, 8)


def test_the_shops_rules_refuse_an_exchange(
    db,
    monkeypatch: pytest.MonkeyPatch
):
    '''Switched off, past the window, for less without returns or the difference on credit:
    refused, and the sale still stands.'''
    _shop(db)
    sale = _sell(db, [SaleLineIn(sku = 'PARA500', quantity = 2)])
    lines = [SaleLineIn(sku = 'IBU400', quantity = 2)]
    shop = billing_shop.shop_of(db, OWNER)

    shop.exchanges_enabled = False
    assert _refused(lambda: _exchange(db, sale.sale_id, lines)
                    ) == ExchangeError.EXCHANGES_DISABLED.value
    shop.exchanges_enabled = True
    late = datetime.fromisoformat(sale.created_at) + timedelta(hours = 49)
    with monkeypatch.context() as clock:
        clock.setattr(billing_exchanges, 'get_current_time_gmt', lambda: late)
        assert _refused(lambda: _exchange(db, sale.sale_id, lines)
                        ) == ExchangeError.EXCHANGE_WINDOW_PASSED.value
    assert _refused(lambda: _exchange(db, sale.sale_id, [SaleLineIn(sku = 'IBU400', quantity = 1)])
                    ) == ReturnError.RETURNS_DISABLED.value
    assert _refused(lambda: _exchange(db, sale.sale_id, [SaleLineIn(sku = 'IBU400', quantity = 3)],
                                      payment_method = PaymentMethod.CREDIT)
                    ) == ExchangeError.EXCHANGE_DIFFERENCE_ON_CREDIT.value
    assert billing_sales.get_sale(db, OWNER, sale.sale_id).status is SaleStatus.ISSUED


def test_part_of_an_internal_note_is_returned_out_of_the_till(db):
    '''One of three units back: Bs 6 leave the caller's till, which holds the cash.'''
    _shop(db)
    sale = _sell(db, [SaleLineIn(sku = 'PARA500', quantity = 3)])
    billing_shop.shop_of(db, OWNER).returns_enabled = True

    new = _exchange(db, sale.sale_id, [SaleLineIn(sku = 'PARA500', quantity = 2)])

    assert (new.total, [(part.method, part.amount) for part in new.payments]) == (
        12.0, [(PaymentMethod.CASH, 12.0)])
    assert _available(db, 'PARA500') == 8
    assert billing_cash.current_session(db, OWNER, CASHIER).expected_cash == 12.0


def test_a_sale_on_credit_is_never_exchanged(db):
    '''Once taken home, a sale on credit has no exchanges.'''
    sale = _credit_sale(db)
    _switch_on(db)
    assert _refused(lambda: _exchange(db, sale.sale_id, [SaleLineIn(sku = 'PARA500',
                                                                    quantity = 3)])
                    ) == ExchangeError.EXCHANGE_ON_CREDIT_SALE.value


def test_the_exchange_controller_returns_its_model(
    db,
    audited
):
    '''It answers the new sale, and the exchange is audited.'''
    _shop(db)
    sale = _sell(db, [SaleLineIn(sku = 'PARA500', quantity = 1)])
    new = asyncio.run(controllers.exchange_sale_controller(
        db = db, owner = OWNER, exchange = SaleExchange(
            sale_id = sale.sale_id, body = SaleExchangeIn(
                lines = [SaleLineIn(sku = 'IBU400', quantity = 2)])),
        request = None, current_user = CASHIER))
    assert isinstance(new, SaleNoteOut) and new.replaces_sale_id == sale.sale_id
    assert audited == [('SaleNote', 'EXCHANGE')]
