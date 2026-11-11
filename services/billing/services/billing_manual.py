'''
    Manual contingency invoices: the CAFCs a shop holds, the contingencies it
    issued on paper, the transcription of each paper invoice and the sending
    to the SIN.

    A transcribed invoice is a sale like any other — it takes its units out
    of the shelf and the buyer goes into the customer master — except that it
    takes no till, since its cash was counted when the till closed (a
    difference is explained in the closing note, Rafael, 30-oct-2026), and
    that it charges what the paper says. Its invoice carries the paper's
    number and moment, the CAFC, and the CUFD in force when the contingency
    began.

    Sending follows the SIN's order for paper invoices (its page on manual
    contingency invoices, `docs/siat/SIAT.md`): a new CUFD, the event — one
    per CAFC —, then the packages with the CAFC, all within 72 hours. The
    packages go through the same path as an automatic contingency's.

    Stored in `billing_settings`:

    | setting_key              | What                                       |
    |--------------------------|--------------------------------------------|
    | siat#cafc#<cafc>         | A CAFC, its range and the numbers used     |
    | siat#manual#<id>         | A manual contingency and its transcriptions|
'''
from datetime import datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from core.exceptions import (
    InvalidInputError,
    RegisterAlreadyExistsError,
    RegisterNotFoundError
)
from core.logger_config import custom_logger as logger
from core.utils import get_current_time_gmt
from models.billing_records import OWNER_KEY, SALES_TABLE, SETTINGS_TABLE, SETTING_SORT_KEY
from models.billing_siat import Cafc
from schemas.billing import SaleLineIn, SaleNoteIn, SaleNoteOut
from schemas.billing_manual import (
    CafcIn,
    CafcOut,
    CafcsResponse,
    ManualContingenciesResponse,
    ManualContingencyIn,
    ManualContingencyOut,
    ManualContingencyStatus,
    ManualError,
    ManualInvoiceIn
)
from schemas.billing_siat import RecoveryOut, SiatCodesOut
from services import billing_siat_packages as packages
from services.billing import document_id, get_settings, now_iso, write_item
from services.billing_store import SortBounds, get_item, read_partition
from services.billing_contingency import register_event_once, send_batch
from services.billing_invoicing import CONTINGENCY_CODES, ManualIssue
from services.billing_sales import PaperSale, issue_sale
from services.billing_siat import siat_stamp
from services.billing_shop import shop_of
from services.billing_siat_codes import codes_at, emitter_for

MANUAL_PREFIX = 'siat#manual#'


def register_cafc(
    db: Session,
    owner: str,
    cafc: CafcIn
) -> CafcOut:
    '''
        Keeps a CAFC the SIN authorized, with its range of numbers.

        Args:
            db (Session): The database session.
            owner (str): The shop.
            cafc (CafcIn): The code and its range.

        Returns:
            CafcOut: The CAFC, with no number used yet.

        Raises:
            RegisterAlreadyExistsError: The CAFC is already registered.
    '''
    if _cafc_record(db, owner, cafc.cafc):
        raise RegisterAlreadyExistsError(detail = ManualError.CAFC_ALREADY_REGISTERED.value)
    row = Cafc(shop_id = shop_of(db, owner).id, code = cafc.cafc,
               first_number = cafc.first_number, last_number = cafc.last_number)
    db.add(row)
    db.flush()
    return CafcOut(**_cafc_record(db, owner, cafc.cafc))


def list_cafcs(
    db: Session,
    owner: str
) -> CafcsResponse:
    '''
        The shop's CAFCs.

        Args:
            db (Session): The database session.
            owner (str): The shop.

        Returns:
            CafcsResponse: Every CAFC, with the numbers used.
    '''
    rows = db.execute(select(Cafc.code).where(Cafc.shop_id == shop_of(db, owner).id)
                      .order_by(Cafc.code)).scalars()
    return CafcsResponse(items = [CafcOut(**_cafc_record(db, owner, code)) for code in rows])


def open_manual_contingency(
    db: Session,
    owner: str,
    contingency: ManualContingencyIn,
    created_by: str
) -> ManualContingencyOut:
    '''
        Opens a contingency during which the shop issued paper invoices, with
        the codes in force when it began.

        Args:
            db (Session): The database session.
            owner (str): The shop.
            contingency (ManualContingencyIn): Its CAFC, event and window.
            created_by (str): Who opens it.

        Returns:
            ManualContingencyOut: The contingency, ready for transcriptions.

        Raises:
            RegisterNotFoundError: The CAFC is not registered.
            InvalidInputError: CUFD_NOT_KEPT, no CUFD kept covers its start.
    '''
    if not _cafc_record(db, owner, contingency.cafc):
        raise RegisterNotFoundError(detail = ManualError.CAFC_NOT_FOUND.value)
    started = _local(contingency.started_at)
    codes = codes_at(db, owner, started.isoformat())
    if codes is None:
        raise InvalidInputError(detail = ManualError.CUFD_NOT_KEPT.value)
    record = {
        OWNER_KEY: owner, SETTING_SORT_KEY: f'{MANUAL_PREFIX}{document_id()}',
        'cafc': contingency.cafc, 'event': int(contingency.event),
        'started_at': siat_stamp(started), 'ended_at': siat_stamp(_local(contingency.ended_at)),
        'status': ManualContingencyStatus.OPEN.value, 'sale_ids': [],
        'created_by': created_by, 'created_at': now_iso(),
        **codes.model_dump(include = set(CONTINGENCY_CODES))
    }
    write_item(db, SETTINGS_TABLE, record)
    message = f'{owner}: {created_by} opened a manual contingency with CAFC {contingency.cafc}.'
    logger.info(message)
    return _contingency_out(record)


