'''
    The record of what VENDER sends.

    What they protect: every message that reaches the service is recorded
    with how many of its items entered and those set aside with their
    reason; one refused whole is recorded too, with the code of its refusal,
    though its transaction rolls back; the client reads the day's messages,
    the latest first, and never another client's.
'''
from datetime import date, timedelta

import pytest

from core.exceptions import RegisterNotFoundError
from schemas.wms_inbound import InboundError
from schemas.wms_integration import MessageFrom, MessageKind
from services import wms_catalog, wms_inbound, wms_integration, wms_vender
from tests.layout_fixtures import CLIENT, OTHER_CLIENT, _database  # pylint: disable=unused-import
from tests.test_wms_inbound import GALL, SALT, VENDER, catalog, receipt, suppliers


def _sender(kind: MessageKind) -> MessageFrom:
    return MessageFrom(client = CLIENT, user = VENDER, kind = kind)


def test_each_message_is_recorded_with_what_it_did(db):
    '''Suppliers whole; a catalog with a product set aside; a receipt for no warehouse, refused.'''
    take = wms_integration.take_message
    # Each message is a request of its own: its transaction ends with it.
    take(db, _sender(MessageKind.SUPPLIER),
         lambda: wms_vender.receive_suppliers(db, CLIENT, suppliers(), VENDER))
    db.commit()
    product_of_nobody = {**SALT, 'Id': 9, 'supplier': 'XX', 'sku': 'NUEVO'}
    take(db, _sender(MessageKind.CATALOG), lambda: wms_catalog.receive_catalog(
        db, CLIENT, catalog(GALL, SALT, product_of_nobody), VENDER))
    db.commit()
    with pytest.raises(RegisterNotFoundError):
        take(db, _sender(MessageKind.RECEIPT),
             lambda: wms_inbound.receive_inbound(db, CLIENT, receipt(), None, VENDER))

    day = wms_integration.list_messages(db, CLIENT, None)
    assert [(one.kind, one.accepted, one.withdrawn, one.refused) for one in day.items] == [
        (MessageKind.RECEIPT, 0, None, InboundError.WAREHOUSE_NOT_MATCHED.value),
        (MessageKind.CATALOG, 2, 0, None), (MessageKind.SUPPLIER, 2, None, None)]
    assert [(one.line_number, one.code, one.reason) for one in day.items[1].rejected] == [
        (3, 'NUEVO', InboundError.SUPPLIER_NOT_FOUND)]
    assert not wms_integration.list_messages(db, OTHER_CLIENT, None).items
    assert not wms_integration.list_messages(db, CLIENT, date.today() - timedelta(days = 2)).items
