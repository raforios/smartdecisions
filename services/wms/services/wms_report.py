'''
    The report of receipts and dispatch orders between two dates, to compare
    with VENDER.

    The documents are taken by VENDER's date (`document_date`), the one both
    sides share; each line says what VENDER sent and what the warehouse did
    with it, placed or taken out, so a difference with VENDER shows on its
    line. The same documents add up by product. The inconsistencies are
    taken by the day they arrived, in the service's zone: a resend may come
    days after its document.
'''
from datetime import date, datetime, time, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from core.db_connection import TIMEZONE
from core.exceptions import InvalidInputError
from core.logger_config import custom_logger as logger
from models.wms_inbound import InboundRequest, Product
from models.wms_integration import Discrepancy
from models.wms_outbound import OutboundOrder
from schemas.wms_direct import DirectKind
from schemas.wms_inbound import LineDifference
from schemas.wms_report import (
    MovementsReport,
    ReportDocument,
    ReportError,
    ReportInconsistency,
    ReportLine,
    ReportProduct,
    ReportQuery
)
from services.wms_inbound import placed_of, units_of
from services.wms_inbound_records import in_scope
from services.wms_members import scoped_warehouses
from services.wms_outbound import line_figures


def _receipt(request: InboundRequest) -> ReportDocument:
    '''
        A receipt with its lines: what came and what was placed.

        Args:
            request (InboundRequest): The receipt.
    '''
    return ReportDocument(
        kind = DirectKind.RECEIPT, document_id = request.id, vender_id = request.vender_id,
        direct = request.direct, initial_load = request.initial_load,
        document_date = request.document_date, warehouse_id = request.warehouse_id,
        vender_warehouse_code = request.vender_warehouse.code,
        supplier_name = request.supplier.name, customer_name = None,
        status = request.status.value, received_at = request.received_at,
        lines = [ReportLine(line_number = line.line_number, sku = line.product.sku,
                            name = line.product.name,
                            lot = line.lot.lot_code if line.lot else None,
                            quantity = units_of(line), quantity_done = placed_of(line))
                 for line in request.lines])


def _order(order: OutboundOrder) -> ReportDocument:
    '''
        An order with its lines: what was asked and what was taken out.

        Args:
            order (OutboundOrder): The order.
    '''
    lines = []
    for line in order.lines:
        asked, taken, _ = line_figures(line)
        lines.append(ReportLine(line_number = line.line_number, sku = line.product.sku,
                                name = line.product.name, lot = line.lot_code,
                                quantity = asked, quantity_done = taken))
    return ReportDocument(
        kind = DirectKind.ORDER, document_id = order.id, vender_id = order.vender_id,
        direct = order.direct, initial_load = False, document_date = order.document_date,
        warehouse_id = order.warehouse_id, vender_warehouse_code = order.vender_warehouse.code,
        supplier_name = order.supplier.name, customer_name = order.customer_name,
        status = order.status.value, received_at = order.received_at, lines = lines)


def _products(documents: list[ReportDocument]) -> list[ReportProduct]:
    '''
        The documents added up by product, by SKU.

        Args:
            documents (list[ReportDocument]): The report's documents.
    '''
    totals: dict[str, ReportProduct] = {}
    for document in documents:
        for line in document.lines:
            total = totals.setdefault(line.sku, ReportProduct(
                sku = line.sku, name = line.name, received = 0, placed = 0, ordered = 0,
                taken = 0))
            if document.kind is DirectKind.RECEIPT:
                total.received = round(total.received + line.quantity, 3)
                total.placed = round(total.placed + line.quantity_done, 3)
            else:
                total.ordered = round(total.ordered + line.quantity, 3)
                total.taken = round(total.taken + line.quantity_done, 3)
    return [totals[sku] for sku in sorted(totals)]