def list_manual_contingencies(
    db: Session,
    owner: str
) -> ManualContingenciesResponse:
    '''
        The shop's manual contingencies, newest first.

        Args:
            db (Session): The database session.
            owner (str): The shop.

        Returns:
            ManualContingenciesResponse: Every one, open or sent.
    '''
    rows = _settings_with_prefix(db, owner, MANUAL_PREFIX)
    return ManualContingenciesResponse(items = [_contingency_out(row) for row in reversed(rows)])


def transcribe_invoice(
    db: Session,
    owner: str,
    contingency_id: str,
    paper: ManualInvoiceIn,
    created_by: str
) -> SaleNoteOut:
    '''
        Transcribes one paper invoice into its contingency: a sale whose
        invoice waits offline for the sending.

        Args:
            db (Session): The database session.
            owner (str): The shop.
            contingency_id (str): The manual contingency.
            paper (ManualInvoiceIn): What the paper invoice says.
            created_by (str): Who transcribes it.

        Returns:
            SaleNoteOut: The sale, with its invoice offline.

        Raises:
            RegisterNotFoundError: No such contingency or CAFC.
            InvalidInputError: The contingency was sent, the shop does not
                invoice, the number is outside the CAFC or already
                transcribed, the moment falls outside the event, or any
                refusal of a sale.
    '''
    record = _open_contingency(db, owner, contingency_id)
    if not get_settings(db, owner).invoicing_enabled:
        raise InvalidInputError(detail = ManualError.INVOICING_DISABLED.value)
    cafc = _cafc_record(db, owner, record['cafc'])
    if cafc is None:
        raise RegisterNotFoundError(detail = ManualError.CAFC_NOT_FOUND.value)
    if not cafc['first_number'] <= paper.number <= cafc['last_number']:
        raise InvalidInputError(detail = ManualError.NUMBER_OUTSIDE_CAFC.value)
    if paper.number in cafc['used_numbers']:
        raise InvalidInputError(detail = ManualError.NUMBER_ALREADY_TRANSCRIBED.value)
    issued = _local(paper.issued_at)
    if not _stamped(record['started_at']) <= issued <= _stamped(record['ended_at']):
        raise InvalidInputError(detail = ManualError.ISSUED_OUTSIDE_EVENT.value)

    note = SaleNoteIn(buyer = paper.buyer, payment_method = paper.payment_method,
                      payments = paper.payments, card_number = paper.card_number,
                      lines = [SaleLineIn(sku = line.sku, quantity = line.quantity)
                               for line in paper.lines])
    sale = issue_sale(db, owner, note, created_by, PaperSale(
        issue = ManualIssue(number = paper.number, issued_at = issued, cafc = record['cafc']),
        codes = _contingency_codes(db, owner, record),
        prices = {line.sku: line.unit_price for line in paper.lines}
    ))
    record['sale_ids'].append(sale.sale_id)
    write_item(db, SETTINGS_TABLE, record)
    return sale


def send_manual_contingency(
    db: Session,
    owner: str,
    contingency_id: str
) -> RecoveryOut:
    '''
        Sends the transcribed invoices of a manual contingency to the SIN:
        a new CUFD, the event with the CUFD of the contingency, and the
        packages with the CAFC.

        Args:
            db (Session): The database session.
            owner (str): The shop.
            contingency_id (str): The manual contingency.

        Returns:
            RecoveryOut: What was sent; `recovered` False while the SIN is away.

        Raises:
            RegisterNotFoundError: No such contingency.
            InvalidInputError: It was sent already, it has nothing to send, or
                the SIN refused the event.
            ServiceUnavailableError: The SIN went away halfway.
    '''
    record = _open_contingency(db, owner, contingency_id)
    if not record['sale_ids']:
        raise InvalidInputError(detail = ManualError.NOTHING_TO_SEND.value)
    if not packages.verify_communication():
        return RecoveryOut(recovered = False)

    emitter = emitter_for(db, owner)
    codes = register_event_once(db, owner, record, record['ended_at'])
    write_item(db, SETTINGS_TABLE, record)

    sales = _sales_by_number(db, owner, record['sale_ids'])
    receipts = [send_batch(db, owner, (emitter, codes, record),
                           sales[start:start + packages.MAX_PACKAGE_INVOICES])
                for start in range(0, len(sales), packages.MAX_PACKAGE_INVOICES)]
    record['status'] = ManualContingencyStatus.SENT.value
    write_item(db, SETTINGS_TABLE, record)

    message = (f'{owner} sent manual contingency {contingency_id}: event '
               f'{record["event_reception_code"]}, {len(sales)} invoice(s).')
    logger.info(message)
    return RecoveryOut(recovered = True, event_reception_code = record['event_reception_code'],
                       packages = receipts, invoices_sent = len(sales),
                       invoices_observed = sum(len(receipt.observed) for receipt in receipts))


