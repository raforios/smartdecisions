'''
    Dispatch orders from VENDER.

    What they protect: an order is accepted with the lines whose product is
    in the catalog and of its supplier, never from a warehouse not for sale,
    and taken out at once, the lot asked for first and then the oldest
    expiry, each part a movement out of its location (the guide); a lot
    short is served from another and VENDER is told which; what is not in
    stock waits while a receipt still brings it and is taken out when it is
    placed, the oldest order first; an order with nothing left to wait for
    closes, completed or short, and only short is an inventory break. An
    order resent under VENDER's id is never applied: a duplicate, or an
    inconsistency kept with its differences.
'''
from datetime import date

from sqlalchemy import select

from models.wms_integration import Discrepancy
from schemas.wms_inbound import InboundError, InboundStatus
from schemas.wms_outbound import INVENTORY_BREAK, OutboundIn, OutboundStatus, LotPart
from services import wms_inbound, wms_outbound, wms_outbound_records, wms_placement, wms_stock
from services import wms_vender
from tests.layout_fixtures import CLIENT, MANAGER, _database  # pylint: disable=unused-import
from tests.test_wms_inbound import VENDER, receipt, vender_warehouses
from tests.test_wms_placement import _warehouse


def _stock(db) -> tuple[int, list]:
    '''Lot L-1 (expires May): 49 on R1 N1 and N2; lot L-2 (expires January): 20 on R1 N3.'''
    warehouse_id, elements = _warehouse(db)
    wms_placement.receive_receipt(db, CLIENT, receipt('NI-1', 98, lot = 'L-1'), VENDER)
    wms_placement.receive_receipt(
        db, CLIENT, receipt('NI-2', 20, lot = 'L-2', expiry_date = date(2027, 1, 10)), VENDER)
    return warehouse_id, elements


def order(
    number: str,
    quantity: float,
    sku: str = 'NUT-GALL-40',
    **line
) -> OutboundIn:
    '''An order of sacks out of VENDER's warehouse 1; the number is its id and note.'''
    return OutboundIn.model_validate({
        'kind': 'SALIDA', 'Id': number, 'document_date': '20261113', 'supplier': 'UNI01',
        'warhouseCode': '1', 'description': number,
        'items': [{'sku': sku, 'units': quantity, **line}]})


def _left(
    db,
    warehouse_id: int
) -> dict[str, float]:
    return {one.code: one.items[0].quantity
            for one in wms_stock.warehouse_stock(db, CLIENT, warehouse_id).locations}


def test_an_order_is_taken_out_oldest_expiry_first(db):
    '''60 sacks: the 20 of January first, then 40 of May from R1 N1.'''
    warehouse_id, _ = _stock(db)
    accepted = wms_outbound.receive_outbound(db, CLIENT, order('PD-1', 60), VENDER)
    listed = wms_outbound_records.list_outbound(db, CLIENT, None).items[0]

    assert accepted.status is OutboundStatus.COMPLETED and not listed.inventory_break
    assert [(one.code, one.lot, one.quantity) for one in listed.lines[0].locations] == [
        ('A1P1R1N3', 'L-2', 20), ('A1P1R1N1', 'L-1', 40)]
    assert _left(db, warehouse_id) == {'A1P1R1N1': 9, 'A1P1R1N2': 49}


def test_an_order_resent_is_never_applied(db):
    '''The same again: DUPLICATE_REQUEST; 70 instead of 60: refused, kept as an inconsistency.'''
    warehouse_id, _ = _stock(db)
    accepted = wms_outbound.receive_outbound(db, CLIENT, order('PD-1', 60), VENDER)
    again = wms_outbound.receive_outbound(db, CLIENT, order('PD-1', 60), VENDER)
    assert (again.order_id, again.status, again.reason, again.differences) == (
        accepted.order_id, OutboundStatus.REJECTED, InboundError.DUPLICATE_REQUEST, [])
    assert not db.scalars(select(Discrepancy)).all()

    more = wms_outbound.receive_outbound(db, CLIENT, order('PD-1', 70), VENDER)
    assert (more.order_id, more.status, more.reason) == (
        accepted.order_id, OutboundStatus.REJECTED, InboundError.RESENT_WITH_DIFFERENCES)
    assert [(one.sku, one.lot, one.quantity_recorded, one.quantity_sent)
            for one in more.differences] == [('NUT-GALL-40', None, 60, 70)]
    assert _left(db, warehouse_id) == {'A1P1R1N1': 9, 'A1P1R1N2': 49}
    kept = db.scalars(select(Discrepancy)).one()
    assert (kept.reason, kept.outbound_order_id) == (
        InboundError.RESENT_WITH_DIFFERENCES, int(accepted.order_id))
    salt = wms_outbound.receive_outbound(db, CLIENT, order('PD-1', 5, 'SAL-MIN-25'), VENDER)
    assert (salt.order_id, salt.reason) == (None, InboundError.DOCUMENT_MISMATCH)
    assert len(db.scalars(select(Discrepancy)).all()) == 1


