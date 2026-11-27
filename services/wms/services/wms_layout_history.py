'''
    The history of a warehouse's layout: one version per save that changed
    something, with each change and the aisles, elements, doors and windows
    as they were.
'''
from dataclasses import dataclass

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from models.wms import Warehouse
from models.wms_layout import Aisle, Element
from models.wms_layout_history import (
    VersionAisle,
    VersionElement,
    VersionElementLevel,
    VersionOpening,
    WarehouseLayoutChange,
    WarehouseLayoutVersion
)
from schemas.wms_layout import (
    ItemAction,
    LayoutItem,
    LayoutItemChange,
    WarehouseLayoutVersionOut,
    WarehouseLayoutVersionsResponse
)
from services.wms import find_warehouse
from services.wms_coding import coding_of
from services.wms_openings import opening_out, openings_of
from services.wms_layout_records import (
    LayoutState,
    aisle_out,
    client_types,
    codes_of,
    element_out,
    warehouse_rows
)


@dataclass(frozen = True)
class Author:
    '''
        Why the layout changed, in the user's words, and who changed it.
    '''
    note: str | None
    user: str


def _diff(
    entity: LayoutItem,
    before: dict[int, tuple],
    after: dict[int, tuple]
) -> list[LayoutItemChange]:
    '''
        One change per aisle or element, named by what moved most: its code,
        its place, its size, or anything else.

        Args:
            entity (LayoutItem): Aisles or elements.
            before (dict[int, tuple]): Per id: code, what, place, size, as it was.
            after (dict[int, tuple]): The same, as it is now.
    '''
    changes = []
    for item_id, now in after.items():
        old = before.get(item_id)
        if old is None:
            action = ItemAction.CREATE
        elif old[0] != now[0]:
            action = ItemAction.RECODE
        elif old[2] != now[2]:
            action = ItemAction.MOVE
        elif old[3] != now[3]:
            action = ItemAction.RESIZE
        elif old != now:
            action = ItemAction.UPDATE
        else:
            continue
        changes.append(LayoutItemChange(entity = entity, entity_id = item_id, action = action,
                                        old_code = old[0] if old else None, new_code = now[0]))
    changes.extend(LayoutItemChange(entity = entity, entity_id = item_id,
                                    action = ItemAction.DELETE, old_code = old[0], new_code = None)
                   for item_id, old in before.items() if item_id not in after)
    return changes


def changes_between(
    before: LayoutState,
    after: LayoutState
) -> list[LayoutItemChange]:
    '''
        What a save changed: aisles, elements, then doors and windows.

        Args:
            before (LayoutState): The layout before the save.
            after (LayoutState): The layout after it.
    '''
    return (_diff(LayoutItem.AISLE, before.aisles, after.aisles)
            + _diff(LayoutItem.ELEMENT, before.elements, after.elements)
            + _diff(LayoutItem.OPENING, before.openings, after.openings))


def record_version(
    db: Session,
    warehouse: Warehouse,
    author: Author,
    changes: list[LayoutItemChange]
) -> WarehouseLayoutVersion:
    '''
        Writes the next version of the warehouse's layout: its changes and a
        copy of every aisle, element, door and window after them.

        Args:
            db (Session): The database session.
            warehouse (Warehouse): The warehouse.
            author (Author): Why and who.
            changes (list[LayoutItemChange]): What the save did.

        Returns:
            WarehouseLayoutVersion: The version written.
    '''
    last = db.scalar(select(func.max(WarehouseLayoutVersion.number))
                     .where(WarehouseLayoutVersion.warehouse_id == warehouse.id))
    codes = codes_of(warehouse, client_types(db, warehouse.facility.client))
    version = WarehouseLayoutVersion(
        warehouse_id = warehouse.id, number = (last or 0) + 1, note = author.note,
        created_by = author.user,
        changes = [WarehouseLayoutChange(**change.model_dump()) for change in changes],
        aisles = [VersionAisle(aisle_id = row.id, number = row.number, name = row.name,
                               pos_x_m = row.pos_x_m, pos_y_m = row.pos_y_m, width_m = row.width_m,
                               length_m = row.length_m, bay_m = row.bay_m,
                               rotation_deg = row.rotation_deg)
                  for row in warehouse_rows(warehouse, Aisle)],
        elements = [VersionElement(
            element_id = row.id, element_type_id = row.element_type_id, aisle_id = row.aisle_id,
            number = row.number, code = codes[row.id], pos_x_m = row.pos_x_m,
            pos_y_m = row.pos_y_m, width_m = row.width_m, length_m = row.length_m,
            rotation_deg = row.rotation_deg,
            levels = [VersionElementLevel(level = level.level, height_m = level.height_m,
                                          capacity_pallets = level.capacity_pallets,
                                          capacity_weight_kg = level.capacity_weight_kg,
                                          label_id = level.label_id) for level in row.levels]
        ) for row in warehouse_rows(warehouse, Element)],
        openings = [VersionOpening(opening_id = row.id, kind = row.kind, name = row.name,
                                   wall = row.wall, offset_m = row.offset_m,
                                   width_m = row.width_m, height_m = row.height_m,
                                   sill_m = row.sill_m) for row in openings_of(warehouse)]
    )
    db.add(version)
    db.flush()
    return version


def list_layout_versions(
    db: Session,
    client: str,
    warehouse_id: int
) -> WarehouseLayoutVersionsResponse:
    '''
        The versions of a warehouse's layout, the latest first.

        Args:
            db (Session): The database session.
            client (str): The company the token names.
            warehouse_id (int): The warehouse.

        Returns:
            WarehouseLayoutVersionsResponse: Each with its changes and what stood.
    '''
    warehouse = find_warehouse(db, client, warehouse_id)
    types = client_types(db, client)
    coding = coding_of(db, client)
    rows = db.scalars(select(WarehouseLayoutVersion)
                      .where(WarehouseLayoutVersion.warehouse_id == warehouse.id)
                      .order_by(WarehouseLayoutVersion.number.desc())).all()
    return WarehouseLayoutVersionsResponse(items = [WarehouseLayoutVersionOut(
        version_id = row.id, number = row.number, note = row.note,
        created_by = row.created_by or '', created_at = row.created_at,
        changes = [LayoutItemChange(entity = change.entity, entity_id = change.entity_id,
                                    action = change.action, old_code = change.old_code,
                                    new_code = change.new_code) for change in row.changes],
        aisles = [aisle_out(aisle) for aisle in row.aisles],
        elements = [element_out(element, element.code, types[element.element_type_id].has_levels,
                                coding) for element in row.elements],
        openings = [opening_out(opening) for opening in row.openings]
    ) for row in rows])
