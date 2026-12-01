'''
    Tests for the pharmacy billing module, against its tables on the test
    database.

    What they are here to protect: the batch that leaves is the one expiring
    first, a sale that cannot be covered charges nothing, cancelling a note
    puts the units back where they came from, and one pharmacy never sees
    another's shelf.
'''
from datetime import date, timedelta

import pytest

from core.db_connection import ENGINE, GET_DB_DEPENDENCY, Base
from core.exceptions import (
    InvalidInputError,
    RegisterAlreadyExistsError,
    RegisterNotFoundError
)
from models import MODEL_TABLES
from schemas.billing import (
    Buyer,
    LotPricePatch,
    PaymentMethod,
    BillingError,
    BillingSettings,
    ProductIn,
    ProductPatch,
    PurchaseLineIn,
    PurchaseNoteIn,
    SaleLineIn,
    SaleNoteIn,
    SaleStatus
)
from schemas.billing_cash import CashOpenIn
from schemas.billing_siat import InvoiceState
from schemas.billing_catalog import SupplierIn, SupplierTypeIn
from services import (
    billing,
    billing_catalog,
    billing_cash,
    billing_invoice_submit,
    billing_purchases,
    billing_reports,
    billing_sales,
    billing_stock
)

OWNER = 'farmacia.demo@bearsoft.com.bo'
OTHER_OWNER = 'otra.farmacia@bearsoft.com.bo'
CASHIER = 'cajera@farmacia.bo'
LAB_NIT = '1020304050'

TODAY = date(2026, 9, 22)
SOON = TODAY + timedelta(days = 30)
LATER = TODAY + timedelta(days = 400)


@pytest.fixture(name = 'db')
def _database():
    '''
        A session on empty tables, one pharmacy set up with its laboratory
        and the cashier's till open: there is no selling nor receiving without one. Dropped after
        the test.

        Returns:
            Session: Ready to use.
    '''
    Base.metadata.create_all(ENGINE, tables = MODEL_TABLES)
    source = GET_DB_DEPENDENCY()
    session = next(source, None)
    billing.save_settings(session, OWNER, BillingSettings(
        trade_name = 'Farmacia Demo', document = '1234567', sale_series = 'A'
    ))
    billing_cash.open_session(session, OWNER, CASHIER, CashOpenIn(opening_cash = 0))
    laboratory = billing_catalog.create_supplier_type(session, OWNER, SupplierTypeIn(
        name = 'Laboratorio', is_manufacturer = True))
    billing_catalog.create_supplier(session, OWNER, SupplierIn(
        supplier_type_id = laboratory.id, name = 'Lab Demo', document = LAB_NIT))
    yield session
    session.rollback()
    source.close()
    Base.metadata.drop_all(ENGINE, tables = MODEL_TABLES)


def _laboratory(db) -> int:
    '''
        The demo shop's laboratory: a supplier registered with its NIT, of a
        type that manufactures.

        Args:
            db (Session): The database session.

        Returns:
            int: Its id.
    '''
    return next(supplier.id for supplier in billing_catalog.list_suppliers(db, OWNER).items
                if supplier.document == LAB_NIT)


def _register(
    db,
    sku = 'PARA500',
    description = 'Paracetamol 500 mg x 10'
):
    '''
        Registers one SKU in the demo pharmacy.

        Args:
            db (Session): The database session.
            sku (str): Code to register.
            description (str): What it is.

        Returns:
            ProductOut: The stored product.
    '''
    return billing.create_product(db, OWNER, ProductIn(
        sku = sku, description = description, manufacturer_id = _laboratory(db)
    ))


def _receive(
    db,
    lines
):
    '''
        Records a delivery of the given lines from the demo laboratory.

        Args:
            db (Session): The database session.
            lines (list): PurchaseLineIn entries.

        Returns:
            PurchaseNoteOut: The recorded note.
    '''
    return billing_purchases.receive_purchase(
        db, OWNER, PurchaseNoteIn(supplier_id = _laboratory(db), lines = lines,
                                 payment_method = PaymentMethod.BANK_TRANSFER,
                                 receipt_number = 'R-1'), CASHIER
    )


