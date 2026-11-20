'''
    What VENDER describes besides its catalog (the contract with VENDER):
    its suppliers and its warehouses.

    Each comes with VENDER's id and its code, and both are kept: the row is found by the id,
    so a code changed in VENDER reaches the same row and the change is
    logged. A code another id already holds is refused. VENDER's warehouses
    are only a reference: the layout's warehouses stay as they are, and each
    is matched to one of them when it is created or changed.
'''
from dataclasses import dataclass
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from core.exceptions import RegisterAlreadyExistsError, RegisterNotFoundError
from core.logger_config import custom_logger as logger
from core.utils import get_current_time_gmt
from models.wms import VenderWarehouse, Warehouse
from models.wms_inbound import Supplier
from schemas.wms import WarehouseStatus, WmsError
from schemas.wms_inbound import (
    InboundError,
    LineRejected,
    MastersAccepted,
    SupplierOut,
    SuppliersIn,
    SuppliersResponse,
    VenderWarehouseOut,
    VenderWarehousesIn,
    VenderWarehousesResponse
)


@dataclass
class Ledger:
    '''
        The rows of a kind VENDER sends, by its id and by its code, and what
        a message already took, to tell each item's row or why it is refused.
    '''
    by_id: dict[int, Any]
    by_code: dict[str, Any]
    seen_ids: set[int]
    seen_codes: set[str]

    @classmethod
    def of(
        cls,
        rows: list,
        code_field: str
    ) -> 'Ledger':
        '''
            The ledger of the recorded rows.

            Args:
                rows (list): The rows, each with `vender_id` and its code.
                code_field (str): The name of the code: `code` or `sku`.
        '''
        return cls(by_id = {row.vender_id: row for row in rows},
                   by_code = {getattr(row, code_field): row for row in rows},
                   seen_ids = set(), seen_codes = set())

    def match(
        self,
        vender_id: int,
        code: str
    ) -> tuple[Any | None, InboundError | None]:
        '''
            The row an item is, by its id, or why it cannot be taken: its id
            or code came already in the message, or its code is another id's.

            Args:
                vender_id (int): VENDER's id.
                code (str): Its code.

            Returns:
                tuple: The row (None when new) and the reason, if refused.
        '''
        if vender_id in self.seen_ids:
            return None, InboundError.ID_REPEATED
        if code in self.seen_codes:
            return None, InboundError.CODE_REPEATED
        row = self.by_id.get(vender_id)
        holder = self.by_code.get(code)
        if holder is not None and holder is not row:
            return None, InboundError.CODE_TAKEN
        return row, None

    def take(
        self,
        row: Any,
        old_code: str | None,
        code: str
    ) -> None:
        '''
            Notes an item taken, under its code now.

            Args:
                row (Any): Its row.
                old_code (str | None): The code it had, when recorded.
                code (str): The code it has now.
        '''
        self.seen_ids.add(row.vender_id)
        self.seen_codes.add(code)
        if old_code is not None and old_code != code:
            self.by_code.pop(old_code, None)
        self.by_id[row.vender_id] = row
        self.by_code[code] = row


def _trace(
    table: str,
    client: str,
    old_code: str | None,
    item: Any
) -> None:
    '''
        Logs a code VENDER changed under the same id: the trace of the change.

        Args:
            table (str): The table of the row.
            client (str): The company the token names.
            old_code (str | None): The code it had, when recorded.
            item (Any): The item received, with `vender_id` and `code`.
    '''
    if old_code is not None and old_code != item.code:
        message = (f'{table} of {client}: VENDER id {item.vender_id} changed its code from '
                   f'{old_code} to {item.code}.')
        logger.info(message)


def _take(
    db: Session,
    client: str,
    model: type[Supplier] | type[VenderWarehouse],
    items: list
) -> MastersAccepted:
    '''
        Creates or updates the suppliers or warehouses of a message, found by
        VENDER's id.

        Args:
            db (Session): The database session.
            client (str): The company the token names.
            model (type): Supplier or VenderWarehouse.
            items (list): The items, each with `vender_id`, `code` and its data.

        Returns:
            MastersAccepted: How many were created and updated, and those set aside.
    '''
    ledger = Ledger.of(list(db.scalars(select(model).where(model.client == client))), 'code')
    created, updated, rejected = 0, 0, []
    for number, item in enumerate(items, start = 1):
        row, reason = ledger.match(item.vender_id, item.code)
        if reason is not None:
            rejected.append(LineRejected(line_number = number, code = item.code, reason = reason))
            continue
        old_code = row.code if row is not None else None
        if row is None:
            row = model(client = client)
            db.add(row)
            created += 1
        else:
            row.updated_at = get_current_time_gmt()
            updated += 1
        for field, value in item.model_dump().items():
            setattr(row, field, value)
        _trace(model.__tablename__, client, old_code, item)
        ledger.take(row, old_code, item.code)
    db.flush()
    return MastersAccepted(created = created, updated = updated, rejected = rejected)


def receive_suppliers(
    db: Session,
    client: str,
    data: SuppliersIn,
    user: str
) -> MastersAccepted:
    '''
        Takes VENDER's suppliers.

        Args:
            db (Session): The database session.
            client (str): The company the token names.
            data (SuppliersIn): The suppliers.
            user (str): Who sends them.

        Returns:
            MastersAccepted: How many were created and updated, and those set aside.
    '''
    result = _take(db, client, Supplier, data.items)
    message = (f'{user} sent the suppliers of {client}: {result.created} new, '
               f'{result.updated} updated, {len(result.rejected)} set aside.')
    logger.info(message)
    return result


