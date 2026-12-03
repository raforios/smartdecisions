'''
    WMS Microservice Main Handler.

    Where each product physically is inside a client's warehouses and how it
    moves: facilities and warehouses outlined on the map, the elements that
    hold the products, and the receipts and dispatch orders VENDER sends.
    Wires the router and exposes the Lambda-friendly ASGI handler via Mangum.
'''
from collections.abc import AsyncGenerator
from pathlib import Path
import socket
from datetime import date, datetime, timezone
from typing import Any
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.openapi.docs import get_swagger_ui_html
from fastapi.responses import HTMLResponse

from alembic import command
from alembic.config import Config as AlembicConfig
from mangum import Mangum
from sqlalchemy import Table, func, inspect, select
from sqlalchemy.engine import Engine
from sqlalchemy.exc import SQLAlchemyError
import uvicorn

from core.api_exceptions import setup_exception_handlers
from core.db_connection import ENGINE, TENANT_SETUP, Base
from core.service_parameters import seed_service_parameters
from core.security import require_roles
from core.environment import load_and_validate_env_vars
from core.logger_config import custom_logger as logger
from models import MODEL_TABLES
from models.wms import Parameter
from routes.wms import router as wms_router
from routes.wms_direct import router as wms_direct_router
from routes.wms_report import router as wms_report_router
from routes.wms_replacements import router as wms_replacements_router
from routes.wms_tenants import router as wms_tenants_router
from routes.wms_inbound import router as wms_inbound_router
from routes.wms_layout import router as wms_layout_router
from routes.wms_members import router as wms_members_router
from routes.wms_outbound import router as wms_outbound_router
from routes.wms_stock import router as wms_stock_router

from schemas.health import TableHealth, TablesHealthResponse, TableState


ENV_VARS = load_and_validate_env_vars(
    env_vars = {
        'HOST': str,
        'PORT': int,
    },
    optional_env_vars = {
        'APP_ENV': str,
        'CORS_ALLOWED_ORIGINS': str,
        'CORS_ALLOWED_ORIGIN_REGEX': str,
    },
)

UVICORN_HOST = ENV_VARS['HOST']
UVICORN_PORT = ENV_VARS['PORT']
APP_ENV = ENV_VARS['APP_ENV']

# The docs live under the service's own prefix too: api.bearsoft.com.bo only
# routes /v1/<service>/... to this Lambda, so /docs is unreachable through it.
DOCS_BASE = '/v1/wms'
OPENAPI_URL = f'{DOCS_BASE}/openapi.json'


# The service's migrations (CLAUDE.md §2) and the revision a database made
# before them is sealed at.
MIGRATIONS = Path(__file__).resolve().parent / 'migrations'
BASELINE = '0001_baseline'
VERSION_TABLE = 'wms_alembic_version'


def prepare_database(engine: Engine) -> str:
    '''
        Brings the database to the last migration. An empty database is
        created from the models and sealed at the last revision; one made
        before Alembic gets its missing tables, is sealed at the base
        revision and migrated forward; any other is migrated.

        Args:
            engine (Engine): The service's database.

        Returns:
            str: What was done: CREATED, ADOPTED or MIGRATED.
    '''
    config = AlembicConfig()
    config.set_main_option('script_location', str(MIGRATIONS))
    with engine.begin() as connection:
        config.attributes['connection'] = connection
        tables = set(inspect(connection).get_table_names())
        if VERSION_TABLE in tables:
            command.upgrade(config, 'head')
            return 'MIGRATED'
        Base.metadata.create_all(bind = connection, tables = MODEL_TABLES)
        # The parameters table is created on import, before startup, so a new
        # database may already hold it: alone it does not mean a schema made
        # before Alembic.
        if (tables - {Parameter.__tablename__}) & {table.name for table in MODEL_TABLES}:
            command.stamp(config, BASELINE)
            command.upgrade(config, 'head')
            return 'ADOPTED'
        command.stamp(config, 'head')
        return 'CREATED'


