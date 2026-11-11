'''
    The shop's customers.

    Every sale with a buyer remembers it, by its NIT or CI. The customer is
    created only if it did not exist, and then its row is locked while the
    empty fields are filled: two tills selling to the same NIT at the same
    second cannot overwrite each other, and neither can overwrite a correction
    made from the customers screen (`.claude/rules/datos.md`).
'''
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.dialects import postgresql, sqlite
from sqlalchemy.orm import Session

from core.exceptions import RegisterNotFoundError
from core.logger_config import custom_logger as logger
from core.utils import get_current_time_gmt
from models.billing import Shop
from models.billing_sales import Customer
from schemas.billing import BillingError, Buyer
from schemas.billing_customers import CustomerEdit, CustomerOut, CustomersResponse
from services.billing_shop import shop_of

# What a buyer carries that the customer keeps.
REMEMBERED_FIELDS = ('name', 'document_type', 'email')


def remember_customer(
    db: Session,
    owner: str,
    buyer: Buyer,
    invoiced_by: str
) -> None:
    '''
        Creates the buyer as a customer, or fills what the customer lacked.

        Args:
            db (Session): The database session.
            owner (str): The shop.
            buyer (Buyer): The buyer of a sale, with its document.
            invoiced_by (str): Who sold.
    '''
    shop = shop_of(db, owner)
    document = buyer.document.strip()
    stamp = get_current_time_gmt()
    dialect = postgresql if db.get_bind().dialect.name == 'postgresql' else sqlite
    db.execute(dialect.insert(Customer).values(
        shop_id = shop.id, document = document, created_at = stamp, created_by = invoiced_by
    ).on_conflict_do_nothing())
    stored = db.execute(select(Customer).where(
        Customer.shop_id == shop.id, Customer.document == document).with_for_update()
        ).scalar_one()
    for field in REMEMBERED_FIELDS:
        value = getattr(buyer, field)
        if value not in (None, '') and getattr(stored, field) in (None, ''):
            setattr(stored, field, value)
    stored.last_invoiced_at = stamp
    db.flush()

    message = f'Customer {buyer.document} remembered for {owner}.'
    logger.info(message)


def get_customer(
    db: Session,
    owner: str,
    document: str
) -> CustomerOut:
    '''
        One customer, by NIT or CI.

        Args:
            db (Session): The database session.
            owner (str): The shop.
            document (str): The customer's document.

        Returns:
            CustomerOut: The customer.

        Raises:
            RegisterNotFoundError: The shop never sold to that document.
    '''
    return _customer_out(_customer_of(db, shop_of(db, owner), document))


def list_customers(
    db: Session,
    owner: str
) -> CustomersResponse:
    '''
        Every customer of the shop, by document.

        Args:
            db (Session): The database session.
            owner (str): The shop.

        Returns:
            CustomersResponse: The customers.
    '''
    shop = shop_of(db, owner)
    rows = db.execute(select(Customer).where(Customer.shop_id == shop.id)
                      .order_by(Customer.document)).scalars()
    items = [_customer_out(row) for row in rows]
    return CustomersResponse(items = items, total = len(items))


def update_customer(
    db: Session,
    owner: str,
    edit: CustomerEdit,
    updated_by: str
) -> CustomerOut:
    '''
        Corrects a customer: the explicit overwrite a sale never does.

        Args:
            db (Session): The database session.
            owner (str): The shop.
            edit (CustomerEdit): The document and the fields to replace.
            updated_by (str): Who corrects it.

        Returns:
            CustomerOut: The customer as it now stands.

        Raises:
            RegisterNotFoundError: The shop never sold to that document.
    '''
    stored = _customer_of(db, shop_of(db, owner), edit.document)
    for field, value in edit.model_dump(include = set(REMEMBERED_FIELDS),
                                        exclude_unset = True).items():
        setattr(stored, field, value)
    stored.updated_at, stored.updated_by = get_current_time_gmt(), updated_by
    db.flush()

    message = f'Customer {edit.document} corrected by {updated_by} for {owner}.'
    logger.info(message)
    return _customer_out(stored)


def _customer_of(
    db: Session,
    shop: Shop,
    document: str
) -> Customer:
    '''
        One customer of the shop, or CUSTOMER_NOT_FOUND.

        Args:
            db (Session): The database session.
            shop (Shop): The shop.
            document (str): Its NIT or CI.

        Returns:
            Customer: The customer.
    '''
    stored = db.execute(select(Customer).where(
        Customer.shop_id == shop.id, Customer.document == document.strip())
        ).scalar_one_or_none()
    if stored is None:
        raise RegisterNotFoundError(detail = BillingError.CUSTOMER_NOT_FOUND.value)
    return stored


def _iso(stamp: datetime | None) -> str | None:
    '''
        A time as the API returns it.

        Args:
            stamp (datetime | None): The time.

        Returns:
            str | None: ISO, to the second.
    '''
    return stamp.isoformat(timespec = 'seconds') if stamp else None


def _customer_out(stored: Customer) -> CustomerOut:
    '''
        A customer as the API returns it.

        Args:
            stored (Customer): The customer.

        Returns:
            CustomerOut: The customer.
    '''
    return CustomerOut(document = stored.document, document_type = stored.document_type,
                       name = stored.name, email = stored.email,
                       created_at = _iso(stored.created_at), created_by = stored.created_by,
                       last_invoiced_at = _iso(stored.last_invoiced_at),
                       updated_at = _iso(stored.updated_at), updated_by = stored.updated_by)