def receive_vender_warehouses(
    db: Session,
    client: str,
    data: VenderWarehousesIn,
    user: str
) -> MastersAccepted:
    '''
        Takes VENDER's warehouses, as a reference for the layout's.

        Args:
            db (Session): The database session.
            client (str): The company the token names.
            data (VenderWarehousesIn): The warehouses.
            user (str): Who sends them.

        Returns:
            MastersAccepted: How many were created and updated, and those set aside.
    '''
    result = _take(db, client, VenderWarehouse, data.items)
    message = (f'{user} sent the warehouses of VENDER for {client}: {result.created} new, '
               f'{result.updated} updated, {len(result.rejected)} set aside.')
    logger.info(message)
    return result


def list_suppliers(
    db: Session,
    client: str
) -> SuppliersResponse:
    '''
        The client's suppliers, by code.

        Args:
            db (Session): The database session.
            client (str): The company the token names.

        Returns:
            SuppliersResponse: Each supplier.
    '''
    rows = db.scalars(select(Supplier).where(Supplier.client == client)
                      .order_by(Supplier.code)).all()
    return SuppliersResponse(items = [SupplierOut(supplier_id = row.id, vender_id = row.vender_id,
                                                  code = row.code, name = row.name)
                                      for row in rows])


def list_vender_warehouses(
    db: Session,
    client: str
) -> VenderWarehousesResponse:
    '''
        VENDER's warehouses of the client, by code, each with the layout's
        warehouse matched to it.

        Args:
            db (Session): The database session.
            client (str): The company the token names.

        Returns:
            VenderWarehousesResponse: Each warehouse of VENDER.
    '''
    rows = db.scalars(select(VenderWarehouse).where(VenderWarehouse.client == client)
                      .order_by(VenderWarehouse.code)).all()
    matched = {row.vender_warehouse_id: row for row in db.scalars(select(Warehouse).where(
        Warehouse.vender_warehouse_id.in_([one.id for one in rows]),
        Warehouse.is_active.is_(True)))}
    return VenderWarehousesResponse(items = [VenderWarehouseOut(
        vender_warehouse_id = row.id, vender_id = row.vender_id, code = row.code,
        description = row.description, sale = row.sale,
        lat = None if row.lat is None else float(row.lat),
        lng = None if row.lng is None else float(row.lng),
        warehouse_id = matched[row.id].id if row.id in matched else None,
        warehouse_code = matched[row.id].code if row.id in matched else None
    ) for row in rows])


def check_vender_warehouse(
    db: Session,
    client: str,
    vender_warehouse_id: int | None,
    warehouse_id: int | None
) -> None:
    '''
        Refuses to match a warehouse of the layout to a warehouse VENDER does
        not have, or to one another standing warehouse already is.

        Args:
            db (Session): The database session.
            client (str): The company the token names.
            vender_warehouse_id (int | None): VENDER's warehouse; None matches none.
            warehouse_id (int | None): The warehouse being changed, if any.

        Raises:
            RegisterNotFoundError: VENDER_WAREHOUSE_NOT_FOUND, also for another client's.
            RegisterAlreadyExistsError: VENDER_WAREHOUSE_TAKEN.
    '''
    if vender_warehouse_id is None:
        return
    if db.scalar(select(VenderWarehouse.id).where(VenderWarehouse.id == vender_warehouse_id,
                                                   VenderWarehouse.client == client)) is None:
        raise RegisterNotFoundError(detail = WmsError.VENDER_WAREHOUSE_NOT_FOUND.value)
    taken = db.scalar(select(Warehouse.id).where(
        Warehouse.vender_warehouse_id == vender_warehouse_id, Warehouse.is_active.is_(True),
        Warehouse.id != (warehouse_id or 0)))
    if taken is not None:
        raise RegisterAlreadyExistsError(detail = WmsError.VENDER_WAREHOUSE_TAKEN.value)


def find_vender_warehouse(
    db: Session,
    client: str,
    code: str
) -> VenderWarehouse | None:
    '''
        VENDER's warehouse of that code: the one a receipt goes to or an
        order comes from.

        Args:
            db (Session): The database session.
            client (str): The company the token names.
            code (str): VENDER's code of the warehouse.
    '''
    return db.scalar(select(VenderWarehouse).where(VenderWarehouse.client == client,
                                                   VenderWarehouse.code == code))


def ready_warehouse(
    db: Session,
    vender_warehouse: VenderWarehouse
) -> Warehouse | None:
    '''
        The standing warehouse of the layout matched to VENDER's, when it is
        in use: only there does a receipt or an order run.

        Args:
            db (Session): The database session.
            vender_warehouse (VenderWarehouse): VENDER's warehouse.
    '''
    return db.scalar(select(Warehouse).where(
        Warehouse.vender_warehouse_id == vender_warehouse.id, Warehouse.is_active.is_(True),
        Warehouse.status == WarehouseStatus.IN_USE))


def find_supplier(
    db: Session,
    client: str,
    code: str
) -> Supplier | None:
    '''
        The client's supplier of that code.

        Args:
            db (Session): The database session.
            client (str): The company the token names.
            code (str): VENDER's code of the supplier.
    '''
    return db.scalar(select(Supplier).where(Supplier.client == client, Supplier.code == code))
