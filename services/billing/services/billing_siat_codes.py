'''
    The codes and catalogues a shop needs from the SIN before it invoices.

    The CUIS lives on its point of sale and every CUFD obtained is a row of
    `billing_cufds`; the catalogues are still in `billing_settings` until
    they move. A CUIS is asked for once a year and a CUFD once
    a day; asking the tax office on every invoice would make each sale wait on
    a service we do not control.

    The CUFDs replaced in the last days are kept beside the one in force:
    manual contingency invoices are transcribed with the CUFD that was in
    force when the contingency began, which may have been replaced since.

'''
from datetime import datetime, timedelta
from typing import Any, Final

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from core.exceptions import InvalidInputError, RegisterNotFoundError
from core.logger_config import custom_logger as logger
from core.utils import get_current_time_gmt, load_parameters
from models.billing import Cufd, PointOfSale
from models.billing_columns import stored_time
from models.billing_records import OWNER_KEY, SETTINGS_TABLE, SETTING_SORT_KEY
from schemas.billing import BillingError
from schemas.billing_siat import (
    CatalogOut,
    CatalogSummary,
    CatalogsSyncResponse,
    SiatCatalog,
    SiatCodesOut
)
from services import billing_siat_client as siat_client
from services.billing import get_settings, now_iso, write_item
from services.billing_shop import point_of_sale_at
from services.billing_store import get_item
from services.billing_siat_client import Emitter

CATALOG_PREFIX = 'siat#catalog#'

# BILLING_CUFD_STRETCH_HOURS: how long the norm stretches a CUFD when the SIN
# cannot issue the next one.
PARAMETERS = load_parameters({'BILLING_CUFD_HISTORY_DAYS': int,
                              'BILLING_CUFD_STRETCH_HOURS': int})

# The fields of one CUFD, kept together in the history.
_CUFD_FIELDS: Final[tuple[str, ...]] = ('cufd', 'control_code', 'cufd_valid_until', 'address',
                                        'cufd_obtained_at')


def emitter_for(
    db: Session,
    owner: str
) -> Emitter:
    '''
        Who issues, as the shop's settings say.

        Args:
            db (Session): The database session.
            owner (str): The shop.

        Returns:
            Emitter: Its NIT, branch and point of sale.

        Raises:
            RegisterNotFoundError: The shop has not been set up.
            InvalidInputError: The shop has no NIT, and nothing can be asked
                of the tax office without one.
    '''
    settings = get_settings(db, owner)
    if not settings.document:
        raise InvalidInputError(detail = BillingError.SIAT_ISSUER_INCOMPLETE.value)
    return Emitter(nit = settings.document, branch = settings.branch,
                   point_of_sale = settings.point_of_sale)


def _moment(stamp: str) -> datetime:
    '''
        A timestamp as the SIAT writes it, in the service's zone when it has
        none.

        Args:
            stamp (str): ISO 8601.

        Returns:
            datetime: Aware of its zone.
    '''
    moment = datetime.fromisoformat(stamp)
    # The SIAT stamps its validity with the Bolivian offset; one without it is
    # read in the same zone rather than refused.
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo = get_current_time_gmt().tzinfo)
    return moment


def _expired(valid_until: str | None) -> bool:
    '''
        Whether a code is missing or past its validity.

        Args:
            valid_until (str | None): As the SIAT returned it.

        Returns:
            bool: True when it has to be asked for again.
    '''
    return not valid_until or _moment(valid_until) <= get_current_time_gmt()


