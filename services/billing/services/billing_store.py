'''
    BILLING's data access on PostgreSQL.

    The services that have not moved to the relational model keep working
    with the records they always had: dictionaries keyed by the shop
    (`owner`) and a sort key. Two are left: the sales, which
    `billing_sale_records` turns into the relational tables, and the per-shop
    settings the SIAT still reads as documents (step 8 moves them).

    Rules it keeps:

        - The owner is part of every query.
        - A setting is a document: whatever it carries comes back.
        - Nothing here commits: the route's session (GET_DB_TRANSACTION)
          commits once per operation, so a sale, its lots and its till are
          saved together or not at all.
'''
from collections.abc import Callable
from dataclasses import dataclass, field
from types import ModuleType
from typing import Any

from sqlalchemy import event, select
from sqlalchemy.dialects import postgresql, sqlite
from sqlalchemy.orm import Session

from core.logger_config import custom_logger as logger
from models.billing_records import SALES_TABLE, SETTINGS_TABLE
from models.billing_tables import SettingRow

OWNER_KEY = 'owner'
# Where a session keeps what waits for its commit.
AFTER_COMMIT_KEY = 'billing_after_commit'


@dataclass(frozen = True)
class TableShape:
    '''
        How one table's records map to rows.

        `sort_key` is the record's own key as the services know it; the
        rest of the record is the row's document.
    '''
    model: type
    sort_key: str


SHAPES: dict[str, TableShape] = {
    SETTINGS_TABLE: TableShape(SettingRow, 'setting_key')
}


@dataclass
class SortBounds:
    '''
        How a read narrows the sort key of one owner's records: a prefix, or
        a range (`from`, `to`, either may be missing).
    '''
    sort_key: str
    begins_with: str | None = None
    between: dict[str, str] = field(default_factory = dict)


def _shape(table: str) -> TableShape:
    '''
        The shape of a table, by the name the services use.

        Args:
            table (str): The table, by the name the services use.

        Returns:
            TableShape: How its records map to rows.
    '''
    return SHAPES[table]


def to_row(
    table: str,
    record: dict[str, Any]
) -> Any:
    '''
        A record as a row of its table.

        Args:
            table (str): The table, by the name the services use.
            record (dict[str, Any]): The record, with its owner and sort key.

        Returns:
            Any: The model instance, not yet added to a session; what is not
                a key is its document.
    '''
    shape = _shape(table)
    fields = {key: value for key, value in record.items() if value is not None}
    keys = {OWNER_KEY: fields.pop(OWNER_KEY), shape.sort_key: fields.pop(shape.sort_key)}
    return shape.model(**keys, value = fields)


def to_record(
    table: str,
    row: Any
) -> dict[str, Any]:
    '''
        A row as the record the services know, with its sort key.

        Args:
            table (str): The table, by the name the services use.
            row (Any): The model instance.

        Returns:
            dict[str, Any]: The record: its keys and its document.
    '''
    shape = _shape(table)
    return {OWNER_KEY: row.owner, shape.sort_key: getattr(row, shape.sort_key),
            **(row.value or {})}


def _key_filter(
    shape: TableShape,
    sort_value: str
) -> dict[str, Any]:
    '''
        The columns and values that name one record of an owner.

        Args:
            shape (TableShape): The table's shape.
            sort_value (str): The record's own key.

        Returns:
            dict[str, Any]: The key's column and value.
    '''
    return {shape.sort_key: sort_value}


def get_item(
    db: Session,
    table: str,
    owner: str,
    sort_value: str,
    lock: bool = False
) -> dict[str, Any] | None:
    '''
        One record of an owner, or None.

        Args:
            db (Session): The database session.
            table (str): The table, by the name the services use.
            owner (str): The shop.
            sort_value (str): The record's own key.
            lock (bool): Hold the row until the transaction ends, so whoever
                reads it next waits for this change (a counter, a lot).

        Returns:
            dict[str, Any] | None: The record.
    '''
    if table == SALES_TABLE:
        return _sale_records().find_sale(db, owner, sort_value)
    shape = _shape(table)
    query = select(shape.model).filter_by(owner = owner, **_key_filter(shape, sort_value))
    if lock:
        query = query.with_for_update()
    row = db.execute(query).scalar_one_or_none()
    return to_record(table, row) if row is not None else None


def write_item(
    db: Session,
    table: str,
    record: dict[str, Any]
) -> None:
    '''
        Stores a record whole: it replaces whatever the owner had under that key.

        Args:
            db (Session): The database session.
            table (str): The table, by the name the services use.
            record (dict[str, Any]): The record, with its owner and sort key.
    '''
    if table == SALES_TABLE:
        _sale_records().save_sale(db, record[OWNER_KEY], record)
        return
    shape = _shape(table)
    row = to_row(table, record)
    keys = {shape.sort_key: getattr(row, shape.sort_key)}
    existing = db.execute(select(shape.model).filter_by(owner = row.owner, **keys)
                          ).scalar_one_or_none()
    if existing is not None:
        for column in shape.model.__table__.columns.keys():
            setattr(existing, column, getattr(row, column))
    else:
        db.add(row)
    db.flush()