def _inconsistency(
    db: Session,
    row: Discrepancy,
    skus: dict[int, str]
) -> ReportInconsistency:
    '''
        A resend not applied, with its document and its differences.

        Args:
            db (Session): The database session.
            row (Discrepancy): The inconsistency.
            skus (dict[int, str]): Per product id, its SKU.
    '''
    receipt = row.inbound_request_id is not None
    model = InboundRequest if receipt else OutboundOrder
    document_id = row.inbound_request_id if receipt else row.outbound_order_id
    return ReportInconsistency(
        kind = DirectKind.RECEIPT if receipt else DirectKind.ORDER, document_id = document_id,
        vender_id = db.scalar(select(model.vender_id).where(model.id == document_id)),
        reason = row.reason, received_by = row.received_by, received_at = row.received_at,
        differences = [LineDifference(sku = skus[line.product_id], lot = line.lot_code,
                                      quantity_recorded = float(line.quantity_recorded),
                                      quantity_sent = float(line.quantity_sent))
                       for line in row.lines])


def inconsistencies_of(
    db: Session,
    client: str,
    scope: list[int] | None,
    days: tuple[date, date]
) -> list[ReportInconsistency]:
    '''
        The resends not applied that arrived on those days, the oldest first.

        Args:
            db (Session): The database session.
            client (str): The company the token names.
            scope (list[int] | None): The warehouses; None for all of them.
            days (tuple[date, date]): The first and last day.
    '''
    start = datetime.combine(days[0], time.min, tzinfo = TIMEZONE)
    end = datetime.combine(days[1], time.min, tzinfo = TIMEZONE) + timedelta(days = 1)
    query = select(Discrepancy).where(Discrepancy.client == client,
                                      Discrepancy.received_at >= start,
                                      Discrepancy.received_at < end)
    if scope is not None:
        receipts = select(InboundRequest.id).where(in_scope(InboundRequest, scope))
        orders = select(OutboundOrder.id).where(in_scope(OutboundOrder, scope))
        query = query.where(Discrepancy.inbound_request_id.in_(receipts)
                            | Discrepancy.outbound_order_id.in_(orders))
    rows = db.scalars(query.order_by(Discrepancy.received_at, Discrepancy.id)).all()
    products = {product.id: product.sku for product in db.scalars(select(Product).where(
        Product.id.in_({line.product_id for row in rows for line in row.lines})))}
    return [_inconsistency(db, row, products) for row in rows]


def movements_report(
    db: Session,
    client: str,
    query: ReportQuery
) -> MovementsReport:
    '''
        The receipts and orders between two dates, by document and by
        product, with the inconsistencies of those days.

        Args:
            db (Session): The database session.
            client (str): The company the token names.
            query (ReportQuery): The first and last day, by VENDER's date,
                and only this warehouse's when given; for someone working in
                a facility, always one of its own.

        Returns:
            MovementsReport: The documents, the products and the inconsistencies.

        Raises:
            InvalidInputError: DATES_REVERSED when the first day is after the last.
    '''
    days = (query.date_from, query.date_to)
    if days[0] > days[1]:
        raise InvalidInputError(detail = ReportError.DATES_REVERSED.value)
    scope = scoped_warehouses(db, query.warehouse_id)
    documents: list[ReportDocument] = []
    for model, build in ((InboundRequest, _receipt), (OutboundOrder, _order)):
        rows = select(model).where(model.client == client, model.document_date >= days[0],
                                   model.document_date <= days[1])
        if scope is not None:
            rows = rows.where(in_scope(model, scope))
        documents.extend(build(row) for row in db.scalars(rows))
    documents.sort(key = lambda one: (one.document_date, one.received_at, one.document_id))
    message = (f'{client} read the movements report from {days[0]} to {days[1]}: '
               f'{len(documents)} document(s).')
    logger.info(message)
    return MovementsReport(date_from = days[0], date_to = days[1], documents = documents,
                           products = _products(documents),
                           inconsistencies = inconsistencies_of(db, client, scope, days))
