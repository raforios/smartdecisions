'''
    The companies of the partner's channel, each with its own portal (a
    subdomain of the client domain) and its own database in the shared
    instance. Giving one its database creates it, registers it in the shared
    database, brings it to the service's schema with its parameters and
    gives the company the partner's look; from then on every user of the
    company is served there. BearSoft's own companies stay in the shared
    database.
'''
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from core.db_connection import ENGINE, tenant_engine
from core.exceptions import RegisterAlreadyExistsError
from core.logger_config import custom_logger as logger
from models.wms import ClientParameter, ClientSubdomain
from schemas.wms import Brand, TenantIn, TenantOut, TenantsResponse, WmsError
from services.wms_members import BRAND


def database_for(subdomain: str) -> str:
    '''
        The database of a company with its own: wms_ and its subdomain.

        Args:
            subdomain (str): The company's subdomain, already validated.
    '''
    return f"wms_{subdomain.replace('-', '_')}"


def _tenant_out(row: ClientSubdomain) -> TenantOut:
    '''
        A registered company as the API answers it.

        Args:
            row (ClientSubdomain): The registry's row.
    '''
    return TenantOut(client = row.client, subdomain = row.subdomain,
                     database_name = row.database_name, created_by = row.created_by,
                     created_at = row.created_at)


def list_tenants() -> TenantsResponse:
    '''
        The companies with their own portal and database, by name.
    '''
    with Session(ENGINE) as shared:
        rows = shared.scalars(select(ClientSubdomain).order_by(ClientSubdomain.client)).all()
        return TenantsResponse(items = [_tenant_out(row) for row in rows])


def create_database(name: str) -> bool:
    '''
        Creates an empty database in the shared instance, owned by the
        service's user; False when it already exists.

        Args:
            name (str): The database, made of a validated subdomain.
    '''
    with ENGINE.connect().execution_options(isolation_level = 'AUTOCOMMIT') as connection:
        if connection.execute(text('SELECT 1 FROM pg_database WHERE datname = :name'),
                              {'name': name}).scalar():
            return False
        connection.execute(text(f'CREATE DATABASE "{name}"'))
    return True


def create_tenant(
    data: TenantIn,
    user: str
) -> TenantOut:
    '''
        Gives a company its own portal and database.

        Args:
            data (TenantIn): The company and its subdomain.
            user (str): The administrator who does it.

        Returns:
            TenantOut: The company, its subdomain and its database.

        Raises:
            RegisterAlreadyExistsError: TENANT_EXISTS, SUBDOMAIN_TAKEN or
                DATABASE_EXISTS.
    '''
    database = database_for(data.subdomain)
    # One step at a time: each lets its connection go before the next takes
    # one (a Lambda's pool holds one).
    with Session(ENGINE) as shared:
        if shared.scalar(select(ClientSubdomain.id).where(ClientSubdomain.client == data.client)):
            raise RegisterAlreadyExistsError(detail = WmsError.TENANT_EXISTS.value)
        if shared.scalar(select(ClientSubdomain.id)
                         .where(ClientSubdomain.subdomain == data.subdomain)):
            raise RegisterAlreadyExistsError(detail = WmsError.SUBDOMAIN_TAKEN.value)
    if not create_database(database):
        raise RegisterAlreadyExistsError(detail = WmsError.DATABASE_EXISTS.value)
    with Session(ENGINE) as shared:
        row = ClientSubdomain(client = data.client, subdomain = data.subdomain,
                              database_name = database, created_by = user)
        shared.add(row)
        shared.commit()
        shared.refresh(row)
        created = _tenant_out(row)
    # Its schema and parameters, then the partner's look for the company.
    with Session(tenant_engine(database)) as own:
        own.add(ClientParameter(client = data.client, code = BRAND, value = Brand.VENDER.value))
        own.commit()
    message = f'{user} gave {data.client} the portal {data.subdomain} and the database {database}.'
    logger.info(message)
    return created
