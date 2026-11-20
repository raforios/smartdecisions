'''
    What VENDER sent the WMS on a day, read from the WMS database.

    The portal shows each message and its outcome; this shows the data itself:
    the suppliers, warehouses and products a message wrote, and the lines of
    each receipt and order. A master is stored as its latest state, so a
    supplier sent twice shows what the last message left.

    The database is private: the report opens a Session Manager tunnel through
    the NAT instance, reads with the WMS user of `services/wms/.env` and closes
    the tunnel when it ends. It only reads.

    Usage:
        python -m tools.reports.wms_received                       # today
        python -m tools.reports.wms_received --day 2026-11-19
        python -m tools.reports.wms_received --client DETESIM
'''
import argparse
import json
import os
import signal
import socket
import subprocess
import time
from collections.abc import Generator, Mapping, Sequence
from contextlib import contextmanager, suppress
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import boto3
import psycopg2
import psycopg2.extras
from dotenv import dotenv_values

ENV_FILE = Path(__file__).resolve().parents[2] / 'services' / 'wms' / '.env'
NAT_NAME = 'bearsoft-private-nat'
LOCAL_PORT = 15432
TUNNEL_WAIT_SECONDS = 30

MESSAGES = '''
    SELECT m.id, m.received_at, m.kind, m.channel, m.received_by, m.accepted,
           m.withdrawn, m.document_id, m.refused,
           string_agg(i.line_number || ' ' || i.code || ' ' || i.reason, '; '
                      ORDER BY i.line_number) AS issues
      FROM wms_integration_messages m
      LEFT JOIN wms_integration_issues i ON i.message_id = m.id
     WHERE m.client = %(client)s AND (m.received_at AT TIME ZONE %(tz)s)::date = %(day)s
     GROUP BY m.id ORDER BY m.id'''

SUPPLIERS = '''
    SELECT vender_id, code, name, created_at, updated_at FROM wms_suppliers
     WHERE client = %(client)s
       AND %(day)s IN ((created_at AT TIME ZONE %(tz)s)::date,
                       (updated_at AT TIME ZONE %(tz)s)::date)
     ORDER BY vender_id'''

WAREHOUSES = '''
    SELECT vender_id, code, description, sale, lat, lng, created_at, updated_at
      FROM wms_vender_warehouses
     WHERE client = %(client)s
       AND %(day)s IN ((created_at AT TIME ZONE %(tz)s)::date,
                       (updated_at AT TIME ZONE %(tz)s)::date)
     ORDER BY vender_id'''

PRODUCTS = '''
    SELECT p.vender_id, p.sku, p.name, s.code AS supplier, p.factor, p.barcode, p.active,
           p.weight_kg_uni, p.weight_kg_pack, p.stock_min_uni, p.stock_max_uni,
           p.created_at, p.updated_at
      FROM wms_products p JOIN wms_suppliers s ON s.id = p.supplier_id
     WHERE p.client = %(client)s
       AND %(day)s IN ((p.created_at AT TIME ZONE %(tz)s)::date,
                       (p.updated_at AT TIME ZONE %(tz)s)::date)
     ORDER BY p.sku'''

RECEIPTS = '''
    SELECT r.id, r.received_at, r.document_date, r.description, s.code AS supplier,
           r.status, l.line_number, p.sku, p.name, t.lot_code, t.expiry_date, l.units, l.packages
      FROM wms_inbound_requests r
      JOIN wms_suppliers s ON s.id = r.supplier_id
      JOIN wms_inbound_lines l ON l.request_id = r.id
      JOIN wms_products p ON p.id = l.product_id
      LEFT JOIN wms_lots t ON t.id = l.lot_id
     WHERE r.client = %(client)s AND (r.received_at AT TIME ZONE %(tz)s)::date = %(day)s
     ORDER BY r.id, l.line_number'''

ORDERS = '''
    SELECT o.id, o.received_at, o.document_date, o.delivery_date, o.description,
           o.customer_code, o.customer_name, o.route_code, o.truck_code, o.status,
           l.line_number, p.sku, p.name, l.lot_code, l.units, l.packages
      FROM wms_outbound_orders o
      JOIN wms_outbound_lines l ON l.order_id = o.id
      JOIN wms_products p ON p.id = l.product_id
     WHERE o.client = %(client)s AND (o.received_at AT TIME ZONE %(tz)s)::date = %(day)s
     ORDER BY o.id, l.line_number'''

SECTIONS = (('Mensajes', MESSAGES), ('Proveedores', SUPPLIERS),
            ('Almacenes de VENDER', WAREHOUSES), ('Productos', PRODUCTS),
            ('Ingresos', RECEIPTS), ('Salidas', ORDERS))


@dataclass(frozen = True)
class Database:
    '''
        What the report needs from the WMS `.env`: where the database is,
        the WMS user and the timezone days are counted in.
    '''
    host: str
    name: str
    user: str
    password: str
    sslmode: str
    timezone: str


