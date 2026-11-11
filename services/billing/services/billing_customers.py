'''
    The shop's customers.

    Every invoice remembers its buyer. The customer is created only if it did
    not exist, and then its row is locked while the empty fields are filled:
    two tills invoicing the same NIT at the same second cannot overwrite each
    other, and neither can overwrite a correction made from the customers
    screen.
'''
from typing import Any

from sqlalchemy.orm import Session

from core.exceptions import RegisterNotFoundError
from core.logger_config import custom_logger as logger
from models.billing_records import CUSTOMERS_TABLE, OWNER_KEY
from schemas.billing import BillingError, Buyer
from schemas.billing_customers import CustomerEdit, CustomerOut, CustomersResponse
from services.billing import ensure_item, get_item, now_iso, read_partition, write_item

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
            buyer (Buyer): The buyer of an invoice, with its document.
            invoiced_by (str): Who issued the invoice.
    '''
    document = buyer.document.strip()
    stamp = now_iso()
    ensure_item(db, CUSTOMERS_TABLE, {OWNER_KEY: owner, 'document': document,
                                      'created_at': stamp, 'created_by': invoiced_by})
    stored = get_item(db, CUSTOMERS_TABLE, owner, document, lock = True)
    for field in REMEMBERED_FIELDS:
        value = getattr(buyer, field)
        if value not in (None, '') and stored.get(field) in (None, ''):
            stored[field] = value
    write_item(db, CUSTOMERS_TABLE, {**stored, 'last_invoiced_at': stamp})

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
            RegisterNotFoundError: The shop never invoiced that document.
    '''
    stored = get_item(db, CUSTOMERS_TABLE, owner, document.strip())
    if not stored:
        raise RegisterNotFoundError(detail = BillingError.CUSTOMER_NOT_FOUND.value)
    return _customer_out(stored)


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
    items = [_customer_out(row) for row in read_partition(db,
                                                          CUSTOMERS_TABLE, owner)]
    return CustomersResponse(items = items, total = len(items))


def update_customer(
    db: Session,
    owner: str,
    edit: CustomerEdit,
    updated_by: str
) -> CustomerOut:
    '''
        Corrects a customer: the explicit overwrite an invoice never does.

        Args:
            db (Session): The database session.
            owner (str): The shop.
            edit (CustomerEdit): The document and the fields to replace.
            updated_by (str): Who corrects it.

        Returns:
            CustomerOut: The customer as it now stands.

        Raises:
            RegisterNotFoundError: The shop never invoiced that document.
    '''
    stored = get_customer(db, owner, edit.document)
    changes = edit.model_dump(include = set(REMEMBERED_FIELDS), exclude_unset = True)
    corrected = stored.model_copy(update = {**changes, 'updated_at': now_iso(),
                                            'updated_by': updated_by})
    write_item(db, CUSTOMERS_TABLE, {OWNER_KEY: owner, **corrected.model_dump()})

    message = f'Customer {edit.document} corrected by {updated_by} for {owner}.'
    logger.info(message)
    return corrected


def _customer_out(stored: dict[str, Any]) -> CustomerOut:
    '''
        A stored customer as the API returns it.

        Args:
            stored (dict[str, Any]): The item.

        Returns:
            CustomerOut: The customer.
    '''
    return CustomerOut(**{key: value for key, value in stored.items() if key != OWNER_KEY})
