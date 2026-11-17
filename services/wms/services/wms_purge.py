'''
    Deleting what is still being built (Rafael, 14-nov-2026): a warehouse
    being built goes at once with everything inside (aisles, elements, their
    levels, the stock placed there in tests and its movements); its archived
    kárdex, from when it was in use, stays with its row. The receipts placed
    and the orders set aside only there were tests too, and go with it
    (Rafael, 16-nov-2026). A facility goes with its warehouses, archive
    included, when none of them is in use. A warehouse in use is never
    deleted.
'''
from sqlalchemy import delete, or_, select
from sqlalchemy.orm import Session

from core.exceptions import InvalidInputError
from core.logger_config import custom_logger as logger
from models.wms import Facility, FacilityMember, Warehouse
from models.wms_history import LayoutVersion
from models.wms_inbound import InboundLine, InboundRequest
from models.wms_layout import Aisle, Element, ElementLevel, WarehousePlan
from models.wms_layout_history import WarehouseLayoutVersion
from models.wms_outbound import OutboundLine, OutboundOrder, Reservation
from models.wms_stock import ArchivedMovement, Movement, Vehicle
from schemas.wms import WarehouseStatus, WmsError


def purge_levels(
    db: Session,
    level_ids: list[int]
) -> None:
    '''
        Drops the movements and reservations of some locations, so the
        locations themselves can go. Only for what is being built: the
        kárdex of a warehouse in use is never erased.

        Args:
            db (Session): The database session.
            level_ids (list[int]): The locations.
    '''
    if not level_ids:
        return
    db.execute(delete(Movement).where(or_(Movement.from_level_id.in_(level_ids),
                                          Movement.to_level_id.in_(level_ids))))
    db.execute(delete(Reservation).where(Reservation.level_id.in_(level_ids)))
    db.flush()


def _only_here(
    pairs: list[tuple[int, int]],
    level_ids: list[int]
) -> list[int]:
    '''
        The documents whose every location is among these.

        Args:
            pairs (list[tuple[int, int]]): Each document with one of its locations.
            level_ids (list[int]): The locations that go.
    '''
    inside = set(level_ids)
    touched = {document for document, level in pairs if level in inside}
    elsewhere = {document for document, level in pairs if level not in inside}
    return sorted(touched - elsewhere)


def _drop_test_documents(
    db: Session,
    level_ids: list[int]
) -> tuple[list[int], list[int]]:
    '''
        Which receipts were placed and which orders were set aside only in
        these locations: tests of a warehouse being built.

        Args:
            db (Session): The database session.
            level_ids (list[int]): The locations that go.

        Returns:
            tuple[list[int], list[int]]: The receipts and the orders.
    '''
    placed = db.execute(select(InboundLine.request_id, Movement.to_level_id)
                        .join(Movement, Movement.inbound_line_id == InboundLine.id)
                        .where(Movement.to_level_id.is_not(None))).all()
    reserved = db.execute(select(OutboundLine.order_id, Reservation.level_id)
                          .join(Reservation, Reservation.line_id == OutboundLine.id)).all()
    return (_only_here([tuple(row) for row in placed], level_ids),
            _only_here([tuple(row) for row in reserved], level_ids))


def _delete_documents(
    db: Session,
    receipts: list[int],
    orders: list[int]
) -> None:
    '''
        Deletes those receipts and orders with their lines, once their
        movements and reservations are gone.

        Args:
            db (Session): The database session.
            receipts (list[int]): The receipts.
            orders (list[int]): The orders.
    '''
    lines = select(OutboundLine.id).where(OutboundLine.order_id.in_(orders))
    db.execute(delete(Reservation).where(Reservation.line_id.in_(lines)))
    db.execute(delete(OutboundLine).where(OutboundLine.order_id.in_(orders)))
    db.execute(delete(OutboundOrder).where(OutboundOrder.id.in_(orders)))
    db.execute(delete(InboundLine).where(InboundLine.request_id.in_(receipts)))
    db.execute(delete(InboundRequest).where(InboundRequest.id.in_(receipts)))
    db.flush()


def purge_inside(
    db: Session,
    warehouse: Warehouse
) -> None:
    '''
        Empties a warehouse being built: its stock, movements, elements,
        aisles, plan and the history of its layout, and the receipts and
        orders that were only there.

        Args:
            db (Session): The database session.
            warehouse (Warehouse): The warehouse.

        Raises:
            InvalidInputError: WAREHOUSE_IN_USE.
    '''
    if warehouse.status is WarehouseStatus.IN_USE:
        raise InvalidInputError(detail = WmsError.WAREHOUSE_IN_USE.value)
    element_ids = list(db.scalars(select(Element.id).where(Element.warehouse_id == warehouse.id)))
    level_ids = list(db.scalars(select(ElementLevel.id)
                                .where(ElementLevel.element_id.in_(element_ids))))
    receipts, orders = _drop_test_documents(db, level_ids)
    purge_levels(db, level_ids)
    _delete_documents(db, receipts, orders)
    for model in (Element, Aisle, WarehousePlan, WarehouseLayoutVersion):
        for row in db.scalars(select(model).where(model.warehouse_id == warehouse.id)):
            db.delete(row)
    db.flush()


def delete_facility(
    db: Session,
    facility: Facility,
    user: str
) -> None:
    '''
        Deletes a facility with its warehouses, when none of them is in use.

        Args:
            db (Session): The database session.
            facility (Facility): The facility.
            user (str): Who deletes it.

        Raises:
            InvalidInputError: FACILITY_IN_USE.
    '''
    warehouses = list(db.scalars(select(Warehouse)
                                 .where(Warehouse.facility_id == facility.id)))
    if any(one.is_active and one.status is WarehouseStatus.IN_USE for one in warehouses):
        raise InvalidInputError(detail = WmsError.FACILITY_IN_USE.value)
    for warehouse in warehouses:
        warehouse.status = WarehouseStatus.BUILDING
        purge_inside(db, warehouse)
        db.execute(delete(ArchivedMovement).where(ArchivedMovement.warehouse_id == warehouse.id))
    db.execute(delete(FacilityMember).where(FacilityMember.facility_id == facility.id))
    db.execute(delete(Vehicle).where(Vehicle.facility_id == facility.id))
    versions = db.scalars(select(LayoutVersion).where(LayoutVersion.facility_id == facility.id))
    for version in versions:
        db.delete(version)
    db.flush()
    for warehouse in warehouses:
        db.delete(warehouse)
    db.flush()
    db.delete(facility)
    db.flush()
    message = (f'{user} deleted facility {facility.code} ({facility.id}) '
               f'with {len(warehouses)} warehouse(s).')
    logger.info(message)