def _sell(
    db,
    lines,
    buyer = None
):
    '''
        Issues a sale note.

        Args:
            db (Session): The database session.
            lines (list): SaleLineIn entries.
            buyer: Optional buyer.

        Returns:
            SaleNoteOut: The issued note.
    '''
    note = SaleNoteIn(lines = lines, payment_method = PaymentMethod.CASH,
                      buyer = buyer or Buyer())
    return sent_to_sin(db, billing_sales.issue_sale(db, OWNER, note, CASHIER))


def sent_to_sin(
    db,
    sale
):
    '''
        The sale once its PENDING invoice was handed to the SIN, as the
        service's queue does right after the sale.

        Args:
            db (Session): The database session.
            sale (SaleNoteOut): The sale just issued.

        Returns:
            SaleNoteOut: The sale with its invoice as the SIN left it.
    '''
    if sale.invoice is None or sale.invoice.state is not InvoiceState.PENDING:
        return sale
    return billing_invoice_submit.submit_sale_invoice(db, OWNER, sale.sale_id)


# --- catalogue ---------------------------------------------------------------

def test_a_sku_is_registered_once(db):
    '''The same code twice is the same product, not a second one.'''
    _register(db)
    with pytest.raises(RegisterAlreadyExistsError) as error:
        _register(db)
    assert error.value.detail == BillingError.SKU_ALREADY_EXISTS.value


def test_catalogue_reports_stock_and_the_price_that_will_be_charged(db):
    '''
        The price shown is the one on the batch that leaves next, not an
        average and not the newest: it is what the shelf label says.
    '''
    _register(db)
    _receive(db, [
        PurchaseLineIn(sku = 'PARA500', quantity = 10, unit_cost = 3.0,
                       sale_price = 6.0, expiry_date = LATER),
        PurchaseLineIn(sku = 'PARA500', quantity = 5, unit_cost = 3.5,
                       sale_price = 7.5, expiry_date = SOON)
    ])

    catalogue = billing_stock.list_products(db, OWNER)

    assert catalogue.total == 1
    product = catalogue.items[0]
    assert product.available_quantity == 15
    assert product.sale_price == 7.5
    assert product.next_expiry == SOON


def test_a_product_below_its_minimum_is_flagged(db):
    '''The pharmacy has to see what it is about to run out of.'''
    billing.create_product(db, OWNER, ProductIn(
        sku = 'IBU400', description = 'Ibuprofeno 400 mg', manufacturer_id = _laboratory(db),
        min_stock = 20
    ))
    _receive(db, [PurchaseLineIn(sku = 'IBU400', quantity = 5,
                                       unit_cost = 2.0, sale_price = 4.0)])

    product = billing_stock.get_product(db, OWNER, 'IBU400')

    assert product.available_quantity == 5
    assert product.below_minimum is True


def test_the_suggested_price_is_the_products_and_can_change(db):
    '''The supplier's price lives on the product, apart from what each lot charges.'''
    billing.create_product(db, OWNER, ProductIn(
        sku = 'IBU400', description = 'Ibuprofeno 400 mg', manufacturer_id = _laboratory(db),
        suggested_price = 4.5
    ))
    _receive(db, [PurchaseLineIn(sku = 'IBU400', quantity = 5,
                                       unit_cost = 2.0, sale_price = 4.0)])

    changed = billing.update_product(db, OWNER, 'IBU400',
                                     ProductPatch(suggested_price = 5.0))

    assert changed.suggested_price == 5.0
    product = billing_stock.get_product(db, OWNER, 'IBU400')
    assert (product.suggested_price, product.sale_price) == (5.0, 4.0)


