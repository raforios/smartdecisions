'''
    Pharmacy billing: purchase orders.

    When a sale leaves a product below its minimum stock in the branch, it
    goes into the branch's automatic draft with the quantity that brings it
    back to its minimum, unless an open order already asks for it. A draft,
    automatic or by hand, is adjusted (supplier, products, quantities) and
    confirmed with a registered supplier; a confirmed order is received in
    parts, each purchase pointing to it and each lot to its line. What was
    received comes from those lots' arrival on the stock card, so it is
    never stored.
'''
from sqlalchemy import Select, func, select
from sqlalchemy.orm import Session

from core.exceptions import InvalidInputError, RegisterNotFoundError
from core.logger_config import custom_logger as logger
from core.utils import get_current_time_gmt
from models.billing import Shop
from models.billing_catalog import Product
from models.billing_inventory import (
    InventoryMovement,
    Lot,
    PurchaseOrder,
    PurchaseOrderLine,
    Stock
)
from schemas.billing import BillingError, PurchaseLineIn
from schemas.billing_inventory import MovementType, PurchaseOrderOrigin, PurchaseOrderStatus
from schemas.billing_purchase_orders import (
    OrderLineOut,
    PurchaseOrderError,
    PurchaseOrderIn,
    PurchaseOrderOut,
    PurchaseOrdersResponse
)
from services.billing_catalog import find_product, supplier_of
from services.billing_shop import shop_of, take_order_number, working_point

# The orders still expecting goods.
OPEN_STATUSES = (PurchaseOrderStatus.DRAFT, PurchaseOrderStatus.CONFIRMED)


def suggest_orders(
    db: Session,
    owner: str,
    skus: list[str]
) -> None:
    '''
        Puts into the branch's automatic draft every product of a sale left
        below its minimum, unless an open order already asks for it.

        Args:
            db (Session): The database session.
            owner (str): The shop.
            skus (list[str]): The products the sale took.
    '''
    shop = shop_of(db, owner)
    branch, _point = working_point(shop)
    draft = None
    for sku in dict.fromkeys(skus):
        product = find_product(db, shop, sku)
        if product is None or not product.min_stock:
            continue
        available = _available(db, branch.id, product.id)
        if available >= float(product.min_stock) or _asked_for(db, branch.id, product.id):
            continue
        draft = draft or _automatic_draft(db, shop, branch.id)
        draft.lines.append(PurchaseOrderLine(product_id = product.id,
                                             quantity = float(product.min_stock) - available))
        message = f'Product {sku} of {owner} below its minimum: added to order {draft.id}.'
        logger.info(message)
    db.flush()


def create_order(
    db: Session,
    owner: str,
    order: PurchaseOrderIn,
    created_by: str
) -> PurchaseOrderOut:
    '''
        A purchase order by hand, as a draft.

        Args:
            db (Session): The database session.
            owner (str): The shop.
            order (PurchaseOrderIn): Its supplier, if known, and its lines.
            created_by (str): Who creates it.

        Returns:
            PurchaseOrderOut: The draft.

        Raises:
            RegisterNotFoundError: The supplier or a product is not registered.
            InvalidInputError: A product repeated.
    '''
    shop = shop_of(db, owner)
    branch, _point = working_point(shop)
    row = PurchaseOrder(shop_id = shop.id, branch_id = branch.id, series = shop.order_series,
                        number = take_order_number(db, owner),
                        origin = PurchaseOrderOrigin.MANUAL, created_by = created_by)
    db.add(row)
    _fill(db, shop, row, order)
    return _order_out(db, row)


