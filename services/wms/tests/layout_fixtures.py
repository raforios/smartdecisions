'''
    What the layout tests share: a session on empty tables, and outlines
    given in metres around a pin, as the portal's sample does.
'''
import math

import pytest

from core.db_connection import ENGINE, GET_DB_DEPENDENCY, Base
from models import MODEL_TABLES
from schemas.wms import FacilityIn, VenderMatchIn, Vertex, WarehouseIn, WarehouseStatus
from schemas.wms import WarehouseStatusIn
from schemas.wms_inbound import VenderWarehousesIn
from services import wms, wms_status, wms_vender, wms_warehouses

CLIENT = 'proani'
OTHER_CLIENT = 'otra-empresa'
MANAGER = 'jefe@proani.com.bo'
PIN = (-17.39, -66.16)
_METRE_LAT = 1 / (6371008.8 * math.radians(1))
_METRE_LNG = _METRE_LAT / math.cos(math.radians(PIN[0]))

# An irregular plot of 130 × 90 m, and three warehouses inside it; the third
# one is not a rectangle.
SITE = [(-65, -45), (60, -45), (65, 10), (40, 45), (-65, 45)]
A1 = [(-57, -37), (-1, -37), (-1, 5), (-57, 5)]
A2 = [(7, -37), (43, -37), (43, -7), (7, -7)]
A3 = [(7, 3), (37, 3), (37, 13), (27, 21), (7, 21)]


def outline(points: list[tuple[float, float]]) -> list[Vertex]:
    '''
        Metres east (x) and south (y) of the pin, as vertices.
    '''
    return [Vertex(lat = PIN[0] - y * _METRE_LAT, lng = PIN[1] + x * _METRE_LNG) for x, y in points]


def facility_in(
    code: str = 'PLANTA-01',
    points: list[tuple[float, float]] | None = None
) -> FacilityIn:
    '''
        The sample facility, or one with another code or ground.
    '''
    return FacilityIn(code = code, name = 'Planta Central', city = 'Cochabamba',
                      lat = PIN[0], lng = PIN[1], boundary = outline(points or SITE))


def warehouse_in(
    points: list[tuple[float, float]],
    name: str = 'Producto terminado',
    code: str = 'A1'
) -> WarehouseIn:
    '''
        A warehouse of 9 m with the given walls and code.
    '''
    return WarehouseIn(code = code, name = name, height_m = 9, boundary = outline(points))


@pytest.fixture(name = 'db')
def _database():
    '''
        A session on empty tables, dropped after the test.

        Returns:
            Session: Ready to use.
    '''
    Base.metadata.create_all(ENGINE, tables = MODEL_TABLES)
    source = GET_DB_DEPENDENCY()
    session = next(source, None)
    yield session
    session.rollback()
    source.close()
    Base.metadata.drop_all(ENGINE, tables = MODEL_TABLES)


def put_in_use(
    db,
    warehouse_id: int
) -> None:
    '''
        Puts a warehouse in use, matching it first, when it is not, to a
        warehouse VENDER sends for it: unmatched it could not be put in use.
    '''
    if wms.find_warehouse(db, CLIENT, warehouse_id).vender_warehouse_id is None:
        code = f'V{warehouse_id}'
        wms_vender.receive_vender_warehouses(db, CLIENT, VenderWarehousesIn.model_validate({
            'kind': 'WAREHOUSE', 'items': [{'Id': 1000 + warehouse_id, 'code': code,
                                            'description': 'Almacén', 'sale': True}]}), MANAGER)
        vender_id = next(one.vender_warehouse_id for one in
                         wms_vender.list_vender_warehouses(db, CLIENT).items if one.code == code)
        wms_warehouses.match_vender_warehouse(db, CLIENT, (warehouse_id, VenderMatchIn(
            vender_warehouse_id = vender_id)), MANAGER)
    wms_status.set_status(db, CLIENT, warehouse_id,
                          WarehouseStatusIn(status = WarehouseStatus.IN_USE), MANAGER)