def test_a_product_answers_ready_to_invoice_once_it_has_its_three_sin_codes(db):
    '''Saving the codes answers the same as reading the product back.'''
    created = billing.create_product(db, OWNER, ProductIn(
        sku = 'IBU400', description = 'Ibuprofeno 400 mg', manufacturer_id = _laboratory(db),
        sin_activity_code = '620000'
    ))

    changed = billing.update_product(db, OWNER, 'IBU400', ProductPatch(
        sin_product_code = '99100', sin_unit_code = 57))

    assert created.ready_to_invoice is False
    assert changed.ready_to_invoice is True
    assert billing_stock.get_product(db, OWNER, 'IBU400').ready_to_invoice is True


# --- FEFO --------------------------------------------------------------------

def test_the_batch_that_expires_first_leaves_first(db):
    '''
        PEPS with the clock: what governs is the expiry date, not the order the
        boxes arrived in. The batch received second expires sooner, so it is
        the one that must be sold.
    '''
    _register(db)
    _receive(db, [PurchaseLineIn(sku = 'PARA500', quantity = 10, unit_cost = 3.0,
                                       sale_price = 6.0, expiry_date = LATER,
                                       lot_code = 'VIEJO')])
    _receive(db, [PurchaseLineIn(sku = 'PARA500', quantity = 4, unit_cost = 3.5,
                                       sale_price = 7.5, expiry_date = SOON,
                                       lot_code = 'PRONTO')])

    note = _sell(db, [SaleLineIn(sku = 'PARA500', quantity = 4)])

    allocations = note.lines[0].allocations
    assert len(allocations) == 1
    assert allocations[0].lot_code == 'PRONTO'
    assert note.total == 30.0
    assert note.cost == 14.0


def test_a_line_spans_batches_and_each_keeps_its_own_price(db):
    '''
        When the soonest batch does not cover the line, the rest comes from the
        next one — at the next one's price, because that is what the pharmacy
        paid for and priced.
    '''
    _register(db)
    _receive(db, [PurchaseLineIn(sku = 'PARA500', quantity = 3, unit_cost = 3.5,
                                       sale_price = 7.5, expiry_date = SOON)])
    _receive(db, [PurchaseLineIn(sku = 'PARA500', quantity = 10, unit_cost = 3.0,
                                       sale_price = 6.0, expiry_date = LATER)])

    note = _sell(db, [SaleLineIn(sku = 'PARA500', quantity = 5)])

    allocations = note.lines[0].allocations
    assert [allocation.quantity for allocation in allocations] == [3, 2]
    assert [allocation.unit_price for allocation in allocations] == [7.5, 6.0]
    # 3 x 7,50 + 2 x 6,00
    assert note.total == 34.5
    assert note.cost == 16.5
    assert note.margin == 18.0


def test_a_batch_with_no_expiry_is_sold_last(db):
    '''
        An unknown date must never jump ahead of a box that is about to expire:
        the one that can spoil goes first.
    '''
    _register(db)
    _receive(db, [PurchaseLineIn(sku = 'PARA500', quantity = 5, unit_cost = 3.0,
                                       sale_price = 6.0, lot_code = 'SIN_FECHA')])
    _receive(db, [PurchaseLineIn(sku = 'PARA500', quantity = 5, unit_cost = 3.0,
                                       sale_price = 6.0, expiry_date = SOON,
                                       lot_code = 'CON_FECHA')])

    note = _sell(db, [SaleLineIn(sku = 'PARA500', quantity = 2)])

    assert note.lines[0].allocations[0].lot_code == 'CON_FECHA'


# --- selling -----------------------------------------------------------------

def test_a_sale_without_stock_charges_nothing(db):
    '''
        Overselling is the failure that matters at a counter: the note must not
        exist and the numbering must not advance.
    '''
    _register(db)
    _receive(db, [PurchaseLineIn(sku = 'PARA500', quantity = 2, unit_cost = 3.0,
                                       sale_price = 6.0, expiry_date = SOON)])

    with pytest.raises(InvalidInputError) as error:
        _sell(db, [SaleLineIn(sku = 'PARA500', quantity = 3)])

    assert error.value.detail == BillingError.INSUFFICIENT_STOCK.value
    assert billing_sales.list_sales(db, OWNER).total == 0
    assert billing_stock.lots_of(db, OWNER, 'PARA500').available_quantity == 2