def prepare_tenant(engine: Engine) -> None:
    '''
        Brings a company's own database to the service's schema and seeds
        its parameters, the first time a process opens it.

        Args:
            engine (Engine): The company's database.
    '''
    done = prepare_database(engine)
    seed_service_parameters(engine)
    message = f'Company database {engine.url.database}: {done}.'
    logger.info(message)


TENANT_SETUP.append(prepare_tenant)


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncGenerator[None]:
    '''
        Brings the database to the last migration when the service starts.

        Raises:
            RuntimeError: The database could not be prepared; the service
                does not start on half a schema.
    '''
    try:
        done = prepare_database(ENGINE)
    except SQLAlchemyError as error:
        error_msg = f'Database initialization failed on startup: {error}'
        logger.critical(error_msg, exc_info = True)
        raise RuntimeError('Database initialization failed during application startup.') from error
    message = f'Application startup: wms database {done}.'
    logger.info(message)
    yield

    message = 'Application shutdown: closing resources.'
    logger.info(message)


APP_CONFIG = {
    'title': 'WMS Service',
    'description': '''
        Warehouse management for BearSoft's clients, on PostgreSQL and
        multi-tenant: the owner of every row is the company the token names.

        1. **Layout**: facilities and warehouses outlined on the map, and the
           aisles, racks, shelves and pallets inside each warehouse.
        2. **Locations**: every place that holds products, with its code and
           its label.
        3. **VENDER**: receipts and dispatch orders by API; the warehouse
           places and picks them on the plan.''',
    'version': '1.0.0',
    'contact': {
        'name': 'API Support',
        'email': 'raforios@gmail.com',
    },
    'lifespan': lifespan,
    # Swagger's "Try it out" calls the host it was opened on, not a stage prefix.
    'docs_url': None,
    'redoc_url': None,
    'openapi_url': None,
}

app = FastAPI(**APP_CONFIG)

setup_exception_handlers(app)


@app.get('/', tags = ['Home'])
@app.get(f'{DOCS_BASE}/health', tags = ['Home'])
def root() -> dict[str, Any]:
    '''
        Healthcheck endpoint. Returns runtime metadata for monitoring.
    '''
    today = datetime.now()
    copyright_symbol = '©'
    output = {
        'Api Healthcheck': 'OK',
        'Host': socket.gethostname(),
        'Environment': APP_ENV,
        'Status': 'available',
        'Server Date Time': today.isoformat(),
        'Last Update': date.today().isoformat(),
        'Application': 'Python - FastAPI',
        'Database': 'PostgreSQL',
        'Owner': f'BearSoft {copyright_symbol} {today.year}',
    }
    return output


# The health of the tables lives here, in the service shell, next to the
# public health check: every service answers it the same way.
def describe_table(
    engine: Engine,
    table: Table
) -> TableHealth:
    '''
        One table as the database sees it. A table that does not exist is
        MISSING; one that cannot be read for any other reason, UNREACHABLE.

        Args:
            engine (Engine): The service's database.
            table (Table): The table, as its model defines it.

        Returns:
            TableHealth: The table's state, its rows and, on PostgreSQL, its size.
    '''
    try:
        with engine.connect() as connection:
            if not inspect(connection).has_table(table.name):
                error_msg = f'Health check: table {table.name} does not exist.'
                logger.error(error_msg)
                return TableHealth(name = table.name, status = TableState.MISSING)
            rows = connection.execute(select(func.count()).select_from(table)).scalar_one()
            size = (connection.execute(select(func.pg_total_relation_size(table.name))
                                       ).scalar_one()
                    if engine.dialect.name == 'postgresql' else None)
    except SQLAlchemyError as error:
        error_msg = f'Health check: table {table.name} could not be read: {error}'
        logger.error(error_msg)
        return TableHealth(name = table.name, status = TableState.UNREACHABLE)
    return TableHealth(name = table.name, status = TableState.ACTIVE,
                       item_count = rows, size_bytes = size)