def _open_contingency(
    db: Session,
    owner: str,
    contingency_id: str
) -> dict[str, Any]:
    '''
        A manual contingency still taking transcriptions.

        Args:
            db (Session): The database session.
            owner (str): The shop.
            contingency_id (str): The contingency.

        Raises:
            RegisterNotFoundError: No such contingency in this shop.
            InvalidInputError: It was sent already.
    '''
    record = get_item(db, SETTINGS_TABLE, owner, f'{MANUAL_PREFIX}{contingency_id}')
    if not record:
        raise RegisterNotFoundError(detail = ManualError.MANUAL_CONTINGENCY_NOT_FOUND.value)
    if record['status'] != ManualContingencyStatus.OPEN.value:
        raise InvalidInputError(detail = ManualError.MANUAL_CONTINGENCY_SENT.value)
    return record


def _contingency_codes(
    db: Session,
    owner: str,
    record: dict[str, Any]
) -> SiatCodesOut:
    '''
        The codes a manual contingency kept, for the shop's point of sale.

        Args:
            db (Session): The database session.
            owner (str): The shop.
            record (dict[str, Any]): The contingency as stored.
    '''
    emitter = emitter_for(db, owner)
    return SiatCodesOut(branch = emitter.branch, point_of_sale = emitter.point_of_sale or 0,
                        **{field: record[field] for field in CONTINGENCY_CODES})


def _cafc_record(
    db: Session,
    owner: str,
    cafc: str
) -> dict[str, Any] | None:
    '''
        A CAFC of the shop with the numbers its transcribed invoices used,
        or None.

        Args:
            db (Session): The database session.
            owner (str): The shop.
            cafc (str): The CAFC code.

        Returns:
            dict[str, Any] | None: The CAFC as `CafcOut` reads it.
    '''
    row = db.execute(select(Cafc).where(Cafc.shop_id == shop_of(db, owner).id,
                                        Cafc.code == cafc)).scalar_one_or_none()
    if row is None:
        return None
    # The numbers used are not stored: they are the invoices of this CAFC.
    used = sorted(int(sale['invoice']['number']) for sale in read_partition(db, SALES_TABLE, owner)
                  if (sale.get('invoice') or {}).get('cafc') == cafc)
    return {'cafc': row.code, 'first_number': row.first_number, 'last_number': row.last_number,
            'used_numbers': used, 'registered_at': row.created_at.isoformat(timespec = 'seconds')}


def _settings_with_prefix(
    db: Session,
    owner: str,
    prefix: str
) -> list[dict[str, Any]]:
    '''
        The shop's settings rows under one prefix, in key order.

        Args:
            db (Session): The database session.
            owner (str): The shop.
            prefix (str): The sort-key prefix.
    '''
    return read_partition(db, SETTINGS_TABLE, owner,
                          bounds = SortBounds(sort_key = SETTING_SORT_KEY, begins_with = prefix))


def _sales_by_number(
    db: Session,
    owner: str,
    sale_ids: list[str]
) -> list[dict[str, Any]]:
    '''
        The transcribed sales, by invoice number: a package goes in the order
        the paper invoices were numbered.

        Args:
            db (Session): The database session.
            owner (str): The shop.
            sale_ids (list[str]): The sales.
    '''
    sales = [get_item(db, SALES_TABLE, owner, sale_id) for sale_id in sale_ids]
    return sorted((sale for sale in sales if sale),
                  key = lambda sale: int(sale['invoice']['number']))


def _contingency_out(record: dict[str, Any]) -> ManualContingencyOut:
    '''
        A stored manual contingency as the DTO.

        Args:
            record (dict[str, Any]): The contingency as stored.
    '''
    return ManualContingencyOut(contingency_id = record[SETTING_SORT_KEY][len(MANUAL_PREFIX):],
                                **{field: record.get(field) for field in (
                                    'cafc', 'event', 'started_at', 'ended_at', 'cufd', 'status',
                                    'sale_ids', 'event_reception_code', 'created_by',
                                    'created_at')})


def _local(moment: datetime) -> datetime:
    '''
        A moment in the service's zone, the one every SIAT stamp is written in.

        Args:
            moment (datetime): A moment in any timezone.
    '''
    zone = get_current_time_gmt().tzinfo
    return (moment.replace(tzinfo = zone) if moment.tzinfo is None
            else moment.astimezone(zone))


def _stamped(stamp: str) -> datetime:
    '''
        A SIAT stamp, which carries no zone, as a moment in the service's zone.

        Args:
            stamp (str): A SIN timestamp.
    '''
    return _local(datetime.fromisoformat(stamp))
