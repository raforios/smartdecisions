'''
    The companies of the partner's channel given their own portal and
    database: the database is named by the subdomain, registered once, and
    the company gets the partner's look in it.
'''
import pytest
from sqlalchemy import select

from core.exceptions import RegisterAlreadyExistsError
from models.wms import ClientParameter
from schemas.wms import TenantIn, WmsError
from services import wms_tenants
from tests.layout_fixtures import ENGINE, _database  # pylint: disable=unused-import

ADMIN = 'raforios@bearsoft.com.bo'


@pytest.fixture(name = 'created')
def _created(monkeypatch):
    '''
        The databases created, kept in a list: the tests' SQLite creates
        none, and a company's database is the tests' own.
    '''
    made = []
    monkeypatch.setattr(wms_tenants, 'create_database',
                        lambda name: name not in made and not made.append(name))
    monkeypatch.setattr(wms_tenants, 'tenant_engine', lambda name: ENGINE)
    return made


def test_a_company_gets_its_portal_and_database_once(
    db,
    created
):
    '''PROANI gets wms_proani with VENDER's look; neither it nor proani again.'''
    tenant = wms_tenants.create_tenant(TenantIn(client = 'PROANI', subdomain = 'proani'), ADMIN)
    assert (tenant.database_name, created) == ('wms_proani', ['wms_proani'])
    assert db.scalar(select(ClientParameter.value).where(ClientParameter.client == 'PROANI')) \
        == 'VENDER'
    assert [one.client for one in wms_tenants.list_tenants().items] == ['PROANI']
    for data, code in ((TenantIn(client = 'PROANI', subdomain = 'otra'), WmsError.TENANT_EXISTS),
                       (TenantIn(client = 'Otra', subdomain = 'proani'), WmsError.SUBDOMAIN_TAKEN)):
        with pytest.raises(RegisterAlreadyExistsError) as refused:
            wms_tenants.create_tenant(data, ADMIN)
        assert refused.value.detail == code.value
    created.append('wms_pruebas')
    with pytest.raises(RegisterAlreadyExistsError) as refused:
        wms_tenants.create_tenant(TenantIn(client = 'Pruebas', subdomain = 'pruebas'), ADMIN)
    assert refused.value.detail == WmsError.DATABASE_EXISTS.value
