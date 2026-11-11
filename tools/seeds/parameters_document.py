'''
    Reads `docs/parametros.md`, the single definition of the business values.

    Pure and free of any service: the seed of each service's own
    `<service>_parameters` table and the tests of that service read the same
    rows from here, so there is no second list to drift.
'''
import json
import re
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path
from typing import Any

DOCUMENT = Path(__file__).resolve().parents[2] / 'docs' / 'parametros.md'

# «| finance | CODE | NUMBER | 3 | What it governs |»
_ROW = re.compile(
    r'^\|\s*([a-z_]+)\s*\|\s*([A-Z0-9_]+)\s*\|\s*(NUMBER|TEXT|LIST)\s*'
    r'\|\s*(.+?)\s*\|\s*(.+?)\s*\|\s*$'
)


@dataclass(frozen = True)
class DocumentRow:
    '''
        One business value as the document defines it.
    '''
    scope: str
    code: str
    kind: str
    raw: str
    description: str

    @property
    def value(self) -> Decimal | str | list[str]:
        '''
            The value in its type: a NUMBER as Decimal (what DynamoDB
            stores), a LIST split on spaces, a TEXT as written.
        '''
        if self.kind == 'NUMBER':
            return Decimal(self.raw)
        if self.kind == 'LIST':
            return self.raw.split()
        return self.raw


def read_rows(
    scope: str | None = None,
    document: Path = DOCUMENT
) -> list[DocumentRow]:
    '''
        The rows of the document, of one scope or of all.

        Args:
            scope (str | None): `global`, a service name, or None for all.
            document (Path): The document to read.

        Returns:
            list[DocumentRow]: The rows, in the document's order.
    '''
    rows = [DocumentRow(*match.groups())
            for match in map(_ROW.match, document.read_text(encoding = 'utf-8').splitlines())
            if match]
    return [row for row in rows if scope is None or row.scope == scope]


def write_rows(
    table: Any,
    rows: list[DocumentRow]
) -> None:
    '''
        Writes the rows into a service's parameters table, one item per code.
        The seed and every service's tests write them the same way.

        Args:
            table (Any): The boto3 DynamoDB Table.
            rows (list[DocumentRow]): The rows to write.
    '''
    with table.batch_writer() as batch:
        for row in rows:
            batch.put_item(Item = {'code': row.code, 'value': row.value,
                                   'value_type': row.kind, 'description': row.description})


def values(scope: str) -> dict[str, Decimal | str | list[str]]:
    '''
        The values of one service as its table stores them: what a service's
        tests load in memory, with no AWS and no simulated table.

        Args:
            scope (str): The service, as the document names it.

        Returns:
            dict[str, Decimal | str | list[str]]: {code: value}.
    '''
    return {row.code: row.value for row in read_rows(scope)}


def _sql_text(value: str) -> str:
    '''
        A string as a PostgreSQL literal: quotes doubled, nothing else.

        Args:
            value (str): The text.

        Returns:
            str: The quoted literal.
    '''
    return "'" + value.replace("'", "''") + "'"


def _json_value(row: DocumentRow) -> str:
    '''
        A row's value as JSON, a NUMBER exactly as the document writes it.

        Args:
            row (DocumentRow): The row.

        Returns:
            str: The JSON text.
    '''
    if row.kind == 'NUMBER':
        return row.raw
    return json.dumps(row.value, ensure_ascii = False)


def parameters_sql(
    table_name: str,
    rows: list[DocumentRow]
) -> str:
    '''
        The rows as the SQL that seeds a service's parameters table on
        PostgreSQL, applied with psql like the schema. Re-applying it writes
        the document's values again, as the DynamoDB seed does.

        Args:
            table_name (str): The service's `<service>_parameters` table.
            rows (list[DocumentRow]): The rows to write.

        Returns:
            str: One INSERT per code, each replacing what the table held.
    '''
    header = (f'-- {table_name}: generated from docs/parametros.md with\n'
              '-- tools/seeds/seed_service_parameters.py --sql. Applied with psql.\n')
    statements = [
        f'INSERT INTO {table_name} (code, value, description)\n'
        f'VALUES ({_sql_text(row.code)}, {_sql_text(_json_value(row))}, '
        f'{_sql_text(row.description)})\n'
        'ON CONFLICT (code) DO UPDATE SET value = excluded.value, '
        'description = excluded.description;'
        for row in rows]
    return header + '\n'.join(statements) + '\n'