def test_selling_takes_the_units_off_the_shelf(db):
    '''What was sold is no longer available to sell again.'''
    _register(db)
    _receive(db, [PurchaseLineIn(sku = 'PARA500', quantity = 10, unit_cost = 3.0,
                                       sale_price = 6.0, expiry_date = SOON)])

    _sell(db, [SaleLineIn(sku = 'PARA500', quantity = 4)])

    assert billing_stock.lots_of(db, OWNER, 'PARA500').available_quantity == 6


def test_an_unknown_sku_cannot_be_sold(db):
    '''Selling what is not in the catalogue would price nothing.'''
    with pytest.raises(RegisterNotFoundError) as error:
        _sell(db, [SaleLineIn(sku = 'NO_EXISTE', quantity = 1)])
    assert error.value.detail == BillingError.PRODUCT_NOT_FOUND.value


def test_the_same_sku_twice_in_one_note_is_refused(db):
    '''
        The second line would be priced against the batches the first already
        took, so the note would charge two different prices for one purchase.
    '''
    _register(db)
    _receive(db, [PurchaseLineIn(sku = 'PARA500', quantity = 10, unit_cost = 3.0,
                                       sale_price = 6.0)])

    with pytest.raises(InvalidInputError) as error:
        _sell(db, [SaleLineIn(sku = 'PARA500', quantity = 1),
                         SaleLineIn(sku = 'PARA500', quantity = 2)])

    assert error.value.detail == BillingError.DUPLICATE_LINE.value


def test_a_discount_is_refused_where_discounts_are_off(db):
    '''
        Discounts are a decision of each pharmacy, not of the software: with
        them off, a line carrying one is a mistake at the till.
    '''
    _register(db)
    _receive(db, [PurchaseLineIn(sku = 'PARA500', quantity = 10, unit_cost = 3.0,
                                       sale_price = 6.0)])

    with pytest.raises(InvalidInputError) as error:
        _sell(db, [SaleLineIn(sku = 'PARA500', quantity = 1, discount = 1.0)])

    assert error.value.detail == BillingError.DISCOUNTS_DISABLED.value


def test_a_discount_applies_once_enabled(db):
    '''With discounts on, the line total drops by the amount given.'''
    billing.save_settings(db, OWNER, BillingSettings(
        trade_name = 'Farmacia Demo', discounts_enabled = True
    ))
    _register(db)
    _receive(db, [PurchaseLineIn(sku = 'PARA500', quantity = 10, unit_cost = 3.0,
                                       sale_price = 6.0)])

    note = _sell(db, [SaleLineIn(sku = 'PARA500', quantity = 2, discount = 2.0)])

    assert note.subtotal == 12.0
    assert note.discount == 2.0
    assert note.total == 10.0


def test_a_discount_larger_than_its_line_is_refused(db):
    '''A line cannot be worth less than nothing.'''
    billing.save_settings(db, OWNER, BillingSettings(
        trade_name = 'Farmacia Demo', discounts_enabled = True
    ))
    _register(db)
    _receive(db, [PurchaseLineIn(sku = 'PARA500', quantity = 10, unit_cost = 3.0,
                                       sale_price = 6.0)])

    with pytest.raises(InvalidInputError) as error:
        _sell(db, [SaleLineIn(sku = 'PARA500', quantity = 1, discount = 99.0)])

    assert error.value.detail == BillingError.DISCOUNT_ABOVE_LINE.value


