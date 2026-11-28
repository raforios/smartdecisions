'''
    Pharmacy billing: the purchases on the relational model, as the services
    that read them (FINANCE's months, the lots' merchandise share) take them.

    A purchase's lines are its lots: what each received comes from its
    arrival on the stock card, and the total from the lots.
'''
from datetime import date, datetime, time
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from core.utils import get_current_time_gmt
from core.service_parameters import load_parameters
from models.billing import Shop
from models.billing_columns import stored_time
from models.billing_inventory import InventoryMovement, Lot, Purchase
from schemas.billing import PaymentMethod
from schemas.billing_cash import VoucherStatus
from schemas.billing_inventory import MovementType

# The decimals of every amount the shop records.
MONEY_DECIMALS: int = load_parameters({'BILLING_AMOUNT_DECIMALS': int})[
    'BILLING_AMOUNT_DECIMALS']


def shop_purchases(
    db: Session,
    owner: str,
    window: tuple[str | None, str | None] = (None, None),
    newest_first: bool = False
) -> list[dict[str, Any]]:
    '''
        The shop's purchases received in a window, as records.

        Args:
            db (Session): The database session.
            owner (str): The shop.
            window (tuple[str | None, str | None]): First and last day, ISO
                dates; either may be missing.
            newest_first (bool): Last first when True.

        Returns:
            list[dict[str, Any]]: The records.
    '''
    zone = get_current_time_gmt().tzinfo
    first, last = window
    query = select(Purchase).join(Shop, Purchase.shop_id == Shop.id).where(Shop.owner == owner)
    if first:
        query = query.where(Purchase.created_at >= datetime.combine(
            date.fromisoformat(first), time.min, tzinfo = zone))
    if last:
        query = query.where(Purchase.created_at <= datetime.combine(
            date.fromisoformat(last), time.max, tzinfo = zone))
    query = query.order_by(Purchase.id.desc() if newest_first else Purchase.id)
    return [purchase_record(db, row) for row in db.execute(query).scalars()]


def find_purchase(
    db: Session,
    owner: str,
    purchase_id: str
) -> dict[str, Any] | None:
    '''
        One purchase of the shop as a record, or None: another shop's answers
        the same.

        Args:
            db (Session): The database session.
            owner (str): The shop.
            purchase_id (str): The purchase, as the API names it.

        Returns:
            dict[str, Any] | None: The record.
    '''
    if not str(purchase_id).isdigit():
        return None
    row = db.execute(select(Purchase).join(Shop, Purchase.shop_id == Shop.id).where(
        Shop.owner == owner, Purchase.id == int(purchase_id))).scalar_one_or_none()
    return purchase_record(db, row) if row else None


def purchase_record(
    db: Session,
    purchase: Purchase
) -> dict[str, Any]:
    '''
        A purchase as the services read it: each lot a line, with what it
        received from its arrival on the stock card.

        Args:
            db (Session): The database session.
            purchase (Purchase): The purchase.

        Returns:
            dict[str, Any]: The record.
    '''
    lines = [_line(db, lot) for lot in sorted(purchase.lots, key = lambda row: row.id)]
    supplier = purchase.supplier
    return {
        'purchase_id': str(purchase.id), 'number': f'{purchase.series}-{purchase.number:06d}',
        'purchase_order_id': (str(purchase.purchase_order_id)
                              if purchase.purchase_order_id else None),
        **_payment(purchase),
        'supplier_id': supplier.id, 'supplier_name': supplier.name,
        'supplier_document': supplier.document,
        'invoice_number': purchase.supplier_invoice_number,
        'invoice_date': (purchase.supplier_invoice_date.isoformat()
                         if purchase.supplier_invoice_date else None),
        'notes': purchase.notes, 'lines': lines,
        'total_cost': round(sum(line['total_cost'] for line in lines), MONEY_DECIMALS),
        'created_by': purchase.created_by, 'created_at': stored_time(purchase.created_at)
    }


def _payment(purchase: Purchase) -> dict[str, Any]:
    '''
        How a purchase was paid: on credit with the account of its order or
        its own, or on the spot with the voucher that paid it.

        Args:
            purchase (Purchase): The purchase.

        Returns:
            dict[str, Any]: `payable_id`, `payment_method` and
                `voucher_number`, empty on a purchase recorded before it was
                paid on receipt.
    '''
    order = purchase.purchase_order
    payable = purchase.payable or (order.payable if order else None)
    if payable is None:
        return {'payable_id': None, 'payment_method': None, 'voucher_number': None}
    if payable.on_credit:
        return {'payable_id': str(payable.id), 'payment_method': PaymentMethod.CREDIT.value,
                'voucher_number': None}
    paid = next((row for row in payable.installments if row.purchase_id == purchase.id
                 and row.status is VoucherStatus.PAID), None)
    return {'payable_id': str(payable.id),
            'payment_method': paid.payment_method.value if paid else None,
            'voucher_number': paid.number if paid else None}


def _line(
    db: Session,
    lot: Lot
) -> dict[str, Any]:
    '''
        One lot of a purchase as its line.

        Args:
            db (Session): The database session.
            lot (Lot): The lot.

        Returns:
            dict[str, Any]: The line.
    '''
    received = float(db.execute(select(InventoryMovement.quantity).where(
        InventoryMovement.lot_id == lot.id,
        InventoryMovement.movement_type == MovementType.PURCHASE)).scalars().first() or 0)
    return {'sku': lot.product.sku, 'quantity': received, 'unit_cost': float(lot.unit_cost),
            'sale_price': float(lot.sale_price), 'lot_code': lot.lot_code,
            'expiry_date': lot.expiry_date.isoformat() if lot.expiry_date else None,
            'lot_id': str(lot.id),
            'total_cost': round(received * float(lot.unit_cost), MONEY_DECIMALS)}
