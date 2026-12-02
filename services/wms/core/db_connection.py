'''
    Database Connection

    Taken from LOCALIZATION and TRADE, tested there with MySQL and PostgreSQL,
    with four changes for this platform:

        - Lambda: every concurrent execution is its own process with its own
          pool, so the pool size comes from the .env (one connection per
          process until an RDS Proxy sits in front).
        - SSL: the shared instance only accepts encrypted connections; the
          mode comes from the .env so a MySQL service is not forced into it.
        - SQLite (the tests): no pool sizes, and one connection shared by
          every session so an in-memory database lives for the whole run.
        - Time zone: a PostgreSQL session runs in the service's zone
          (TARGET_TIMEZONE), so the database stamps a row's creation and
          every time comes back with that zone's offset.
'''
import threading
from collections.abc import Callable, Generator
from zoneinfo import ZoneInfo

from fastapi import Header
from jose import JWTError, jwt
from sqlalchemy import URL, create_engine, inspect, text
from sqlalchemy.engine.base import Engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker
from sqlalchemy.pool import StaticPool

from core.environment import load_and_validate_env_vars
from core.security import ALGORITHM, SECRET_KEY

ENV_VARS = load_and_validate_env_vars(
    {
        'DB_USER': str,
        'DB_PASSWORD': str,
        'DB_HOST': str,
        'DATABASE': str,
        'DB_PORT': int,
        'DB_DIALECT': str,
        'DB_POOL_SIZE': int,
        'DB_MAX_OVERFLOW': int,
        'DB_SSLMODE': str,
        'TARGET_TIMEZONE': str
    }
)


class Base(DeclarativeBase):  # pylint: disable=too-few-public-methods
    '''
        Base class of every SQLAlchemy model of the service.
    '''


def get_database_engine(db_dialect: str) -> Engine:
    '''
        Creates the SQLAlchemy engine for the configured database.

        Args:
            db_dialect (str): The dialect and driver, e.g. 'postgresql+psycopg2',
                'mysql+pymysql' or 'sqlite+pysqlite'.

        Returns:
            Engine: The configured database engine.

        Raises:
            ValueError: If the URL cannot be built from the configuration.
            RuntimeError: For any other error while creating the engine.
    '''
    try:
        if db_dialect.startswith('sqlite'):
            return create_engine(
                URL.create(db_dialect, database = ENV_VARS['DATABASE']),
                connect_args = {'check_same_thread': False},
                poolclass = StaticPool
            )
        url_database = URL.create(
            db_dialect,
            username = ENV_VARS['DB_USER'],
            password = ENV_VARS['DB_PASSWORD'],
            host = ENV_VARS['DB_HOST'],
            database = ENV_VARS['DATABASE'],
            port = ENV_VARS['DB_PORT']
        )
        connect_args = ({'sslmode': ENV_VARS['DB_SSLMODE'],
                         'options': f"-c timezone={ENV_VARS['TARGET_TIMEZONE']}"}
                        if db_dialect.startswith('postgresql') else {})
        return create_engine(
            url_database,
            connect_args = connect_args,
            pool_pre_ping = True,
            pool_size = ENV_VARS['DB_POOL_SIZE'],
            max_overflow = ENV_VARS['DB_MAX_OVERFLOW'],
            pool_timeout = 30,
            echo = False
        )
    except ValueError as val_e:
        raise ValueError(
            f'Error creating database URL or engine: {val_e}. Check DB_PORT or dialect.'
        ) from val_e
    except Exception as general_e:
        raise RuntimeError(
            f'An unexpected error occurred while creating the database engine: {general_e}'
        ) from general_e


def get_db_session(engine: Engine) -> Callable[[], Generator[Session, None, None]]:
    '''
        Returns a generator function that provides a database session.

        Args:
            engine (Engine): The database engine to use.

        Returns:
            Callable: A generator function to obtain a DB session; FastAPI
                closes it when the request ends.
    '''
    session_factory = sessionmaker(autocommit = False, autoflush = False, bind = engine)

    def _get_db() -> Generator[Session, None, None]:
        '''
            Opens a session for one request and always closes it.
        '''
        db: Session = session_factory()
        try:
            yield db
        finally:
            db.close()
    return _get_db


ENGINE: Engine = get_database_engine(ENV_VARS['DB_DIALECT'])
GET_DB_DEPENDENCY: Callable = get_db_session(ENGINE)  # pylint: disable=invalid-name