def test_notes_are_numbered_per_pharmacy_and_never_repeat(db):
    '''
        Each pharmacy numbers its own documents, and the counter only moves
        forward: two notes sharing a number would be two papers claiming to be
        the same sale.
    '''
    _register(db)
    _receive(db, [PurchaseLineIn(sku = 'PARA500', quantity = 10, unit_cost = 3.0,
                                       sale_price = 6.0)])

    numbers = [_sell(db, [SaleLineIn(sku = 'PARA500', quantity = 1)]).number
               for _ in range(3)]

    assert numbers == ['A-000001', 'A-000002', 'A-000003']
    assert billing.get_settings(db, OWNER).next_sale_number == 4


def test_the_buyer_travels_with_the_note(db):
    '''A pharmacy asks for name and NIT to invoice, and it has to survive.'''
    _register(db)
    _receive(db, [PurchaseLineIn(sku = 'PARA500', quantity = 10, unit_cost = 3.0,
                                       sale_price = 6.0)])

    issued = _sell(db, [SaleLineIn(sku = 'PARA500', quantity = 1)],
                   buyer = Buyer(name = 'Juan Pérez', document = '9876543'))
    stored = billing_sales.get_sale(db, OWNER, issued.sale_id)

    assert stored.buyer.name == 'Juan Pérez'
    assert stored.buyer.document == '9876543'


# --- cancelling --------------------------------------------------------------

def test_cancelling_returns_the_units_to_their_own_batches(db):
    '''
        Not "to stock": to the very batches they left, each with its cost and
        its expiry. Anything else would quietly re-cost the shelf.
    '''
    _register(db)
    _receive(db, [PurchaseLineIn(sku = 'PARA500', quantity = 3, unit_cost = 3.5,
                                       sale_price = 7.5, expiry_date = SOON,
                                       lot_code = 'PRONTO')])
    _receive(db, [PurchaseLineIn(sku = 'PARA500', quantity = 10, unit_cost = 3.0,
                                       sale_price = 6.0, expiry_date = LATER,
                                       lot_code = 'LEJOS')])
    note = _sell(db, [SaleLineIn(sku = 'PARA500', quantity = 5)])

    cancelled = billing_sales.cancel_sale(db, OWNER, note.sale_id, CASHIER)

    assert cancelled.status == SaleStatus.CANCELLED
    lots = billing_stock.lots_of(db, OWNER, 'PARA500')
    by_code = {lot.lot_code: lot.quantity_remaining for lot in lots.items}
    assert by_code == {'PRONTO': 3, 'LEJOS': 10}


def test_a_note_is_cancelled_once(db):
    '''Cancelling twice would return the units twice.'''
    _register(db)
    _receive(db, [PurchaseLineIn(sku = 'PARA500', quantity = 10, unit_cost = 3.0,
                                       sale_price = 6.0)])
    note = _sell(db, [SaleLineIn(sku = 'PARA500', quantity = 2)])
    billing_sales.cancel_sale(db, OWNER, note.sale_id, CASHIER)

    with pytest.raises(InvalidInputError) as error:
        billing_sales.cancel_sale(db, OWNER, note.sale_id, CASHIER)

    assert error.value.detail == BillingError.SALE_ALREADY_CANCELLED.value
    assert billing_stock.lots_of(db, OWNER, 'PARA500').available_quantity == 10


def test_a_cancelled_note_stops_counting_as_money(db):
    '''The day's total is what was charged, not what was written.'''
    _register(db)
    _receive(db, [PurchaseLineIn(sku = 'PARA500', quantity = 10, unit_cost = 3.0,
                                       sale_price = 6.0)])
    kept = _sell(db, [SaleLineIn(sku = 'PARA500', quantity = 1)])
    voided = _sell(db, [SaleLineIn(sku = 'PARA500', quantity = 2)])
    billing_sales.cancel_sale(db, OWNER, voided.sale_id, CASHIER)

    listing = billing_sales.list_sales(db, OWNER)

    assert listing.total == 2
    assert listing.total_amount == kept.total


# --- isolation and pricing ---------------------------------------------------