def test_what_is_not_in_stock_nor_on_the_way_closes_short(db):
    '''After 60, 100 more find 58: 42 short, an inventory break; an unknown SKU is set aside.'''
    _stock(db)
    wms_outbound.receive_outbound(db, CLIENT, order('PD-1', 60), VENDER)
    second = wms_outbound.receive_outbound(db, CLIENT, order('PD-2', 100), VENDER)
    unknown = wms_outbound.receive_outbound(db, CLIENT, order('PD-3', 5, 'NO-EXISTE'),
                                            VENDER)

    status = wms_outbound.order_status(db, CLIENT, int(second.order_id))
    listed = wms_outbound_records.list_outbound(db, CLIENT, None).items[0]
    assert (status.status, status.reason, status.lines[0].shortage, listed.inventory_break) == (
        OutboundStatus.SHORT, INVENTORY_BREAK, 42, True)
    assert (unknown.order_id, unknown.status, unknown.lines_rejected[0].reason) == (
        None, OutboundStatus.REJECTED, InboundError.PRODUCT_NOT_IN_CATALOG)


def test_an_order_waits_while_a_receipt_still_brings_it(db):
    '''26 of 320 wait for room: two orders wait for them, the older served first once placed.'''
    warehouse_id, _ = _warehouse(db)
    request_id = int(wms_placement.receive_receipt(db, CLIENT, receipt('NI-1', 320),
                                                   VENDER).request_id)
    wms_outbound.receive_outbound(db, CLIENT, order('PD-1', 290), VENDER)
    older = int(wms_outbound.receive_outbound(db, CLIENT, order('PD-2', 20),
                                              VENDER).order_id)
    newer = int(wms_outbound.receive_outbound(db, CLIENT, order('PD-3', 15),
                                              VENDER).order_id)
    waiting = wms_outbound.order_status(db, CLIENT, older)
    assert (waiting.status, waiting.reason, waiting.lines[0].shortage) == (
        OutboundStatus.IN_PROGRESS, None, 16)

    wms_placement.run_waiting(db, CLIENT, warehouse_id, MANAGER)
    served, short = (wms_outbound.order_status(db, CLIENT, one) for one in (older, newer))
    assert (served.status, served.lines[0].shortage) == (OutboundStatus.COMPLETED, 0)
    assert (short.status, short.reason, short.lines[0].shortage) == (
        OutboundStatus.SHORT, INVENTORY_BREAK, 5)
    assert wms_inbound.inbound_status(db, CLIENT, request_id).status is InboundStatus.COMPLETED


def test_a_lot_short_is_served_from_another_and_vender_is_told(db):
    '''100 of L-1, which has 98, though L-2 expires first: 2 of L-2, named in the status.'''
    _stock(db)
    accepted = wms_outbound.receive_outbound(
        db, CLIENT, order('PD-5', 100, lote = 'L-1', expiration = '20270507'), VENDER)
    status = wms_outbound.order_status(db, CLIENT, int(accepted.order_id))

    assert (status.reason, status.lines[0].shortage) == (None, 0)
    assert status.lines[0].other_lots == [LotPart(lot = 'L-2', expiry_date = date(2027, 1, 10),
                                                  quantity = 2)]
    mismatch = wms_outbound.receive_outbound(
        db, CLIENT, order('PD-6', 1, lote = 'L-2', expiration = '20270111'), VENDER)
    assert mismatch.lines_rejected[0].reason == InboundError.EXPIRY_MISMATCH


def test_no_order_comes_out_of_a_warehouse_not_for_sale(db):
    '''VENDER marks warehouse 1 as not for sale: its orders are refused whole.'''
    _stock(db)
    wms_vender.receive_vender_warehouses(db, CLIENT, vender_warehouses(
        {'Id': 1, 'code': '1', 'description': 'Almacen Central', 'sale': False}), VENDER)
    refused = wms_outbound.receive_outbound(db, CLIENT, order('PD-7', 5), VENDER)
    assert (refused.order_id, refused.status, refused.reason) == (
        None, OutboundStatus.REJECTED, InboundError.WAREHOUSE_NOT_FOR_SALE)