def get_db_transaction(engine: Engine) -> Callable[[], Generator[Session, None, None]]:
    '''
        Returns a generator function that provides a session holding one
        transaction: committed when the operation ends well, rolled back when
        it raises. Neither the controllers nor the services commit.

        Routes declare it with `scope = 'function'`, so the commit happens
        before the response is sent: a commit that fails answers with an
        error, never with a 200 over data that was not saved.

        Args:
            engine (Engine): The database engine to use.

        Returns:
            Callable: A generator function to obtain a transactional session.
    '''
    session_factory = sessionmaker(autocommit = False, autoflush = False, bind = engine)

    def _get_db() -> Generator[Session, None, None]:
        '''
            Opens a session for one operation, commits or rolls it back, and
            always closes it.
        '''
        db: Session = session_factory()
        try:
            yield db
            db.commit()
        except Exception:
            db.rollback()
            raise
        finally:
            db.close()
    return _get_db


GET_DB_TRANSACTION: Callable = get_db_transaction(ENGINE)  # pylint: disable=invalid-name

# The service's zone, for a time the database hands back without one: SQLite,
# the tests' database, keeps none.
TIMEZONE = ZoneInfo(ENV_VARS['TARGET_TIMEZONE'])


# ---------------------------------------------------------------------------
# ONE DATABASE PER CLIENT: a company with its own database is served there
# ---------------------------------------------------------------------------
#
# A company that comes through a partner whose policy is one database per
# client has its own database in the same instance, owned by the service's
# user; every other company stays in the shared one (DATABASE). The shared
# database keeps the registry: which database each company uses
# (`wms_client_subdomains.database_name`). The session of a request opens on
# the database of the company the token names; a request without a valid
# token, and the service's own work, use the shared one. Each database is
# brought to the last migration the first time a process opens it.

TENANT_REGISTRY = 'wms_client_subdomains'
# What brings a database to the service's schema: the migrations and the
# parameters' seed, registered by main.py (they live there and in
# service_parameters.py, which import this module).
TENANT_SETUP: list[Callable[[Engine], object]] = []
_TENANT_ENGINES: dict[str, Engine] = {}
_TENANT_LOCK = threading.Lock()


def database_of(client: str | None) -> str | None:
    '''
        The database a company has of its own, as the registry in the shared
        database says; None when it lives in the shared one.

        Args:
            client (str | None): The company the token names.

        Returns:
            str | None: The database's name, or None.
    '''
    if not client or ENV_VARS['DB_DIALECT'].startswith('sqlite'):
        return None
    with ENGINE.connect() as connection:
        if TENANT_REGISTRY not in inspect(connection).get_table_names():
            return None
        return connection.execute(
            text(f'SELECT database_name FROM {TENANT_REGISTRY} WHERE client = :client'),
            {'client': client}).scalar()


def tenant_engine(database: str) -> Engine:
    '''
        The engine of a company's own database, created once per process and
        brought to the last migration before its first session.

        Args:
            database (str): The database's name.

        Returns:
            Engine: Its engine.
    '''
    with _TENANT_LOCK:
        engine = _TENANT_ENGINES.get(database)
        if engine is None:
            options = {'sslmode': ENV_VARS['DB_SSLMODE'],
                       'options': f"-c timezone={ENV_VARS['TARGET_TIMEZONE']}"}
            engine = create_engine(ENGINE.url.set(database = database), connect_args = options,
                                   pool_pre_ping = True, pool_size = ENV_VARS['DB_POOL_SIZE'],
                                   max_overflow = ENV_VARS['DB_MAX_OVERFLOW'], pool_timeout = 30)
            for setup in TENANT_SETUP:
                setup(engine)
            _TENANT_ENGINES[database] = engine
        return engine


def client_of(authorization: str | None) -> str | None:
    '''
        The company a bearer token names, or None when there is no valid one:
        the endpoint's own security refuses that request anyway.
    '''
    try:
        payload = jwt.decode(authorization.split(' ', 1)[1], SECRET_KEY, algorithms = [ALGORITHM])
    except (AttributeError, IndexError, JWTError):
        return None
    return payload.get('client') or payload.get('email')


def get_tenant_transaction() -> Callable[..., Generator[Session, None, None]]:
    '''
        Like `get_db_transaction`, on the database of the company the token
        names: its own, or the shared one.

        Returns:
            Callable: A generator function to obtain a transactional session.
    '''
    shared = sessionmaker(autocommit = False, autoflush = False, bind = ENGINE)

    def _get_db(authorization: str | None = Header(None)) -> Generator[Session, None, None]:
        '''
            Opens a session on the caller's database for one operation,
            commits or rolls it back, and always closes it.
        '''
        database = database_of(client_of(authorization))
        db: Session = (sessionmaker(autocommit = False, autoflush = False,
                                    bind = tenant_engine(database))() if database else shared())
        try:
            yield db
            db.commit()
        except Exception:
            db.rollback()
            raise
        finally:
            db.close()
    return _get_db


GET_DB_TRANSACTION = get_tenant_transaction()  # pylint: disable=invalid-name