def update_order(
    db: Session,
    owner: str,
    order_id: str,
    order: PurchaseOrderIn
) -> PurchaseOrderOut:
    '''
        Adjusts a draft: its supplier, notes and lines, replaced whole.

        Args:
            db (Session): The database session.
            owner (str): The shop.
            order_id (str): The order.
            order (PurchaseOrderIn): What it asks for now.

        Returns:
            PurchaseOrderOut: The draft adjusted.

        Raises:
            RegisterNotFoundError: No such order, supplier or product.
            InvalidInputError: Not a draft, or a product repeated.
    '''
    shop = shop_of(db, owner)
    row = _order(db, owner, order_id)
    if row.status is not PurchaseOrderStatus.DRAFT:
        raise InvalidInputError(detail = PurchaseOrderError.ORDER_NOT_DRAFT.value)
    row.lines.clear()
    db.flush()
    _fill(db, shop, row, order)
    return _order_out(db, row)


def confirm_order(
    db: Session,
    owner: str,
    order_id: str,
    confirmed_by: str
) -> PurchaseOrderOut:
    '''
        Confirms a draft: from now on it is received.

        Args:
            db (Session): The database session.
            owner (str): The shop.
            order_id (str): The order.
            confirmed_by (str): Who confirms it.

        Returns:
            PurchaseOrderOut: The order confirmed.

        Raises:
            RegisterNotFoundError: No such order.
            InvalidInputError: Not a draft, or without a supplier.
    '''
    row = _order(db, owner, order_id)
    if row.status is not PurchaseOrderStatus.DRAFT:
        raise InvalidInputError(detail = PurchaseOrderError.ORDER_NOT_DRAFT.value)
    if row.supplier_id is None:
        raise InvalidInputError(detail = PurchaseOrderError.ORDER_NEEDS_SUPPLIER.value)
    row.status = PurchaseOrderStatus.CONFIRMED
    row.confirmed_at, row.confirmed_by = get_current_time_gmt(), confirmed_by
    db.flush()

    message = f'Order {row.id} of {owner} confirmed by {confirmed_by}.'
    logger.info(message)
    return _order_out(db, row)


def cancel_order(
    db: Session,
    owner: str,
    order_id: str
) -> PurchaseOrderOut:
    '''
        Cancels an order: nothing more is expected from it. What it already
        received stays received.

        Args:
            db (Session): The database session.
            owner (str): The shop.
            order_id (str): The order.

        Returns:
            PurchaseOrderOut: The order cancelled.

        Raises:
            RegisterNotFoundError: No such order.
            InvalidInputError: Already cancelled.
    '''
    row = _order(db, owner, order_id)
    if row.status is PurchaseOrderStatus.CANCELLED:
        raise InvalidInputError(detail = PurchaseOrderError.ORDER_ALREADY_CANCELLED.value)
    row.status = PurchaseOrderStatus.CANCELLED
    db.flush()
    return _order_out(db, row)


def get_order(
    db: Session,
    owner: str,
    order_id: str
) -> PurchaseOrderOut:
    '''
        One purchase order.

        Args:
            db (Session): The database session.
            owner (str): The shop.
            order_id (str): The order.

        Returns:
            PurchaseOrderOut: The order.

        Raises:
            RegisterNotFoundError: No such order in this shop.
    '''
    return _order_out(db, _order(db, owner, order_id))


def list_orders(
    db: Session,
    owner: str,
    status: PurchaseOrderStatus | None = None
) -> PurchaseOrdersResponse:
    '''
        The shop's purchase orders, newest first.

        Args:
            db (Session): The database session.
            owner (str): The shop.
            status (PurchaseOrderStatus | None): Only the orders in it.

        Returns:
            PurchaseOrdersResponse: The orders.
    '''
    query = _of_shop(owner).order_by(PurchaseOrder.id.desc())
    if status:
        query = query.where(PurchaseOrder.status == status)
    items = [_order_out(db, row) for row in db.execute(query).scalars()]
    return PurchaseOrdersResponse(items = items, total = len(items))


