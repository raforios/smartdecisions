'''
    Supplies Microservice Main Handler.

    Billing for pharmacies: the catalogue a shop sells, the batches it
    receives, and the two documents that move them — the nota de compra and
    the nota de venta. Wires the billing router and exposes the
    Lambda-friendly ASGI handler via Mangum.
'''
from collections.abc import AsyncGenerator
import socket
from datetime import date, datetime, timezone
from typing import Any
from contextlib import asynccontextmanager, contextmanager

from fastapi import Depends, FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.openapi.docs import get_swagger_ui_html
from fastapi.responses import HTMLResponse

from mangum import Mangum
from sqlalchemy import Table, func, inspect, select
from sqlalchemy.engine import Engine
from sqlalchemy.exc import SQLAlchemyError
import uvicorn

from core.api_exceptions import setup_exception_handlers
from core.db_connection import ENGINE, GET_DB_TRANSACTION, Base
from core.security import require_roles
from core.environment import load_and_validate_env_vars
from core.logger_config import custom_logger as logger
from models import MODEL_TABLES
from models.billing_tables import TABLES, LegacyBase
from routes.billing import router as billing_router
from routes.billing_cash import router as billing_cash_router
from routes.billing_catalog import router as billing_catalog_router
from routes.billing_customers import router as billing_customers_router
from routes.billing_expenses import router as billing_expenses_router
from routes.billing_payables import router as billing_payables_router
from routes.billing_purchase_orders import router as billing_purchase_orders_router
from routes.billing_receivables import router as billing_receivables_router
from routes.billing_inventory import router as billing_inventory_router
from routes.billing_manual import router as billing_manual_router
from routes.billing_exchanges import router as billing_exchanges_router
from routes.billing_returns import router as billing_returns_router
from routes.billing_reversals import router as billing_reversals_router
from routes.billing_shop import router as billing_shop_router
from routes.billing_siat import router as billing_siat_router

from schemas.health import TableHealth, TablesHealthResponse, TableState
from services import billing_contingency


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
DOCS_BASE = '/v1/billing'
OPENAPI_URL = f'{DOCS_BASE}/openapi.json'


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncGenerator[None]:
    '''
        Creates the tables that are missing when the service starts, as
        LOCALIZATION and TRADE do: SQLAlchemy builds them from the models,
        and a table that exists is left as it is.

        Raises:
            RuntimeError: The database could not be prepared; the service
                does not start on half a schema.
    '''
    try:
        Base.metadata.create_all(bind = ENGINE, tables = MODEL_TABLES)
        # The tables the services use until they move to the model (the
        # migration's steps 2 to 8); they go away with them.
        LegacyBase.metadata.create_all(bind = ENGINE, tables = TABLES)
    except SQLAlchemyError as error:
        error_msg = f'Database initialization failed on startup: {error}'
        logger.critical(error_msg, exc_info = True)
        raise RuntimeError('Database initialization failed during application startup.') from error
    message = 'Application startup: billing tables created or verified.'
    logger.info(message)
    yield

    message = 'Application shutdown: closing resources.'
    logger.info(message)


APP_CONFIG = {
    'title': 'Supplies Service',
    'description': '''
        Billing for pharmacies, on DynamoDB and multi-tenant: the owner of
        every row is the shop the token names.

        1. **Catálogo y lotes**: each SKU carries its batches, and each batch
           its own cost and shelf price — the laboratory sets both per
           purchase.
        2. **Nota de compra**: what a laboratory or distributor delivered;
           every line becomes a batch.
        3. **Nota de venta**: sells oldest-expiry-first (FEFO), takes the
           units out under a condition so two tills cannot oversell, and can
           be cancelled back into the very batches it emptied.

        Includes the counter dashboard: what was sold today, the margin it
        left, and what is about to expire.''',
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
        'Database': 'AWS DynamoDB',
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
    return tables_health(ENGINE, 'billing', MODEL_TABLES + TABLES)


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

app.include_router(billing_router)
app.include_router(billing_cash_router)
app.include_router(billing_catalog_router)
app.include_router(billing_customers_router)
app.include_router(billing_expenses_router)
app.include_router(billing_receivables_router)
app.include_router(billing_purchase_orders_router)
app.include_router(billing_payables_router)
app.include_router(billing_inventory_router)
app.include_router(billing_manual_router)
app.include_router(billing_exchanges_router)
app.include_router(billing_returns_router)
app.include_router(billing_reversals_router)
app.include_router(billing_shop_router)
app.include_router(billing_siat_router)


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

# The Lambda answers two kinds of caller. API Gateway sends HTTP events, which
# Mangum turns into ASGI; EventBridge sends the contingency run, which has no
# request at all and would make Mangum fail looking for one. The dispatch below
# is the only place that has to know the difference — the same one QUOTES uses.
_asgi_handler = Mangum(app)

# What the scheduled event carries, from `ci/api/create_schedules.sh`.
_CONTINGENCY_TASK = 'siat_contingency'


def handler(
    event: dict[str, Any],
    context: Any
) -> Any:
    '''
        Lambda entry point.

        Args:
            event (dict[str, Any]): Raw Lambda event.
            context (Any): Lambda context, passed through to Mangum.

        Returns:
            Any: The HTTP response, or what the contingency run touched.
    '''
    if isinstance(event, dict) and event.get('task') == _CONTINGENCY_TASK:
        # Outside a request there is no dependency to open the session: the
        # run takes the same transaction a route gets.
        with contextmanager(GET_DB_TRANSACTION)() as db:
            done = billing_contingency.run_scheduled(db)
        message = f'Scheduled SIAT contingency run touched {len(done)} row(s).'
        logger.info(message)
        return {'touched': done}
    return _asgi_handler(event, context)