def current_codes(
    db: Session,
    owner: str,
    force_cufd: bool = False
) -> SiatCodesOut:
    '''
        The CUIS and CUFD in force, asking the tax office only for the ones
        that are missing or expired.

        Args:
            db (Session): The database session.
            owner (str): The shop.
            force_cufd (bool): Ask for a new CUFD even if one is in force —
                what the SIN asks for before registering a significant event.

        Returns:
            SiatCodesOut: The codes in force.

        Raises:
            ServiceUnavailableError: The SIAT is unreachable.
            InvalidInputError: The tax office refused, or the shop has no NIT.
    '''
    emitter = emitter_for(db, owner)
    point = point_of_sale_at(db, owner, emitter.branch, emitter.point_of_sale or 0)
    stored = _stored(db, point)

    renewed = obtained = False
    if _expired(stored.get('cuis_valid_until')):
        cuis = siat_client.request_cuis(emitter)
        stored.update(cuis = cuis.cuis, cuis_valid_until = cuis.valid_until, cufd = None)
        renewed = True
    if force_cufd or _expired(stored.get('cufd_valid_until')) or not stored.get('cufd'):
        cufd = siat_client.request_cufd(emitter, stored['cuis'])
        stored.update(cufd = cufd.cufd, control_code = cufd.control_code,
                      cufd_valid_until = cufd.valid_until, address = cufd.address)
        renewed = obtained = True

    codes = _codes_out(emitter, stored)
    if renewed:
        point.cuis, point.cuis_valid_until = stored['cuis'], _moment(stored['cuis_valid_until'])
        if obtained:
            # A CUFD replaced stays: a paper invoice is transcribed with the
            # one in force when its contingency began.
            _forget_old_cufds(db, point)
            db.add(Cufd(point_of_sale_id = point.id, code = stored['cufd'],
                        control_code = stored['control_code'], address = stored['address'],
                        valid_until = _moment(stored['cufd_valid_until'])))
        db.flush()
        message = (f'SIAT codes renewed for {owner} at branch {emitter.branch}, point of sale '
                   f'{emitter.point_of_sale or 0}.')
        logger.info(message)
    return codes


def last_codes(
    db: Session,
    owner: str
) -> SiatCodesOut | None:
    '''
        The codes last stored, without asking the tax office — what an offline
        invoice is issued with when the SIN cannot give a new CUFD.

        The norm stretches a CUFD to 72 hours when the SIN cannot issue the
        next one; past that, there is nothing to issue with.

        Args:
            db (Session): The database session.
            owner (str): The shop.

        Returns:
            SiatCodesOut | None: The codes, or None when there are none usable.
    '''
    emitter = emitter_for(db, owner)
    stored = _stored(db, point_of_sale_at(db, owner, emitter.branch, emitter.point_of_sale or 0))
    if not stored.get('cufd') or not stored.get('cufd_valid_until'):
        return None
    stretched = (_moment(stored['cufd_valid_until'])
                 + timedelta(hours = PARAMETERS['BILLING_CUFD_STRETCH_HOURS'])).isoformat()
    return None if _expired(stretched) else _codes_out(emitter, stored)


def codes_at(
    db: Session,
    owner: str,
    moment: str
) -> SiatCodesOut | None:
    '''
        The codes as they were at a past moment: the CUIS in force and the
        CUFD the shop was issuing with then — the latest obtained before it.

        Args:
            db (Session): The database session.
            owner (str): The shop.
            moment (str): ISO 8601, with its offset.

        Returns:
            SiatCodesOut | None: The codes, or None when no CUFD kept covers
                that moment.
    '''
    emitter = emitter_for(db, owner)
    stored = _stored(db, point_of_sale_at(db, owner, emitter.branch, emitter.point_of_sale or 0))
    when = _moment(moment)
    earlier = [entry for entry in stored.get('cufd_history', []) + _cufd_entry(stored)
               if entry.get('cufd_obtained_at') and _moment(entry['cufd_obtained_at']) <= when]
    if not earlier:
        return None
    entry = max(earlier, key = lambda one: _moment(one['cufd_obtained_at']))
    stretch = timedelta(hours = PARAMETERS['BILLING_CUFD_STRETCH_HOURS'])
    if when > _moment(entry['cufd_valid_until']) + stretch:
        return None
    return _codes_out(emitter, {**stored, **entry})


def _cufd_entry(stored: dict[str, Any]) -> list[dict[str, Any]]:
    '''
        The CUFD of a codes item, as one history entry; none when it has
        no CUFD.

        Args:
            stored (dict[str, Any]): The codes as stored.
    '''
    return [{field: stored.get(field) for field in _CUFD_FIELDS}] if stored.get('cufd') else []


