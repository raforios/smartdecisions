'''
    What a resend of a receipt or an order changes, and the inconsistencies:
    the resends the WMS did not apply.

    VENDER's id tells a resend from a new document. A resend is compared
    with what was recorded product by product and lot by lot, in units:
    with nothing different it is a duplicate; with differences, a receipt is
    replaced (when what is left of it allows) and an order never is, since
    it was taken out as it arrived. A resend not applied is kept with its
    differences, so the client sees what VENDER took out of more or less and
    settles it. A resend of another warehouse or supplier, or with a product
    the document did not have, is not the same document: it is refused as
    wrong and kept nowhere.
'''
from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from core.logger_config import custom_logger as logger
from models.wms import VenderWarehouse
from models.wms_inbound import InboundLine, InboundRequest, Product, Supplier
from models.wms_integration import Discrepancy, DiscrepancyLine, ReplacementLine
from models.wms_outbound import OutboundLine, OutboundOrder
from schemas.wms_inbound import InboundError, LineDifference

# Quantities come with three decimals: below this, two are the same.
_EPSILON = 1e-6

# A product and the code of its lot, if any.
type Key = tuple[int, str | None]


def units_of(line: InboundLine | OutboundLine | ReplacementLine) -> float:
    '''
        A line in units: its packages times the product's factor plus its units.

        Args:
            line (InboundLine | OutboundLine | ReplacementLine): The line, with its product.
    '''
    return round(float(line.packages) * line.product.factor + float(line.units), 3)


@dataclass(frozen = True)
class Difference:
    '''
        A product and lot a resend changed, in units.
    '''
    product: Product
    lot: str | None
    recorded: float
    sent: float

    def out(self) -> LineDifference:
        '''
            As VENDER reads it.
        '''
        return LineDifference(sku = self.product.sku, lot = self.lot,
                              quantity_recorded = self.recorded, quantity_sent = self.sent)


def find_sent[T: (InboundRequest, OutboundOrder)](
    db: Session,
    target: tuple[str, type[T]],
    vender_id: str
) -> T | None:
    '''
        The client's receipt or order with VENDER's id, if one came before.

        Args:
            db (Session): The database session.
            target (tuple): The company the token names and the kind of
                document (InboundRequest or OutboundOrder).
            vender_id (str): VENDER's id of the document.
    '''
    client, model = target
    return db.scalar(select(model).where(model.client == client, model.vender_id == vender_id))


def another_document(
    sent: InboundRequest | OutboundOrder,
    vender_warehouse: VenderWarehouse,
    supplier: Supplier,
    product_ids: set[int]
) -> bool:
    '''
        Whether a resend is not the same document: another warehouse, another
        supplier, or a product the document did not have.

        Args:
            sent (InboundRequest | OutboundOrder): The document recorded under that id.
            vender_warehouse (VenderWarehouse): VENDER's warehouse the resend names.
            supplier (Supplier): The supplier the resend names.
            product_ids (set[int]): The products of the resend's lines that enter.
    '''
    other = (vender_warehouse.id != sent.vender_warehouse_id or supplier.id != sent.supplier_id
             or not product_ids <= {line.product_id for line in sent.lines})
    if other:
        error_msg = (f'Document {sent.id} ({sent.vender_id}) of {sent.client} resent as another '
                     'document: refused.')
        logger.warning(error_msg)
    return other


def totals(lines: Iterable[tuple[Product, str | None, float]]) -> dict[Key, float]:
    '''
        The units of each product and lot, adding the lines that repeat one.

        Args:
            lines (Iterable): Each line's product, lot code and units.
    '''
    summed: dict[Key, float] = defaultdict(float)
    for product, lot, units in lines:
        summed[(product.id, lot)] = round(summed[(product.id, lot)] + units, 3)
    return dict(summed)


def differences(
    recorded: dict[Key, float],
    sent: dict[Key, float],
    products: dict[int, Product]
) -> list[Difference]:
    '''
        The products and lots whose units differ between what was recorded
        and what the resend brings; one left out of either counts as zero.

        Args:
            recorded (dict[Key, float]): The units recorded, by product and lot.
            sent (dict[Key, float]): The units the resend brings.
            products (dict[int, Product]): Every product named, by id.
    '''
    found = []
    for key in sorted(recorded.keys() | sent.keys(), key = lambda one: (one[0], one[1] or '')):
        before, after = recorded.get(key, 0.0), sent.get(key, 0.0)
        if abs(before - after) > _EPSILON:
            found.append(Difference(products[key[0]], key[1], before, after))
    return found


def record_discrepancy(
    db: Session,
    document: InboundRequest | OutboundOrder,
    reason: InboundError,
    found: list[Difference],
    user: str
) -> None:
    '''
        Keeps a resend the WMS did not apply, with its differences.

        Args:
            db (Session): The database session.
            document (InboundRequest | OutboundOrder): The receipt or order resent.
            reason (InboundError): Why it was not applied.
            found (list[Difference]): What the resend would have changed.
            user (str): Who sent it.
    '''
    receipt = isinstance(document, InboundRequest)
    db.add(Discrepancy(
        client = document.client, reason = reason, received_by = user,
        inbound_request_id = document.id if receipt else None,
        outbound_order_id = None if receipt else document.id,
        lines = [DiscrepancyLine(product_id = one.product.id, lot_code = one.lot,
                                 quantity_recorded = one.recorded, quantity_sent = one.sent)
                 for one in found]))
    db.flush()
    error_msg = (f'{"Receipt" if receipt else "Order"} {document.id} ({document.vender_id}) of '
                 f'{document.client} resent by {user} and not applied: {reason.value}, '
                 f'{len(found)} difference(s).')
    logger.warning(error_msg)