def test_one_pharmacy_never_sees_another(db):
    '''
        The owner is part of the key, so another pharmacy's SKU answers exactly
        like one that does not exist.
    '''
    _register(db)

    assert billing_stock.list_products(db, OTHER_OWNER).total == 0
    with pytest.raises(RegisterNotFoundError):
        billing_stock.get_product(db, OTHER_OWNER, 'PARA500')


def test_repricing_a_batch_leaves_its_cost_alone(db):
    '''
        Rewriting the cost would rewrite the margin of every sale already made
        from the batch.
    '''
    _register(db)
    note = _receive(db, [PurchaseLineIn(sku = 'PARA500', quantity = 10,
                                              unit_cost = 3.0, sale_price = 6.0)])
    lot_id = note.lines[0].lot_id

    updated = billing_stock.reprice_lot(db, OWNER, 'PARA500', lot_id,
                                         LotPricePatch(sale_price = 8.0))

    assert updated.sale_price == 8.0
    assert updated.unit_cost == 3.0
    assert billing_stock.lots_of(db, OWNER, 'PARA500').items[0].sale_price == 8.0


def test_a_delivery_of_an_unknown_sku_is_refused(db):
    '''A batch has to belong to a product the pharmacy knows how to sell.'''
    with pytest.raises(RegisterNotFoundError) as error:
        _receive(db, [PurchaseLineIn(sku = 'NO_EXISTE', quantity = 1,
                                           unit_cost = 1.0, sale_price = 2.0)])
    assert error.value.detail == BillingError.PRODUCT_NOT_FOUND.value


def test_a_pharmacy_without_settings_cannot_sell(db):
    '''
        The note carries the shop's name and its numbering series: selling
        before the shop exists would print a paper belonging to nobody.
    '''
    with pytest.raises(RegisterNotFoundError) as error:
        billing_sales.issue_sale(
            db, OTHER_OWNER,
            SaleNoteIn(lines = [SaleLineIn(sku = 'PARA500', quantity = 1)]), CASHIER
        )
    assert error.value.detail == BillingError.SETTINGS_NOT_FOUND.value


# --- counter dashboard -------------------------------------------------------

def test_dashboard_reports_what_the_day_sold_and_left(db):
    '''
        The KPI a till asks for: what was charged, what it cost and the margin
        between them — the cancelled note counted apart, never as money.
    '''
    _register(db)
    _receive(db, [PurchaseLineIn(sku = 'PARA500', quantity = 20, unit_cost = 3.0,
                                       sale_price = 6.0, expiry_date = LATER)])
    _sell(db, [SaleLineIn(sku = 'PARA500', quantity = 2)])
    voided = _sell(db, [SaleLineIn(sku = 'PARA500', quantity = 5)])
    billing_sales.cancel_sale(db, OWNER, voided.sale_id, CASHIER)

    summary = billing_reports.dashboard(db, OWNER, today = date.today())

    assert summary.sales_count == 1
    assert summary.sales_amount == 12.0
    assert summary.sales_cost == 6.0
    assert summary.margin == 6.0
    assert summary.margin_percent == 50.0
    assert summary.average_ticket == 12.0
    assert summary.cancelled_count == 1


def test_dashboard_separates_what_expires_soon_from_what_already_did(db):
    '''
        Two different actions: one batch can still be sold or returned, the
        other has to come off the shelf today.
    '''
    _register(db)
    reference = date(2026, 9, 23)
    _receive(db, [
        PurchaseLineIn(sku = 'PARA500', quantity = 5, unit_cost = 3.0, sale_price = 6.0,
                       expiry_date = reference + timedelta(days = 20), lot_code = 'PRONTO'),
        PurchaseLineIn(sku = 'PARA500', quantity = 4, unit_cost = 3.0, sale_price = 6.0,
                       expiry_date = reference - timedelta(days = 5), lot_code = 'VENCIDO'),
        PurchaseLineIn(sku = 'PARA500', quantity = 9, unit_cost = 3.0, sale_price = 6.0,
                       expiry_date = reference + timedelta(days = 400), lot_code = 'LEJOS')
    ])

    summary = billing_reports.dashboard(db, OWNER, today = reference)

    assert [lot.lot_code for lot in summary.expiring_soon] == ['PRONTO']
    assert summary.expiring_soon[0].days_left == 20
    assert [lot.lot_code for lot in summary.expired] == ['VENCIDO']
    assert summary.expired[0].value_at_cost == 12.0
    # 5 + 4 + 9 units at 3,00 each, expired stock included: it is still capital
    # sitting on the shelf until someone takes it off.
    assert summary.stock_value_at_cost == 54.0