def read_database(path: Path) -> Database:
    '''
        The WMS settings, failing when one is missing.
    '''
    env = dotenv_values(path)
    names = {'host': 'DB_HOST', 'name': 'DATABASE', 'user': 'DB_USER',
             'password': 'DB_PASSWORD', 'sslmode': 'DB_SSLMODE', 'timezone': 'TARGET_TIMEZONE'}
    missing = [variable for variable in names.values() if not env.get(variable)]
    if missing:
        raise RuntimeError(f'Missing in {path}: {", ".join(missing)}')
    return Database(**{field: str(env[variable]) for field, variable in names.items()})


def nat_instance(session: boto3.Session) -> str:
    '''
        Id of the running NAT instance the tunnel goes through, found by its name.
    '''
    found = session.client('ec2').describe_instances(Filters = [
        {'Name': 'tag:Name', 'Values': [NAT_NAME]},
        {'Name': 'instance-state-name', 'Values': ['running']},
    ])
    return found['Reservations'][0]['Instances'][0]['InstanceId']


def port_open(port: int) -> bool:
    '''
        Whether something answers on the local port.
    '''
    with socket.socket() as probe:
        probe.settimeout(1)
        return probe.connect_ex(('127.0.0.1', port)) == 0


def stop(process: subprocess.Popen[str]) -> None:
    '''
        Stops the process group the tunnel started, if anything of it is left.
    '''
    with suppress(ProcessLookupError):
        os.killpg(process.pid, signal.SIGTERM)


@contextmanager
def tunnel(
    profile: str,
    region: str,
    db_host: str
) -> Generator[None]:
    '''
        Session Manager port forwarding from the local port to the database,
        closed on the way out. The CLI hands the forwarding to its plugin as a
        child process, so the whole process group is stopped: stopping the CLI
        alone leaves the plugin holding the port.
    '''
    if port_open(LOCAL_PORT):
        raise RuntimeError(f'Port {LOCAL_PORT} is already in use: close the other tunnel first')
    session = boto3.Session(profile_name = profile, region_name = region)
    target = {'host': [db_host], 'portNumber': ['5432'], 'localPortNumber': [str(LOCAL_PORT)]}
    command = ['aws', 'ssm', 'start-session', '--profile', profile, '--region', region,
               '--target', nat_instance(session),
               '--document-name', 'AWS-StartPortForwardingSessionToRemoteHost',
               '--parameters', json.dumps(target)]
    with subprocess.Popen(command, stdout = subprocess.DEVNULL, stderr = subprocess.PIPE,
                          text = True, start_new_session = True) as process:
        try:
            deadline = time.monotonic() + TUNNEL_WAIT_SECONDS
            while not port_open(LOCAL_PORT):
                if process.poll() is not None or time.monotonic() > deadline:
                    stop(process)
                    raise RuntimeError(f'Tunnel did not open: {process.communicate()[1]}')
                time.sleep(0.5)
            yield
        finally:
            stop(process)


def shown(
    value: Any,
    zone: ZoneInfo
) -> str:
    '''
        A cell as text: times in the service's timezone, empty for none.
    '''
    if value is None:
        return ''
    if isinstance(value, datetime):
        return value.astimezone(zone).strftime('%d/%m %H:%M:%S')
    return str(value)


def print_rows(
    title: str,
    rows: Sequence[Mapping[str, Any]],
    zone: ZoneInfo
) -> None:
    '''
        One section as an aligned table.
    '''
    print(f'\n== {title} ({len(rows)})')
    if not rows:
        return
    columns = list(rows[0])
    cells = [[shown(row[name], zone) for name in columns] for row in rows]
    widths = [max(len(name), *(len(line[i]) for line in cells))
              for i, name in enumerate(columns)]
    print('  '.join(name.ljust(width) for name, width in zip(columns, widths)))
    for line in cells:
        print('  '.join(cell.ljust(width) for cell, width in zip(line, widths)))


def report(
    database: Database,
    client: str,
    day: date
) -> None:
    '''
        Every section of the day, read with the WMS user through the open tunnel.
    '''
    zone = ZoneInfo(database.timezone)
    arguments = {'client': client, 'day': day, 'tz': database.timezone}
    with psycopg2.connect(host = '127.0.0.1', port = LOCAL_PORT, user = database.user,
                          password = database.password, dbname = database.name,
                          sslmode = database.sslmode) as connection:
        with connection.cursor(cursor_factory = psycopg2.extras.RealDictCursor) as cursor:
            print(f'{client} · {day:%d/%m/%Y} ({database.timezone})')
            for title, query in SECTIONS:
                cursor.execute(query, arguments)
                print_rows(title, cursor.fetchall(), zone)


def main() -> None:
    '''
        Reads the arguments, opens the tunnel and prints the day.
    '''
    parser = argparse.ArgumentParser(description = 'What VENDER sent the WMS on a day.')
    parser.add_argument('--day', type = date.fromisoformat, default = None,
                        help = 'YYYY-MM-DD; today by default')
    parser.add_argument('--client', default = 'DETESIM')
    parser.add_argument('--profile', default = 'deploy_ml')
    parser.add_argument('--region', default = 'us-east-1')
    args = parser.parse_args()
    database = read_database(ENV_FILE)
    day = args.day or datetime.now(ZoneInfo(database.timezone)).date()
    with tunnel(args.profile, args.region, database.host):
        report(database, args.client, day)


if __name__ == '__main__':
    main()
