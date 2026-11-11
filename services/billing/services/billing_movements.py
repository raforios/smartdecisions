'''
    A movement of the shelf, told to SmartDecisions (Rafael, 8-nov-2026).

    Every sale, cancellation, return and purchase moves the shelf and the
    money of its month: the financial analysis gets the month again and the
    commercial one gets today's shelf, both only when the shop wants it.
'''
from sqlalchemy.orm import Session
from fastapi import Request

from schemas.billing_returns import CreditNoteOut
from services.billing_bridge import share_return, share_stock
from services.billing_finance import share_month


def share_movement(
    db: Session,
    owner: str,
    day: str,
    request: Request | None
) -> None:
    '''
        Sends what a movement changed: its month to FINANCE and today's shelf
        to COMMERCIAL.

        Args:
            db (Session): The database session.
            owner (str): The shop.
            day (str): When the movement's money counts, ISO date or timestamp.
            request (Request | None): The incoming request, for the token.
    '''
    share_month(db, owner, day, request)
    share_stock(db, owner, request)


def share_credit_note(
    db: Session,
    owner: str,
    note: CreditNoteOut,
    request: Request | None
) -> None:
    '''
        Sends a credit note —issued, cancelled or its cancellation reverted—
        and the movement it made, on the day it was issued.

        Args:
            db (Session): The database session.
            owner (str): The shop.
            note (CreditNoteOut): The credit note just issued or changed.
            request (Request | None): The incoming request, for the token.
    '''
    share_return(db, owner, note, request)
    share_movement(db, owner, note.issued_at, request)
