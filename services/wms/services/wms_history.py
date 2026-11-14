'''
    The history of a facility's plan: one version per save, with each change
    and the warehouses as they were. Only for a facility in use, one of its
    warehouses in use (Rafael, 14-nov-2026): what is drawn while it is being
    built is not history.
'''
from dataclasses import dataclass

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from models.wms import Facility
from models.wms_history import LayoutChange, LayoutVersion, VersionWarehouse, VersionWarehouseVertex
from schemas.wms import (
    LayoutAction,
    LayoutChangeOut,
    LayoutEntity,
    LayoutVersionOut,
    LayoutVersionsResponse,
    WarehouseOut
)
from services.wms import (
    active_warehouses,
    as_vertices,
    find_facility,
    measures_of,
    facility_in_use,
    vertices_of
)


@dataclass(frozen = True)
class VersionNote:
    '''
        Why the plan changed, in the user's words, and who changed it.
    '''
    note: str | None
    user: str


@dataclass(frozen = True)
class Change:
    '''
        One change to record: the warehouse, what was done, its code before
        and after.
    '''
    warehouse_id: int
    action: LayoutAction
    old_code: str | None
    new_code: str | None


def record_version(
    db: Session,
    facility: Facility,
    author: VersionNote,
    changes: list[Change]
) -> LayoutVersion | None:
    '''
        Writes the next version of the facility's plan, if it is in use: its
        changes and a copy of every warehouse that stands after them.

        Args:
            db (Session): The database session.
            facility (Facility): The facility, with its warehouses as they are now.
            author (VersionNote): Why and who.
            changes (list[Change]): What this save did.

        Returns:
            LayoutVersion | None: The version written, none while being built.
    '''
    if not facility_in_use(facility):
        return None
    last = db.scalar(select(func.max(LayoutVersion.number))
                     .where(LayoutVersion.facility_id == facility.id))
    version = LayoutVersion(
        facility_id = facility.id, number = (last or 0) + 1, note = author.note,
        created_by = author.user,
        changes = [LayoutChange(entity = LayoutEntity.WAREHOUSE, entity_id = change.warehouse_id,
                                action = change.action, old_code = change.old_code,
                                new_code = change.new_code) for change in changes],
        warehouses = [VersionWarehouse(
            warehouse_id = one.id, code = one.code, name = one.name, height_m = one.height_m,
            vertices = [VersionWarehouseVertex(position = vertex.position, lat = vertex.lat,
                                               lng = vertex.lng) for vertex in one.vertices]
        ) for one in active_warehouses(facility)]
    )
    db.add(version)
    db.flush()
    return version


def _version_out(
    version: LayoutVersion,
    facility_id: int
) -> LayoutVersionOut:
    '''
        A version as the API answers it.

        Args:
            version (LayoutVersion): The version.
            facility_id (int): Its facility.
    '''
    return LayoutVersionOut(
        version_id = version.id, number = version.number, note = version.note,
        created_by = version.created_by or '', created_at = version.created_at,
        changes = [LayoutChangeOut(entity = change.entity, entity_id = change.entity_id,
                                   action = change.action, old_code = change.old_code,
                                   new_code = change.new_code) for change in version.changes],
        warehouses = [WarehouseOut(
            warehouse_id = one.warehouse_id, facility_id = facility_id, code = one.code,
            name = one.name, height_m = float(one.height_m),
            boundary = as_vertices(vertices_of(one.vertices)),
            measures = measures_of(vertices_of(one.vertices))
        ) for one in version.warehouses]
    )


def list_versions(
    db: Session,
    client: str,
    facility_id: int
) -> LayoutVersionsResponse:
    '''
        The versions of a facility's plan, the latest first.

        Args:
            db (Session): The database session.
            client (str): The company the token names.
            facility_id (int): The facility.

        Returns:
            LayoutVersionsResponse: Each with its changes and its warehouses.
    '''
    facility = find_facility(db, client, facility_id)
    rows = db.scalars(select(LayoutVersion).where(LayoutVersion.facility_id == facility.id)
                      .order_by(LayoutVersion.number.desc())).all()
    return LayoutVersionsResponse(items = [_version_out(row, facility.id) for row in rows])