def tables_health(
    engine: Engine,
    service: str,
    tables: list[Table]
) -> TablesHealthResponse:
    '''
        Every table the service uses, and whether all of them are active.

        Args:
            engine (Engine): The service's database.
            service (str): Service code.
            tables (list[Table]): The service's tables.

        Returns:
            TablesHealthResponse: One entry per table.
    '''
    described = [describe_table(engine, table) for table in tables]
    message = f'Health check of {service}: {len(described)} tables read.'
    logger.info(message)
    return TablesHealthResponse(
        service = service,
        healthy = all(table.status == TableState.ACTIVE for table in described),
        checked_at = datetime.now(timezone.utc),
        tables = described
    )


@app.get(
    f'{DOCS_BASE}/health/tables',
    response_model = TablesHealthResponse,
    tags = ['Home'],
    dependencies = [Depends(require_roles('ADMIN'))]
)
def tables_health_endpoint() -> TablesHealthResponse:
    '''
        The state of every table this service uses (ADMIN only): the table
        names stay off the public health check.
    '''
    return tables_health(ENGINE, 'wms', MODEL_TABLES)


@app.get('/openapi.json', include_in_schema = False)
@app.get(OPENAPI_URL, include_in_schema = False)
def custom_openapi() -> dict[str, Any]:
    '''
        Returns the OpenAPI schema (JSON file) for the service.
    '''
    return app.openapi()


@app.get('/docs', include_in_schema = False)
@app.get(f'{DOCS_BASE}/docs', include_in_schema = False)
async def custom_swagger_ui() -> HTMLResponse:
    '''
        Serves the Swagger UI documentation interface.
    '''
    return get_swagger_ui_html(
        openapi_url = OPENAPI_URL,
        title = app.title + ' - Docs',
    )


# Standard CORS: an optional explicit list from the environment
# (CORS_ALLOWED_ORIGINS, comma-separated) plus a pattern that covers our own
# frontends without naming every URL one by one.
CORS_ALLOWED_ORIGINS_ENV = ENV_VARS.get('CORS_ALLOWED_ORIGINS') or ''
ORIGINS = [
    origin.strip() for origin in CORS_ALLOWED_ORIGINS_ENV.split(',') if origin.strip()
]
DEFAULT_CORS_ORIGIN_REGEX = (
    r'^https://([a-z0-9-]+\.)*bearsoft\.com\.bo$'
    r'|^https://[a-z0-9-]+\.cloudfront\.net$'
    r'|^https://([a-z0-9-]+\.)*mineria\.gob\.bo$'
    # VENDER's clients reach the WMS through wms-vender.com and their subdomains of it.
    r'|^https://([a-z0-9-]+\.)*wms-vender\.com$'
    r'|^http://(localhost|127\.0\.0\.1)(:\d+)?$'
)
CORS_ALLOWED_ORIGIN_REGEX = ENV_VARS.get('CORS_ALLOWED_ORIGIN_REGEX') or DEFAULT_CORS_ORIGIN_REGEX

app.add_middleware(
    CORSMiddleware,
    allow_origins = ORIGINS,
    allow_origin_regex = CORS_ALLOWED_ORIGIN_REGEX,
    allow_credentials = True,
    allow_methods = ['*'],
    allow_headers = ['*'],
)

app.include_router(wms_router)
app.include_router(wms_layout_router)
app.include_router(wms_members_router)
app.include_router(wms_inbound_router)
app.include_router(wms_stock_router)
app.include_router(wms_outbound_router)
app.include_router(wms_direct_router)
app.include_router(wms_report_router)
app.include_router(wms_replacements_router)
app.include_router(wms_tenants_router)


def run_local() -> None:
    '''
        Runs the app with Uvicorn for local development. A function so its
        log message does not live at module level, where it shadowed the
        `message` of every other function.
    '''
    message = f'Starting Uvicorn server at {UVICORN_HOST}:{UVICORN_PORT}'
    logger.info(message)
    uvicorn.run('main:app', host = UVICORN_HOST, port = UVICORN_PORT, reload = True)


if __name__ == '__main__':
    run_local()

handler = Mangum(app)