def delete_item(
    db: Session,
    table: str,
    owner: str,
    sort_value: str
) -> None:
    '''
        Removes one record of an owner, if it is there.

        Args:
            db (Session): The database session.
            table (str): The table, by the name the services use.
            owner (str): The shop.
            sort_value (str): The record's own key.
    '''
    shape = _shape(table)
    row = db.execute(select(shape.model).filter_by(
        owner = owner, **_key_filter(shape, sort_value))).scalar_one_or_none()
    if row is not None:
        db.delete(row)
        db.flush()


def read_partition(
    db: Session,
    table: str,
    owner: str,
    bounds: SortBounds | None = None,
    descending: bool = False
) -> list[dict[str, Any]]:
    '''
        Every record of one owner, optionally narrowed on the sort key, in
        sort-key order.

        Args:
            db (Session): The database session.
            table (str): The table, by the name the services use.
            owner (str): The shop.
            bounds (SortBounds | None): A prefix or a range of the sort key.
            descending (bool): Last first when True.

        Returns:
            list[dict[str, Any]]: The records.
    '''
    if table == SALES_TABLE:
        return _sale_records().sales_between(db, owner, bounds.between if bounds else None,
                                             descending)
    shape = _shape(table)
    model = shape.model
    query = select(model).filter_by(owner = owner)
    if bounds and bounds.begins_with:
        query = query.where(_sort_column(shape).startswith(bounds.begins_with, autoescape = True))
    if bounds and bounds.between:
        column = _sort_column(shape)
        if bounds.between.get('from'):
            query = query.where(column >= bounds.between['from'])
        if bounds.between.get('to'):
            query = query.where(column <= bounds.between['to'])
    order = _sort_column(shape)
    query = query.order_by(order.desc() if descending else order)
    records = [to_record(table, row) for row in db.execute(query).scalars()]
    message = f'Read on {table} returned {len(records)} record(s).'
    logger.info(message)
    return records


def _sort_column(shape: TableShape) -> Any:
    '''
        The sort key as a column expression.

        Args:
            shape (TableShape): The table's shape.

        Returns:
            Any: The column expression.
    '''
    return getattr(shape.model, shape.sort_key)


def ensure_item(
    db: Session,
    table: str,
    record: dict[str, Any]
) -> None:
    '''
        Creates a record only if the owner has none under that key, safely
        against a second till doing the same at the same moment.

        Args:
            db (Session): The database session.
            table (str): The table, by the name the services use.
            record (dict[str, Any]): The record to create when missing.
    '''
    row = to_row(table, record)
    model = _shape(table).model
    values = {column: getattr(row, column) for column in model.__table__.columns.keys()
              if getattr(row, column) is not None}
    dialect = postgresql if db.get_bind().dialect.name == 'postgresql' else sqlite
    db.execute(dialect.insert(model).values(**values).on_conflict_do_nothing())
    db.flush()


def take_counter(
    db: Session,
    owner: str,
    counter_key: str
) -> int:
    '''
        Takes the next value of one counter: two tills at the same second
        never get the same number, because the counter row stays locked until
        the transaction that took it ends.

        Args:
            db (Session): The database session.
            owner (str): The shop.
            counter_key (str): Which counter.

        Returns:
            int: The value taken, 1 the first time.
    '''
    ensure_item(db, SETTINGS_TABLE, {OWNER_KEY: owner, 'setting_key': counter_key,
                                     'last_number': 0})
    row = db.execute(select(SettingRow).filter_by(owner = owner, setting_key = counter_key)
                     .with_for_update()).scalar_one()
    taken = int((row.value or {}).get('last_number', 0)) + 1
    row.value = {**(row.value or {}), 'last_number': taken}
    db.flush()
    return taken


def after_commit(
    db: Session,
    action: Callable[[], None]
) -> None:
    '''
        Runs an action once the operation is committed; a rollback drops it.
        What leaves the service —a message to SmartDecisions, a mail to the
        buyer— goes only for what was saved.

        Args:
            db (Session): The session of the operation.
            action (Callable[[], None]): What to do after the commit; it gets
                no session, the operation's is finished by then.
    '''
    if AFTER_COMMIT_KEY not in db.info:
        db.info[AFTER_COMMIT_KEY] = []
        event.listen(db, 'after_commit', _run_after_commit)
        event.listen(db, 'after_rollback', _drop_after_commit)
    db.info[AFTER_COMMIT_KEY].append(action)


def _run_after_commit(db: Session) -> None:
    '''
        Runs what the session held, now that it is committed.

        Args:
            db (Session): The session just committed.
    '''
    actions, db.info[AFTER_COMMIT_KEY] = db.info.get(AFTER_COMMIT_KEY, []), []
    for action in actions:
        action()


def _drop_after_commit(db: Session) -> None:
    '''
        Forgets what the session held: the operation was rolled back.

        Args:
            db (Session): The session just rolled back.
    '''
    dropped = db.info.get(AFTER_COMMIT_KEY, [])
    if dropped:
        message = f'{len(dropped)} action(s) dropped with the rollback.'
        logger.info(message)
    db.info[AFTER_COMMIT_KEY] = []


def _sale_records() -> ModuleType:
    '''
        The sales' own records: sales live on the relational model, and the
        services that still read them here get them from there.

        Returns:
            ModuleType: `services.billing_sale_records`.
    '''
    # Imported here: the sale records build on the modules that import this one.
    from services import billing_sale_records  # pylint: disable=import-outside-toplevel
    return billing_sale_records
