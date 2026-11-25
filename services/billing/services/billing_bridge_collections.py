'''
    The payments of the credit sales, sent to SmartDecisions.

    SmartDecisions reads what is owed as the invoice minus its payments, so it
    gets every payment the shop holds of a credit sale: what was paid at the
    counter when the sale was made and every instalment collected since. They
    go together, as one photo that replaces the previous one (REPLACE): a
    cancelled payment leaves the photo and SmartDecisions stops counting it,
    with no message of its own, and neither service reads the other's tables.
'''
from datetime import datetime
from typing import Any
from sqlalchemy import select
from sqlalchemy.orm import Session
from fastapi import Request
from models.billing import Shop
from models.billing_cash import Collection, Installment, Receivable
from models.billing_columns import stored_time
from models.billing_sales import Sale, SalePayment
from schemas.billing import PaymentMethod, SaleStatus
from schemas.billing_cash import MovementStatus
from services.billing_bridge import LIVE_QUEUE_URL, PAYMENT_CODES, share_if_wanted

COLLECTIONS_PATH = '/v1/commercial/collections/live'
REPLACE = 'REPLACE'


def _number(sale: Sale) -> str:
    '''
        The sale's number as it travels in its sales lines.

        Args:
            sale (Sale): The sale.

        Returns:
            str: Its series and number.
    '''
    return f'{sale.series}-{sale.number:06d}'


def _day(stamp: datetime) -> str:
    '''
        The day of a stored time, in the service's zone.

        Args:
            stamp (datetime): The time as the column returns it.

        Returns:
            str: The day, ISO.
    '''
    return (stored_time(stamp) or '')[:10]


def collection_rows(
    db: Session,
    owner: str
) -> list[dict[str, Any]]:
    '''
        Every active payment of the shop's credit sales still issued, in
        SmartDecisions' collections contract.

        Args:
            db (Session): The database session.
            owner (str): The shop.

        Returns:
            list[dict[str, Any]]: One row per payment, the oldest first.
    '''
    at_counter = db.execute(
        select(SalePayment, Sale).join(Sale).join(Receivable, Receivable.sale_id == Sale.id)
        .join(Shop, Sale.shop_id == Shop.id)
        .where(Shop.owner == owner, Sale.status == SaleStatus.ISSUED,
               SalePayment.method != PaymentMethod.CREDIT)).all()
    collected = db.execute(
        select(Collection, Sale).join(Installment).join(Receivable).join(Sale)
        .join(Shop, Sale.shop_id == Shop.id)
        .where(Shop.owner == owner, Sale.status == SaleStatus.ISSUED,
               Collection.status == MovementStatus.ACTIVE)).all()
    rows = [{'order_id': _number(sale), 'payment_date': _day(sale.created_at),
             'paid_amount': float(payment.amount), 'payment_method': PAYMENT_CODES[payment.method],
             'collector': sale.created_by} for payment, sale in at_counter]
    rows += [{'order_id': _number(sale), 'payment_date': _day(row.created_at),
              'paid_amount': float(row.amount), 'payment_method': PAYMENT_CODES[row.payment_method],
              'collector': row.collected_by} for row, sale in collected]
    return sorted(rows, key = lambda row: (row['payment_date'], row['order_id']))


def share_collections(
    db: Session,
    owner: str,
    request: Request | None
) -> None:
    '''
        Sends the photo of the shop's payments to SmartDecisions, when the
        shop wants it. With no payment left there is nothing to send: the
        contract asks for at least one row.

        Args:
            db (Session): The database session.
            owner (str): The shop.
            request (Request | None): The incoming request, for the token.
    '''
    rows = collection_rows(db, owner)
    if rows:
        share_if_wanted(db, owner, request,
                        (LIVE_QUEUE_URL, COLLECTIONS_PATH, {'mode': REPLACE, 'rows': rows}))