def order_lines_for(
    db: Session,
    owner: str,
    receipt: tuple[str, int],
    lines: list[PurchaseLineIn]
) -> list[int]:
    '''
        The order line each line of a purchase is received against.

        Args:
            db (Session): The database session.
            owner (str): The shop.
            receipt (tuple[str, int]): The order and the purchase's supplier.
            lines (list[PurchaseLineIn]): What arrived.

        Returns:
            list[int]: One order line id per purchase line, in order.

        Raises:
            RegisterNotFoundError: No such order.
            InvalidInputError: The order is not confirmed, from another
                supplier, does not ask for a product, or less than arrives.
    '''
    order_id, supplier_id = receipt
    row = _order(db, owner, order_id)
    if row.status is not PurchaseOrderStatus.CONFIRMED:
        raise InvalidInputError(detail = PurchaseOrderError.ORDER_NOT_CONFIRMED.value)
    if row.supplier_id != supplier_id:
        raise InvalidInputError(detail = PurchaseOrderError.ORDER_SUPPLIER_MISMATCH.value)
    by_sku = {line.product.sku: line for line in row.lines}
    pending = {sku: float(line.quantity) - _received(db, line.id) for sku, line in by_sku.items()}
    ids = []
    for line in lines:
        if line.sku not in by_sku:
            raise InvalidInputError(detail = PurchaseOrderError.ORDER_LINE_NOT_FOUND.value)
        pending[line.sku] -= line.quantity
        if pending[line.sku] < 0:
            raise InvalidInputError(detail = PurchaseOrderError.ORDER_LINE_EXCEEDED.value)
        ids.append(by_sku[line.sku].id)
    return ids


def _fill(
    db: Session,
    shop: Shop,
    row: PurchaseOrder,
    order: PurchaseOrderIn
) -> None:
    '''
        Sets a draft's supplier, notes and lines from what was sent.

        Args:
            db (Session): The database session.
            shop (Shop): The shop.
            row (PurchaseOrder): The draft.
            order (PurchaseOrderIn): Its supplier, notes and lines.
    '''
    skus = [line.sku for line in order.lines]
    if len(set(skus)) != len(skus):
        raise InvalidInputError(detail = PurchaseOrderError.ORDER_PRODUCT_REPEATED.value)
    row.supplier_id = supplier_of(db, shop, order.supplier_id).id if order.supplier_id else None
    row.notes = order.notes
    for line in order.lines:
        product = find_product(db, shop, line.sku)
        if product is None:
            raise RegisterNotFoundError(detail = BillingError.PRODUCT_NOT_FOUND.value)
        row.lines.append(PurchaseOrderLine(product_id = product.id, quantity = line.quantity,
                                           expected_unit_cost = line.expected_unit_cost))
    db.flush()


def _available(
    db: Session,
    branch_id: int,
    product_id: int
) -> float:
    '''
        What a branch holds of a product, across its lots.

        Args:
            db (Session): The database session.
            branch_id (int): The branch.
            product_id (int): The product.

        Returns:
            float: Units on the shelf.
    '''
    return float(db.execute(select(func.coalesce(func.sum(Stock.quantity), 0))
                            .join(Lot, Stock.lot_id == Lot.id)
                            .where(Stock.branch_id == branch_id,
                                   Lot.product_id == product_id)).scalar_one())


def _asked_for(
    db: Session,
    branch_id: int,
    product_id: int
) -> bool:
    '''
        Whether an open order of the branch still expects the product.

        Args:
            db (Session): The database session.
            branch_id (int): The branch.
            product_id (int): The product.

        Returns:
            bool: True when some open order line has something pending.
    '''
    lines = db.execute(select(PurchaseOrderLine).join(PurchaseOrder).where(
        PurchaseOrder.branch_id == branch_id, PurchaseOrder.status.in_(OPEN_STATUSES),
        PurchaseOrderLine.product_id == product_id)).scalars()
    return any(float(line.quantity) > _received(db, line.id) for line in lines)