def _forget_old_cufds(
    db: Session,
    point: PointOfSale
) -> None:
    '''
        Drops the CUFDs of a point of sale obtained before the days the
        history keeps (`BILLING_CUFD_HISTORY_DAYS`), when a new one arrives.

        Args:
            db (Session): The database session.
            point (PointOfSale): The point of sale.
    '''
    since = get_current_time_gmt() - timedelta(days = PARAMETERS['BILLING_CUFD_HISTORY_DAYS'])
    db.execute(delete(Cufd).where(Cufd.point_of_sale_id == point.id, Cufd.created_at < since))


def _stored(
    db: Session,
    point: PointOfSale
) -> dict[str, Any]:
    '''
        The codes of a point of sale as the logic reads them: its CUIS, the
        last CUFD it obtained and the ones replaced in the days kept.

        Args:
            db (Session): The database session.
            point (PointOfSale): The point of sale.

        Returns:
            dict[str, Any]: The codes; empty fields when it has none yet.
    '''
    cufds = [{'cufd': row.code, 'control_code': row.control_code, 'address': row.address,
              'cufd_valid_until': stored_time(row.valid_until),
              'cufd_obtained_at': stored_time(row.created_at)}
             for row in db.execute(select(Cufd).where(Cufd.point_of_sale_id == point.id)
                                   .order_by(Cufd.id.desc())).scalars()]
    stored: dict[str, Any] = {'cuis': point.cuis,
                              'cuis_valid_until': stored_time(point.cuis_valid_until)}
    if cufds:
        stored.update(cufds[0], cufd_history = cufds[1:])
    return stored


def _codes_out(
    emitter: Emitter,
    stored: dict[str, Any]
) -> SiatCodesOut:
    '''
        The stored codes as the DTO.

        Args:
            emitter (Emitter): Who is issuing.
            stored (dict[str, Any]): The codes item.

        Returns:
            SiatCodesOut: The codes.
    '''
    return SiatCodesOut(branch = emitter.branch, point_of_sale = emitter.point_of_sale or 0,
                        **{field: stored[field] for field in (
                            'cuis', 'cuis_valid_until', 'cufd', 'control_code',
                            'cufd_valid_until', 'address')})


def sync_catalogs(
    db: Session,
    owner: str
) -> CatalogsSyncResponse:
    '''
        Brings every catalogue from the tax office and stores it.

        Args:
            db (Session): The database session.
            owner (str): The shop.

        Returns:
            CatalogsSyncResponse: How many rows each catalogue brought.

        Raises:
            ServiceUnavailableError: The SIAT is unreachable.
            InvalidInputError: The tax office refused, or the shop has no NIT.
    '''
    emitter = emitter_for(db, owner)
    cuis = current_codes(db, owner).cuis
    synced_at = now_iso()
    summaries: list[CatalogSummary] = []
    for catalog in SiatCatalog:
        entries = siat_client.sync_catalog(emitter, cuis, catalog)
        write_item(db, SETTINGS_TABLE, {
            OWNER_KEY: owner, SETTING_SORT_KEY: f'{CATALOG_PREFIX}{catalog.name}',
            **CatalogOut(catalog = catalog, synced_at = synced_at,
                         entries = entries).model_dump(mode = 'json')
        })
        summaries.append(CatalogSummary(catalog = catalog, entries = len(entries)))

    message = f'{len(summaries)} SIAT catalogue(s) synchronised for {owner}.'
    logger.info(message)
    return CatalogsSyncResponse(synced_at = synced_at, catalogs = summaries)


def get_catalog(
    db: Session,
    owner: str,
    catalog: SiatCatalog
) -> CatalogOut:
    '''
        One stored catalogue.

        Args:
            db (Session): The database session.
            owner (str): The shop.
            catalog (SiatCatalog): Which catalogue.

        Returns:
            CatalogOut: The catalogue as last synchronised.

        Raises:
            RegisterNotFoundError: It has never been synchronised.
    '''
    stored = get_item(db, SETTINGS_TABLE, owner, f'{CATALOG_PREFIX}{catalog.name}')
    if not stored:
        raise RegisterNotFoundError(detail = BillingError.CATALOG_NOT_SYNCED.value)
    return CatalogOut(catalog = stored['catalog'], synced_at = stored['synced_at'],
                      entries = stored['entries'])