def test_dashboard_lists_what_is_running_out(db):
    '''
        Only what the pharmacy asked to watch: a SKU with no minimum set is
        not "low", it is simply not tracked.
    '''
    billing.create_product(db, OWNER, ProductIn(
        sku = 'IBU400', description = 'Ibuprofeno 400 mg', manufacturer_id = _laboratory(db),
        min_stock = 10
    ))
    _register(db)
    _receive(db, [
        PurchaseLineIn(sku = 'IBU400', quantity = 3, unit_cost = 2.0, sale_price = 4.0),
        PurchaseLineIn(sku = 'PARA500', quantity = 1, unit_cost = 3.0, sale_price = 6.0)
    ])

    summary = billing_reports.dashboard(db, OWNER, today = date.today())

    assert [row.sku for row in summary.low_stock] == ['IBU400']
    assert summary.low_stock[0].available_quantity == 3


def test_dashboard_ranks_products_by_what_they_charged(db):
    '''What sold most is measured in money, not in boxes.'''
    _register(db)
    billing.create_product(db, OWNER, ProductIn(
        sku = 'VIT-C', description = 'Vitamina C 1 g', manufacturer_id = _laboratory(db)
    ))
    _receive(db, [
        PurchaseLineIn(sku = 'PARA500', quantity = 50, unit_cost = 3.0, sale_price = 6.0),
        PurchaseLineIn(sku = 'VIT-C', quantity = 50, unit_cost = 10.0, sale_price = 25.0)
    ])
    _sell(db, [SaleLineIn(sku = 'PARA500', quantity = 10),
                     SaleLineIn(sku = 'VIT-C', quantity = 4)])

    summary = billing_reports.dashboard(db, OWNER, today = date.today())

    # 10 x 6 = 60 against 4 x 25 = 100: fewer boxes, more money.
    assert [row.sku for row in summary.top_products] == ['VIT-C', 'PARA500']
    assert summary.top_products[0].amount == 100.0


def test_a_stored_sale_reads_its_payments_and_its_notes_in_force():
    '''
        A sale from before combined payments paid its total one way; every
        note but a cancelled one counts, also one still on its way to the
        SIN, and the buyer's address is read once.
    '''
    old = {'payment_method': 'CASH', 'total': 50.0, 'buyer': {'email': 'a@b.bo'},
           'credit_notes': [{'credit_note_id': 'N1', 'state': 'ACCEPTED'},
                            {'credit_note_id': 'N2', 'state': 'CANCELLED'},
                            {'credit_note_id': 'N3', 'state': 'PENDING'}]}
    combined = {'payments': [{'method': 'CASH', 'amount': 20.0},
                             {'method': 'DEBIT_CARD', 'amount': 30.0}],
                'payment_method': 'DEBIT_CARD', 'total': 50.0, 'buyer': None}

    assert billing.stored_payments(old) == [{'method': 'CASH', 'amount': 50.0}]
    assert billing.stored_payments(combined) == combined['payments']
    assert [note['credit_note_id'] for note in billing.standing_notes(old)] == ['N1', 'N3']
    assert billing.standing_notes(combined) == []
    assert billing.buyer_email(old) == 'a@b.bo'
    assert billing.buyer_email(combined) is None