def _automatic_draft(
    db: Session,
    shop: Shop,
    branch_id: int
) -> PurchaseOrder:
    '''
        The branch's automatic draft, created when there is none.

        Args:
            db (Session): The database session.
            shop (Shop): The shop.
            branch_id (int): The branch.

        Returns:
            PurchaseOrder: The draft.
    '''
    draft = db.execute(select(PurchaseOrder).where(
        PurchaseOrder.branch_id == branch_id, PurchaseOrder.status == PurchaseOrderStatus.DRAFT,
        PurchaseOrder.origin == PurchaseOrderOrigin.AUTOMATIC)).scalars().first()
    if draft is None:
        draft = PurchaseOrder(shop_id = shop.id, branch_id = branch_id,
                              series = shop.order_series,
                              number = take_order_number(db, shop.owner),
                              origin = PurchaseOrderOrigin.AUTOMATIC)
        db.add(draft)
        db.flush()
    return draft


def _received(
    db: Session,
    line_id: int
) -> float:
    '''
        What an order line received: the arrival of the lots that point to it.

        Args:
            db (Session): The database session.
            line_id (int): The order line.

        Returns:
            float: Units received.
    '''
    return float(db.execute(select(func.coalesce(func.sum(InventoryMovement.quantity), 0))
                            .join(Lot, InventoryMovement.lot_id == Lot.id)
                            .where(Lot.purchase_order_line_id == line_id,
                                   InventoryMovement.movement_type == MovementType.PURCHASE)
                            ).scalar_one())


def _of_shop(owner: str) -> Select:
    '''
        The purchase orders of one shop: the owner is part of the query.

        Args:
            owner (str): The shop.

        Returns:
            Select: The query.
    '''
    return (select(PurchaseOrder).join(Shop, PurchaseOrder.shop_id == Shop.id)
            .where(Shop.owner == owner))


def _order(
    db: Session,
    owner: str,
    order_id: str
) -> PurchaseOrder:
    '''
        One order of the shop, or ORDER_NOT_FOUND: another shop's answers
        the same.

        Args:
            db (Session): The database session.
            owner (str): The shop.
            order_id (str): The order.

        Returns:
            PurchaseOrder: The order.
    '''
    row = None
    if str(order_id).isdigit():
        row = db.execute(_of_shop(owner).where(PurchaseOrder.id == int(order_id))
                         ).scalar_one_or_none()
    if row is None:
        raise RegisterNotFoundError(detail = PurchaseOrderError.ORDER_NOT_FOUND.value)
    return row


def _order_out(
    db: Session,
    row: PurchaseOrder
) -> PurchaseOrderOut:
    '''
        An order as the API returns it, each line with what it received.

        Args:
            db (Session): The database session.
            row (PurchaseOrder): The order.

        Returns:
            PurchaseOrderOut: The order.
    '''
    lines = []
    for line in sorted(row.lines, key = lambda one: one.id):
        product = db.get(Product, line.product_id)
        received = _received(db, line.id)
        lines.append(OrderLineOut(
            line_id = str(line.id), sku = product.sku, description = product.description,
            quantity = float(line.quantity), received = received,
            pending = max(float(line.quantity) - received, 0.0),
            expected_unit_cost = (float(line.expected_unit_cost)
                                  if line.expected_unit_cost is not None else None)))
    supplier = row.supplier_id and supplier_of(db, db.get(Shop, row.shop_id), row.supplier_id)
    return PurchaseOrderOut(
        order_id = str(row.id), number = f'{row.series}-{row.number:06d}',
        branch_id = row.branch_id, supplier_id = row.supplier_id,
        supplier_name = supplier.name if supplier else None, origin = row.origin,
        status = row.status, notes = row.notes, lines = lines,
        fully_received = bool(lines) and all(line.pending == 0 for line in lines),
        created_by = row.created_by, created_at = row.created_at,
        confirmed_by = row.confirmed_by, confirmed_at = row.confirmed_at)
