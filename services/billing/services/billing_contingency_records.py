'''
    Pharmacy billing: the automatic contingencies on the relational model, as
    the contingency logic (`billing_contingency.py`) reads them.

    A point of sale is in contingency while its row has no `ended_at`; the row
    keeps the CUFD the offline invoices were issued with, the event's
    reception code as soon as the SIN gives it, and the invoices cut off with
    no answer. Ending a contingency closes its row: the history stays.
'''
from datetime import datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from core.utils import get_current_time_gmt
from models.billing import Branch, Cufd, PointOfSale, Shop
from models.billing_columns import stored_time
from models.billing_siat import Contingency, ContingencyUncertainCuf
from schemas.billing_siat import SignificantEvent
from services.billing_shop import point_of_sale_at
from services.billing_siat import siat_stamp
from services.billing_siat_client import Emitter

# The SIAT's own stamp: local time, milliseconds, no zone.
SIAT_STAMP = '%Y-%m-%dT%H:%M:%S.%f'


def open_contingency(
    db: Session,
    owner: str,
    emitter: Emitter
) -> dict[str, Any] | None:
    '''
        The contingency in course at a point of sale, or None.

        Args:
            db (Session): The database session.
            owner (str): The shop.
            emitter (Emitter): Its branch and point of sale.

        Returns:
            dict[str, Any] | None: The contingency record.
    '''
    point = point_of_sale_at(db, owner, emitter.branch, emitter.point_of_sale or 0)
    row = db.execute(select(Contingency).where(
        Contingency.point_of_sale_id == point.id, Contingency.ended_at.is_(None))
        ).scalars().first()
    return _record(owner, point, row) if row else None


def save_contingency(
    db: Session,
    owner: str,
    emitter: Emitter,
    record: dict[str, Any]
) -> dict[str, Any]:
    '''
        Stores a contingency record: a new one opens its row, a known one
        updates it. The CUFD it entered with is one the point of sale got;
        kept now if it was not (the record carries all of it).

        Args:
            db (Session): The database session.
            owner (str): The shop.
            emitter (Emitter): Its branch and point of sale.
            record (dict[str, Any]): The contingency as the logic holds it.

        Returns:
            dict[str, Any]: The record, with its `contingency_id`.
    '''
    point = point_of_sale_at(db, owner, emitter.branch, emitter.point_of_sale or 0)
    row = db.get(Contingency, record['contingency_id']) if record.get('contingency_id') else None
    if row is None:
        if point.cuis is None:
            point.cuis = record['cuis']
            point.cuis_valid_until = datetime.fromisoformat(record['cuis_valid_until'])
        row = Contingency(point_of_sale_id = point.id, cufd_id = _cufd_of(db, point, record).id,
                          event = SignificantEvent(int(record['event'])),
                          started_at = _moment(record['started_at']),
                          last_check_at = _moment(record['last_check_at']))
        db.add(row)
    row.last_check_at = _moment(record['last_check_at'])
    row.event_reception_code = record.get('event_reception_code')
    known = {uncertain.cuf for uncertain in row.uncertain_cufs}
    for cuf in record.get('uncertain_cufs', []):
        if cuf not in known:
            row.uncertain_cufs.append(ContingencyUncertainCuf(cuf = cuf))
            known.add(cuf)
    db.flush()
    record['contingency_id'] = row.id
    return record


def end_contingency(
    db: Session,
    record: dict[str, Any]
) -> None:
    '''
        Closes a contingency: the point of sale is online again.

        Args:
            db (Session): The database session.
            record (dict[str, Any]): The contingency.
    '''
    row = db.get(Contingency, record['contingency_id'])
    row.ended_at = get_current_time_gmt()
    db.flush()


def contingencies_due(
    db: Session,
    checked_before: datetime
) -> list[dict[str, Any]]:
    '''
        Every contingency in course, of every shop, last checked before a
        moment: what the scheduler tries again.

        Args:
            db (Session): The database session.
            checked_before (datetime): The moment.

        Returns:
            list[dict[str, Any]]: The records, each with its `owner`.
    '''
    rows = db.execute(
        select(Contingency, PointOfSale, Shop.owner)
        .join(PointOfSale, Contingency.point_of_sale_id == PointOfSale.id)
        .join(Branch).join(Shop)
        .where(Contingency.ended_at.is_(None), Contingency.last_check_at <= checked_before)
    ).all()
    return [_record(owner, point, row) for row, point, owner in rows]


def _cufd_of(
    db: Session,
    point: PointOfSale,
    record: dict[str, Any]
) -> Cufd:
    '''
        The CUFD a contingency entered with, among those the point of sale got.

        Args:
            db (Session): The database session.
            point (PointOfSale): The point of sale.
            record (dict[str, Any]): The contingency, with its codes.

        Returns:
            Cufd: The CUFD.
    '''
    cufd = db.execute(select(Cufd).where(Cufd.point_of_sale_id == point.id,
                                         Cufd.code == record['cufd'])
                      .order_by(Cufd.id.desc())).scalars().first()
    if cufd is None:
        cufd = Cufd(point_of_sale_id = point.id, code = record['cufd'],
                    control_code = record['control_code'], address = record['address'],
                    valid_until = datetime.fromisoformat(record['cufd_valid_until']))
        db.add(cufd)
        db.flush()
    return cufd


def _record(
    owner: str,
    point: PointOfSale,
    row: Contingency
) -> dict[str, Any]:
    '''
        A contingency as the logic reads it: the codes it entered with and
        its times as the SIAT stamps them.

        Args:
            owner (str): The shop.
            point (PointOfSale): Its point of sale.
            row (Contingency): The contingency.

        Returns:
            dict[str, Any]: The record.
    '''
    return {'contingency_id': row.id, 'owner': owner, 'event': int(row.event),
            'started_at': siat_stamp(_local(row.started_at)),
            'last_check_at': siat_stamp(_local(row.last_check_at)),
            'event_reception_code': row.event_reception_code,
            'uncertain_cufs': [uncertain.cuf for uncertain in row.uncertain_cufs],
            'cuis': point.cuis, 'cuis_valid_until': stored_time(point.cuis_valid_until),
            'cufd': row.cufd.code, 'control_code': row.cufd.control_code,
            'address': row.cufd.address, 'cufd_valid_until': stored_time(row.cufd.valid_until)}


def _local(stamp: datetime) -> datetime:
    '''
        A stored time in the service's zone, the one the SIAT stamps.

        Args:
            stamp (datetime): The time as the column returns it.

        Returns:
            datetime: In the service's zone.
    '''
    return datetime.fromisoformat(stored_time(stamp)).astimezone(get_current_time_gmt().tzinfo)


def _moment(stamp: str) -> datetime:
    '''
        A SIAT stamp back to a moment, in the service's zone.

        Args:
            stamp (str): As the SIAT stamps it.

        Returns:
            datetime: The moment, with its zone.
    '''
    return datetime.strptime(stamp, SIAT_STAMP).replace(tzinfo = get_current_time_gmt().tzinfo)
