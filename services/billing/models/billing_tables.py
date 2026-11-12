'''
    Billing: the last legacy table, in BILLING's own database.

    The per-shop settings the SIAT logic still reads as documents (its codes,
    counters and contingencies), with the shop (`owner`) in the primary key:
    a query without it cannot even name a row. It goes away when the rest of
    the SIAT moves to the relational model (step 8).

    | Table                   | Primary key        |
    |-------------------------|--------------------|
    | billing_legacy_settings | owner, setting_key |

    The name carries the service's prefix and lives here, not in the .env:
    the model is the one place that names a table.
'''
from typing import Any

from sqlalchemy import JSON, String
from sqlalchemy.dialects import postgresql
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


OWNER_LENGTH = 120


class LegacyBase(DeclarativeBase):  # pylint: disable=too-few-public-methods
    '''
        The tables the services use until they move to the relational model
        (models/billing*.py, docs/billing/modelo_datos_tecnico.md). Their own
        metadata, so both can name the same table while the migration runs;
        this module goes away with `billing_store` when it ends.
    '''


def _document() -> JSON:
    '''A nested document: JSONB in PostgreSQL (indexable), JSON in the tests.'''
    return JSON().with_variant(postgresql.JSONB(), 'postgresql')


class SettingRow(LegacyBase):  # pylint: disable=too-few-public-methods
    '''
        One per-shop setting: the shop's configuration, a document counter,
        the SIN's codes, a contingency. The key says which; the value is its
        document, as it was in DynamoDB.
    '''
    __tablename__ = 'billing_legacy_settings'
    owner: Mapped[str] = mapped_column(String(OWNER_LENGTH), primary_key = True)
    setting_key: Mapped[str] = mapped_column(String(120), primary_key = True)
    value: Mapped[dict[str, Any]] = mapped_column(_document(), default = dict)


# BILLING's tables, created by SQLAlchemy when the service starts. The
# metadata is shared with anything else built on Base, so the list is explicit.
TABLES = [SettingRow.__table__]
