'''
    The vehicles of each facility (Rafael, 17-nov-2026): a forklift or
    similar, with how much it carries by weight, in place of the pivot area.
    A move or a swap made with one says how many trips it takes; moving by
    hand needs none. Those who design a facility's layout keep its list.
'''
import math

from sqlalchemy import select
from sqlalchemy.orm import Session

from core.exceptions import RegisterNotFoundError
from core.logger_config import custom_logger as logger
from models.wms import Facility, Warehouse
from models.wms_stock import Vehicle
from schemas.wms_stock import MoveError, VehicleIn, VehicleOut, VehiclesResponse
from services.wms import find_facility
from services.wms_members import check_design
from services.wms_stock import Holding, base_unit, products_by_id


def _vehicle_out(row: Vehicle) -> VehicleOut:
    '''
        A vehicle as the API answers it.

        Args:
            row (Vehicle): The row.
    '''
    return VehicleOut(vehicle_id = row.id, facility_id = row.facility_id, name = row.name,
                      capacity_kg = float(row.capacity_kg), created_by = row.created_by,
                      created_at = row.created_at)


def find_vehicle(
    db: Session,
    client: str,
    vehicle_id: int
) -> Vehicle:
    '''
        A vehicle in use of a facility the caller sees.

        Args:
            db (Session): The database session.
            client (str): The company the token names.
            vehicle_id (int): The vehicle.

        Returns:
            Vehicle: The row.

        Raises:
            RegisterNotFoundError: VEHICLE_NOT_FOUND, also for another client's.
    '''
    row = db.scalar(select(Vehicle).join(Facility).where(
        Vehicle.id == vehicle_id, Vehicle.active.is_(True), Facility.client == client))
    if row is None:
        raise RegisterNotFoundError(detail = MoveError.VEHICLE_NOT_FOUND.value)
    try:
        find_facility(db, client, row.facility_id)
    except RegisterNotFoundError as error:
        raise RegisterNotFoundError(detail = MoveError.VEHICLE_NOT_FOUND.value) from error
    return row


def vehicle_for(
    db: Session,
    client: str,
    vehicle_id: int | None,
    warehouse: Warehouse
) -> Vehicle | None:
    '''
        The vehicle a move is made with, if any: one of the warehouse's
        facility.

        Args:
            db (Session): The database session.
            client (str): The company the token names.
            vehicle_id (int | None): The vehicle chosen, if any.
            warehouse (Warehouse): Where the move happens.

        Raises:
            RegisterNotFoundError: VEHICLE_NOT_FOUND.
    '''
    if vehicle_id is None:
        return None
    row = find_vehicle(db, client, vehicle_id)
    if row.facility_id != warehouse.facility_id:
        raise RegisterNotFoundError(detail = MoveError.VEHICLE_NOT_FOUND.value)
    return row


def trips(
    db: Session,
    vehicle: Vehicle | None,
    loads: list[list[Holding]]
) -> int | None:
    '''
        How many trips the vehicle takes to carry each load: its weight over
        what the vehicle carries, rounded up. A swap is two loads, one each way.

        Args:
            db (Session): The database session.
            vehicle (Vehicle | None): The vehicle; without one, no trips.
            loads (list[list[Holding]]): What goes in each direction.
    '''
    if vehicle is None:
        return None
    products = products_by_id(db, {item.product_id for load in loads for item in load})
    capacity = float(vehicle.capacity_kg)
    return sum(math.ceil(sum(item.quantity * float(base_unit(products[item.product_id]).weight_kg)
                             for item in load) / capacity) for load in loads)


def list_vehicles(
    db: Session,
    facility: Facility
) -> VehiclesResponse:
    '''
        The vehicles in use of a facility, by name.

        Args:
            db (Session): The database session.
            facility (Facility): The facility.

        Returns:
            VehiclesResponse: Each with what it carries.
    '''
    rows = db.scalars(select(Vehicle).where(Vehicle.facility_id == facility.id,
                                            Vehicle.active.is_(True))
                      .order_by(Vehicle.name, Vehicle.id)).all()
    return VehiclesResponse(items = [_vehicle_out(row) for row in rows])


def create_vehicle(
    db: Session,
    facility: Facility,
    data: VehicleIn,
    user: str
) -> VehicleOut:
    '''
        Adds a vehicle to a facility.

        Args:
            db (Session): The database session.
            facility (Facility): The facility.
            data (VehicleIn): Its name and capacity.
            user (str): Who adds it.

        Returns:
            VehicleOut: The vehicle.

        Raises:
            ForbiddenError: DESIGN_NOT_ALLOWED.
    '''
    check_design(facility.id)
    row = Vehicle(facility_id = facility.id, name = data.name.strip(),
                  capacity_kg = data.capacity_kg, created_by = user)
    db.add(row)
    db.flush()
    message = f'{user} added vehicle {row.name} ({data.capacity_kg} kg) to {facility.code}.'
    logger.info(message)
    return _vehicle_out(row)


def update_vehicle(
    db: Session,
    client: str,
    vehicle_id: int,
    data: VehicleIn,
    user: str
) -> VehicleOut:
    '''
        Changes a vehicle's name or capacity.

        Args:
            db (Session): The database session.
            client (str): The company the token names.
            vehicle_id (int): The vehicle.
            data (VehicleIn): Its name and capacity.
            user (str): Who changes it.

        Returns:
            VehicleOut: The vehicle.

        Raises:
            RegisterNotFoundError: VEHICLE_NOT_FOUND.
            ForbiddenError: DESIGN_NOT_ALLOWED.
    '''
    row = find_vehicle(db, client, vehicle_id)
    check_design(row.facility_id)
    row.name, row.capacity_kg = data.name.strip(), data.capacity_kg
    db.flush()
    message = f'{user} changed vehicle {vehicle_id} to {row.name} ({data.capacity_kg} kg).'
    logger.info(message)
    return _vehicle_out(row)


def remove_vehicle(
    db: Session,
    client: str,
    vehicle_id: int,
    user: str
) -> Facility:
    '''
        Takes a vehicle out of use; the row stays, inactive.

        Args:
            db (Session): The database session.
            client (str): The company the token names.
            vehicle_id (int): The vehicle.
            user (str): Who takes it out.

        Returns:
            Facility: Its facility, whose list the caller is answered.

        Raises:
            RegisterNotFoundError: VEHICLE_NOT_FOUND.
            ForbiddenError: DESIGN_NOT_ALLOWED.
    '''
    row = find_vehicle(db, client, vehicle_id)
    check_design(row.facility_id)
    row.active = False
    db.flush()
    message = f'{user} took vehicle {vehicle_id} out of use.'
    logger.info(message)
    return db.get(Facility, row.facility_id)
