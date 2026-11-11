'''
    The tables health route: only the ADMIN reads it.
'''
from fastapi.testclient import TestClient
from jose import jwt

import main
from core import security
from core.db_connection import ENGINE, Base
from models.billing import MODEL_TABLES
from models.billing_tables import TABLES, LegacyBase


def _bearer(**claims) -> str:
    '''An Authorization header carrying `claims`, signed like AUTH signs.'''
    token = jwt.encode(claims, security.SECRET_KEY, algorithm = security.ALGORITHM)
    return f'Bearer {token}'


def test_only_the_admin_reads_the_tables():
    '''
        The service creates its tables when it starts; a manager is refused
        with a code and the ADMIN gets every table, all of them there.
    '''
    try:
        with TestClient(main.app) as client:
            url = f'{main.DOCS_BASE}/health/tables'
            manager = client.get(url, headers = {'Authorization': _bearer(
                email = 'gerente@acme.com', role = 'MANAGER', client = 'acme')})
            admin = client.get(url, headers = {'Authorization': _bearer(
                email = 'admin@bearsoft.com.bo', role = 'ADMIN', client = None)})
    finally:
        LegacyBase.metadata.drop_all(ENGINE, tables = TABLES)
        Base.metadata.drop_all(ENGINE, tables = MODEL_TABLES)
    assert (manager.status_code, manager.json()['detail']) == (403, 'ROLE_NOT_ALLOWED')
    assert admin.status_code == 200
    assert admin.json()['healthy'] is True
    assert {table['name'] for table in admin.json()['tables']} == {
        table.name for table in MODEL_TABLES + TABLES}
