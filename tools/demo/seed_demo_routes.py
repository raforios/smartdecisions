'''
    Prepares the routes of a demo day for the two demo companies.

    A demo of Rutas needs something to show: plans for the day, a plan in a bad
    order to optimise, routes run on previous days to compare against their
    plans, and the stock the sellers sell from. The companies are ours and
    invented, so all of it is generated here — and it goes through
    OPTIMIZATION's own functions, so it passes the same geofences and the same
    stock draw-down as a seller on the street.

    Every plan starts and ends at the company's base point —set here as the
    company's route parameter— so a seller testing from the office can open
    and close the route. The base point is BearSoft's office for both
    companies; start and end are open in the product, this is the demo's
    choice.

    Run it the morning of the demo, with that date:

        python -m tools.demo.seed_demo_routes                 # simulation, today
        python -m tools.demo.seed_demo_routes --date 2026-10-07 --yes

    Re-running a date skips the plans that already exist.

    It also writes `tools/demo/samples/stock_<company>.xlsx`, the stock template
    filled with each company's SKUs, to try the stock upload in Rutas.
'''
import argparse
import importlib.util
import io
import os
import random
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import boto3
import pandas as pd
from boto3.dynamodb.conditions import Key
from boto3.resources.base import ServiceResource
from dotenv import load_dotenv

from tools.service_modules import service_module, service_path

PROFILE = 'deploy_ml'
REGION = 'us-east-1'

ROOT = Path(__file__).resolve().parents[2]
COMMERCIAL_PATH = service_path('commercial')
# The service validates its environment on import, so it is loaded first; it
# also reads its business values from `commercial_parameters` on import, with
# the same account the rest of this tool writes to.
load_dotenv(COMMERCIAL_PATH / '.env')
os.environ.setdefault('AWS_PROFILE', PROFILE)
os.environ.setdefault('AWS_DEFAULT_REGION', REGION)

EXCEPTIONS = service_module('commercial', 'core.exceptions')
UTILS = service_module('commercial', 'core.utils')
STOCK_SCHEMAS = service_module('commercial', 'schemas.daily_stock')
ROUTE_SCHEMAS = service_module('commercial', 'schemas.localization')
SETTINGS_SCHEMAS = service_module('commercial', 'schemas.optimization_settings')
STOCK = service_module('commercial', 'services.daily_stock')
ROUTES = service_module('commercial', 'services.localization')
EXECUTED = service_module('commercial', 'services.localization_executed')
SETTINGS = service_module('commercial', 'services.optimization_settings')

BUCKET = 'ml-data-file-handler'
ZONE = ZoneInfo('America/La_Paz')
SAMPLES = ROOT / 'tools' / 'demo' / 'samples'

# The visit order is ML_FUNCTIONS'. This tool has no user token
# to ask for it by HTTP, so it runs ML_FUNCTIONS' own pure module, loaded from
# its file: the same order the product proposes, from the one copy of it.
_ROUTING_SPEC = importlib.util.spec_from_file_location(
    'ml_functions_routing', ROOT / 'services' / 'ml_functions' / 'services' / 'routing.py')
ML_ROUTING = importlib.util.module_from_spec(_ROUTING_SPEC)
_ROUTING_SPEC.loader.exec_module(ML_ROUTING)
TWO_OPT_PASSES = UTILS.load_parameters({'ROUTES_TWO_OPT_PASSES': int})['ROUTES_TWO_OPT_PASSES']

# The tables, by the names COMMERCIAL's own .env gives them.
DATASETS_TABLE = os.environ['DYNAMODB_TABLE_NAME_INGEST_DATASETS']
CLIENTS_TABLE = os.environ['DYNAMODB_TABLE_NAME_INGEST_CLIENTS']
SELLERS_TABLE = os.environ['DYNAMODB_TABLE_NAME_INGEST_SELLERS']
PLANNED_TABLE = os.environ['DYNAMODB_TABLE_NAME_OPTIMIZATION_PLANNED_ROUTES']
EXECUTED_TABLE = os.environ['DYNAMODB_TABLE_NAME_OPTIMIZATION_EXECUTED_ROUTES']

DEPOT_NAME = 'BearSoft'
DEPOT = (-16.543376949529225, -68.0718549258045)

SELLERS_PER_COMPANY = 4
STOPS_PER_PLAN = 10
PAST_DAYS = 3
GEOFENCE_METRES = 300.0
SEED = 20261005

# Stock template headers, in the order of `plantilla_stock.xlsx`.
STOCK_HEADERS = {'snapshot_date': 'Fecha', 'product_id': 'Producto ID',
                 'product_name': 'Producto', 'on_hand': 'Existencia',
                 'committed': 'Comprometido'}


@dataclass(frozen = True)
class Company:
    '''
        A demo company and the user its first seller logs in with.
    '''
    owner: str
    slug: str
    seller_user: str


COMPANIES = (
    Company('Distribuidora Andina S.R.L.', 'andina', 'vendedor.demo@bearsoft.com.bo'),
    Company('Comercial Illimani S.R.L.', 'illimani', 'vendedor@raforios.com'),
)


def _session() -> boto3.Session:
    '''
        The deployment profile.

        Returns:
            boto3.Session: Session with our credentials.
    '''
    return boto3.Session(profile_name = PROFILE, region_name = REGION)


def _query(
    resource: ServiceResource,
    table: str,
    owner: str
) -> list[dict[str, Any]]:
    '''
        Every item of one owner in an INGEST table.

        Args:
            resource: DynamoDB resource.
            table (str): Table name.
            owner (str): Owner key.

        Returns:
            list[dict[str, Any]]: The items.
    '''
    items: list[dict[str, Any]] = []
    arguments: dict[str, Any] = {'KeyConditionExpression': Key('owner_email').eq(owner)}
    while True:
        page = resource.Table(table).query(**arguments)
        items.extend(page['Items'])
        if 'LastEvaluatedKey' not in page:
            return items
        arguments['ExclusiveStartKey'] = page['LastEvaluatedKey']


def _stock_frame(
    resource: ServiceResource,
    owner: str
) -> pd.DataFrame:
    '''
        The company's stock photo as COMMERCIAL stored it.

        Args:
            resource: DynamoDB resource.
            owner (str): Owner key.

        Returns:
            pd.DataFrame: product_id, product_name, on_hand, committed.
    '''
    datasets = [item for item in resource.Table(DATASETS_TABLE).scan()['Items']
                if item.get('owner_email') == owner and item.get('stock_s3_key')]
    key = max(datasets, key = lambda item: item['created_at'])['stock_s3_key']
    body = _session().client('s3').get_object(Bucket = BUCKET, Key = key)['Body'].read()
    frame = pd.read_csv(io.BytesIO(body))
    # The file keeps every monthly photo: the day opens with the latest one.
    if 'snapshot_date' in frame.columns:
        frame = frame[frame['snapshot_date'] == frame['snapshot_date'].max()].copy()
    frame['available'] = (frame['on_hand'] - frame.get('committed', 0).fillna(0)).clip(lower = 0)
    return frame[frame['available'] > 0]


def _portfolios(clients: list[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    '''
        The clients with coordinates of the busiest sellers.

        Args:
            clients (list[dict[str, Any]]): The client master of the company.

        Returns:
            dict[str, list[dict[str, Any]]]: Seller name to their clients.
    '''
    by_seller: dict[str, list[dict[str, Any]]] = {}
    for client in clients:
        if client.get('seller') and client.get('latitude') and client.get('longitude'):
            by_seller.setdefault(client['seller'], []).append(client)
    ranked = sorted(by_seller, key = lambda seller: len(by_seller[seller]), reverse = True)
    return {seller: by_seller[seller] for seller in ranked[:SELLERS_PER_COMPANY]}


def _ordered(
    clients: list[dict[str, Any]],
    shuffle: random.Random | None = None
) -> list[dict[str, Any]]:
    '''
        Clients in visiting order from the depot: OPTIMIZATION's own order, or
        shuffled when the plan is meant to be optimised.

        Args:
            clients (list[dict[str, Any]]): Clients to visit.
            shuffle (random.Random | None): Generator for a deliberately bad order.

        Returns:
            list[dict[str, Any]]: Clients in order.
    '''
    if shuffle is not None:
        bad = list(clients)
        shuffle.shuffle(bad)
        return bad
    points = [list(DEPOT)] + [[float(c['latitude']), float(c['longitude'])]
                              for c in clients]
    order = ML_ROUTING.order_points(points, TWO_OPT_PASSES)
    return [clients[index - 1] for index in order if index != 0]


BASE_POINT = ROUTE_SCHEMAS.RouteEndpointSchema(name = DEPOT_NAME, latitude = DEPOT[0],
                                               longitude = DEPOT[1])


def _plan_points(clients: list[dict[str, Any]]) -> list[ROUTE_SCHEMAS.PlannedPointSchema]:
    '''
        The clients as stops. The base point is the plan's start and end, not
        a stop.

        Args:
            clients (list[dict[str, Any]]): Clients in visiting order.

        Returns:
            list[PlannedPointSchema]: The stops.
    '''
    return [ROUTE_SCHEMAS.PlannedPointSchema(secuencial = position, point_name = c['name'][:100],
                                             client_id = c['id'],
                                             latitude = float(c['latitude']),
                                             longitude = float(c['longitude']))
            for position, c in enumerate(clients, start = 1)]


def _create_plan(
    resource: ServiceResource,
    owner: str,
    header: dict[str, Any],
    clients: list[dict[str, Any]]
) -> dict[str, Any] | None:
    '''
        Creates and activates a plan, or skips it when its code exists.

        Args:
            resource: DynamoDB resource.
            owner (str): Owner key.
            header (dict[str, Any]): route_code, route_name, seller, plan_date.
            clients (list[dict[str, Any]]): Clients in visiting order.

        Returns:
            dict[str, Any] | None: The plan, or None when it already existed.
    '''
    existing = {plan['route_code'] for plan in ROUTES.list_planned_routes(resource, owner)}
    if header['route_code'] in existing:
        return None
    plan = ROUTES.create_planned_route(resource, owner, ROUTE_SCHEMAS.PlannedRouteCreateSchema(
        **header, points = _plan_points(clients),
        start_point = BASE_POINT, end_point = BASE_POINT
    ))
    return ROUTES.update_planned_route_status(resource, owner, plan['id'],
                                              ROUTE_SCHEMAS.PlannedRouteStatusEnum.ACTIVE)


def _draw_visit(
    stock: pd.DataFrame,
    rng: random.Random
) -> tuple[ROUTE_SCHEMAS.VisitOutcome, list[STOCK_SCHEMAS.SaleItemSchema]]:
    '''
        What happened at one stop, and what was sold there.

        Args:
            stock (pd.DataFrame): The day's stock, with `available`.
            rng (random.Random): The run's generator.

        Returns:
            tuple[VisitOutcome, list[SaleItemSchema]]: The outcome and the
                lines sold; no lines unless it was a sale.
    '''
    outcomes = ROUTE_SCHEMAS.VisitOutcome
    outcome = rng.choices([outcomes.SALE, outcomes.NO_SALE, outcomes.CLOSED],
                          weights = [0.65, 0.25, 0.10])[0]
    if outcome is not outcomes.SALE:
        return outcome, []
    # Only SKUs with room to spare: a demo sale should not be the one that
    # empties a shelf.
    plenty = stock[stock['available'] >= 50]
    picked = plenty.sample(min(rng.randint(1, 3), len(plenty)),
                           random_state = rng.randint(0, 9999))
    return outcome, [STOCK_SCHEMAS.SaleItemSchema(sku = str(row['product_id']),
                                                  quantity = rng.randint(1, 4))
                     for _, row in picked.iterrows()]


def _register_visit(
    account: tuple,
    point: dict[str, Any],
    visit: tuple[ROUTE_SCHEMAS.VisitOutcome, list[STOCK_SCHEMAS.SaleItemSchema]],
    order_id: str | None
) -> None:
    '''
        Registers a stop through OPTIMIZATION, as the phone would.

        Args:
            account (tuple): DynamoDB resource and owner key.
            point (dict[str, Any]): Route, time, position and client.
            visit (tuple[VisitOutcome, list[SaleItemSchema]]): Outcome and
                lines sold.
            order_id (str | None): Order number when something was sold.

        Returns:
            None
    '''
    resource, owner = account
    outcome, items = visit
    try:
        EXECUTED.register_executed_point(resource, owner, ROUTE_SCHEMAS.ExecutedPointCreateSchema(
            **point, outcome = outcome, items = items, order_id = order_id
        ))
    except EXCEPTIONS.InvalidInputError:
        # The shelf ran out, as it would on the street: the visit stays,
        # without the sale.
        EXECUTED.register_executed_point(resource, owner, ROUTE_SCHEMAS.ExecutedPointCreateSchema(
            **point, outcome = ROUTE_SCHEMAS.VisitOutcome.NO_SALE
        ))


def _run_plan(
    resource: ServiceResource,
    owner: str,
    plan: dict[str, Any],
    run: tuple[str, pd.DataFrame, random.Random]
) -> int:
    '''
        Runs a past plan as a seller would: starts at the depot, visits most
        stops —selling at some, finding others closed—, skips a few, and closes
        back at the depot.

        Args:
            resource: DynamoDB resource.
            owner (str): Owner key.
            plan (dict[str, Any]): The plan, of a past day.
            run (tuple[str, pd.DataFrame, random.Random]): Who runs it, the
                stock to sell from and the generator.

        Returns:
            int: Visits registered.
    '''
    seller, stock, rng = run
    clock = datetime.combine(date.fromisoformat(plan['plan_date']), datetime.min.time(),
                             ZONE).replace(hour = 8)
    route = EXECUTED.create_executed_route(resource, owner, ROUTE_SCHEMAS.ExecutedRouteCreateSchema(
        seller = seller, start_time = clock.isoformat(), planned_route_id = plan['id'],
        start_latitude = DEPOT[0], start_longitude = DEPOT[1],
        max_distance_start_point = GEOFENCE_METRES
    ))
    visits = 0
    for stop in plan['points']:
        clock += timedelta(minutes = rng.randint(15, 30))
        if rng.random() < 0.2:
            continue                                     # a stop not reached
        visit = _draw_visit(stock, rng)
        point = {'executed_route_id': route['id'], 'timestamp': clock.isoformat(),
                 'latitude': float(stop['latitude']), 'longitude': float(stop['longitude']),
                 'client_id': stop.get('client_id')}
        order_id = f'{plan["route_code"]}-{visits + 1}' if visit[1] else None
        _register_visit((resource, owner), point, visit, order_id)
        visits += 1
    clock += timedelta(minutes = 40)
    EXECUTED.close_executed_route(resource, owner, route['id'],
                                  ROUTE_SCHEMAS.ExecutedRouteUpdateSchema(
        end_time = clock.isoformat(), end_latitude = DEPOT[0], end_longitude = DEPOT[1],
        max_distance_end_point = GEOFENCE_METRES
    ))
    return visits


def _load_stock(
    resource: ServiceResource,
    owner: str,
    day: date,
    stock: pd.DataFrame
) -> None:
    '''
        Opens a day with the company's stock.

        Args:
            resource: DynamoDB resource.
            owner (str): Owner key.
            day (date): The day.
            stock (pd.DataFrame): The stock photo.
    '''
    # A product with no price cannot be sold on the street: it stays out of
    # the day, as it would from a stock file loaded by hand.
    priced = stock[stock['unit_price'].notna()]
    items = [
        STOCK_SCHEMAS.StockItemLoadSchema(
            sku = str(row['product_id']),
            product_name = str(row.get('product_name') or '')[:150] or None,
            quantity = float(row['available']),
            unit_price = float(row['unit_price']),
            unit_cost = None if pd.isna(row.get('unit_cost')) else float(row['unit_cost']))
        for _, row in priced.iterrows()
    ]
    load = STOCK_SCHEMAS.DailyStockLoadSchema(date = day.isoformat(), items = items)
    STOCK.load_daily_stock(resource, owner, load)


def _write_stock_sample(
    company: Company,
    stock: pd.DataFrame,
    day: date
) -> Path:
    '''
        The stock template filled with the company's SKUs, to try the upload.

        Args:
            company (Company): The company.
            stock (pd.DataFrame): The stock photo.
            day (date): The date the sample carries.

        Returns:
            Path: Where it was written.
    '''
    frame = stock.assign(snapshot_date = day.isoformat())
    columns = [column for column in STOCK_HEADERS if column in frame.columns]
    sample = frame[columns].rename(columns = STOCK_HEADERS)
    destination = SAMPLES / f'stock_{company.slug}.xlsx'
    sample.to_excel(destination, index = False, sheet_name = 'Datos')
    return destination


def _link_seller(
    resource: ServiceResource,
    company: Company,
    seller: str
) -> None:
    '''
        Makes the company's seller user the one behind its busiest seller, so
        the phone shows that seller's plans. A link that exists is left alone.

        Args:
            resource: DynamoDB resource.
            company (Company): The company.
            seller (str): Seller name as the file writes it.
    '''
    linked = [item for item in _query(resource, SELLERS_TABLE, company.owner)
              if item.get('user_email') == company.seller_user]
    if linked:
        return
    resource.Table(SELLERS_TABLE).update_item(
        Key = {'owner_email': company.owner, 'id': seller},
        UpdateExpression = 'SET user_email = :u',
        ExpressionAttributeValues = {':u': company.seller_user}
    )


def _seed_seller_day(
    account: tuple,
    when: tuple[date, int],
    portfolio: tuple[str, list[dict[str, Any]]],
    run: tuple[str, pd.DataFrame, random.Random]
) -> None:
    '''
        One seller's plan for one day and, on a past day, its run.

        Args:
            account (tuple): DynamoDB resource and owner key.
            when (tuple[date, int]): The day and how many days before the demo
                it falls; zero is the demo day, which is planned but not run.
            portfolio (tuple[str, list[dict[str, Any]]]): The seller and their
                clients.
            run (tuple[str, pd.DataFrame, random.Random]): Who runs it, the
                stock to sell from and the generator.

        Returns:
            None
    '''
    resource, owner = account
    day, offset = when
    seller, clients = portfolio
    rng = run[2]
    chosen = rng.sample(clients, min(STOPS_PER_PLAN, len(clients)))
    plan = _create_plan(resource, owner, {
        'route_code': f'DEMO-{seller[:20].upper().replace(" ", "_")}-{day}',
        'route_name': f'{seller} — {day.strftime("%d/%m")}',
        'seller': seller, 'plan_date': day
    }, _ordered(chosen))
    if plan and offset > 0:
        visits = _run_plan(resource, owner, plan, run)
        print(f'  {day} {seller}: plan y recorrido ({visits} visitas)')
    elif plan:
        print(f'  {day} {seller}: plan del día')


def seed_company(
    resource: ServiceResource,
    company: Company,
    demo_day: date,
    write: bool
) -> None:
    '''
        Plans, past runs, stock and the stock sample of one company.

        Args:
            resource: DynamoDB resource.
            company (Company): The company.
            demo_day (date): The day of the demo.
            write (bool): False to report without writing.
    '''
    rng = random.Random(f'{SEED}{company.slug}{demo_day}')
    stock = _stock_frame(resource, company.owner)
    portfolios = _portfolios(_query(resource, CLIENTS_TABLE, company.owner))
    linked = {item['id']: item.get('user_email')
              for item in _query(resource, SELLERS_TABLE, company.owner)}
    print(f'\n{company.owner}: {len(stock)} SKU con stock, vendedores {list(portfolios)}')
    if not write:
        return

    SETTINGS.save_route_settings(resource, company.owner,
                                 SETTINGS_SCHEMAS.RouteSettingsSchema(base_point = BASE_POINT))
    sample = _write_stock_sample(company, stock, demo_day)
    print(f'  archivo de stock -> {sample}')
    _link_seller(resource, company, next(iter(portfolios)))
    linked[next(iter(portfolios))] = linked.get(next(iter(portfolios))) or company.seller_user

    for offset in range(PAST_DAYS, -1, -1):
        day = demo_day - timedelta(days = offset)
        _load_stock(resource, company.owner, day, stock)
        for seller, clients in portfolios.items():
            _seed_seller_day((resource, company.owner), (day, offset), (seller, clients),
                             (linked.get(seller) or seller, stock, rng))

    pool = [client for clients in portfolios.values() for client in clients]
    bad = _create_plan(resource, company.owner, {
        'route_code': f'DEMO-OPTIMIZAR-{demo_day}',
        'route_name': f'Ruta para optimizar — {demo_day.strftime("%d/%m")}',
        'plan_date': demo_day
    }, _ordered(rng.sample(pool, min(12, len(pool))), shuffle = rng))
    if bad:
        print(f'  {demo_day}: plan en mal orden para Optimizar')


def reset_demo(
    resource: ServiceResource,
    owner: str,
    days: set
) -> tuple[int, int]:
    '''
        Deletes the DEMO-* plans of the given days and the runs made against
        them. Nothing else of the company is touched.

        Args:
            resource: DynamoDB resource.
            owner (str): Owner key.
            days (set): ISO days to clear.

        Returns:
            tuple[int, int]: Plans and runs deleted.
    '''
    plans = [plan for plan in _query(resource, PLANNED_TABLE, owner)
             if str(plan.get('route_code', '')).startswith('DEMO-')
             and plan.get('plan_date') in days]
    ids = {plan['id'] for plan in plans}
    runs = [run for run in _query(resource, EXECUTED_TABLE, owner)
            if run.get('planned_route_id') in ids]
    for table, items in ((PLANNED_TABLE, plans), (EXECUTED_TABLE, runs)):
        with resource.Table(table).batch_writer() as batch:
            for item in items:
                batch.delete_item(Key = {'owner_email': owner, 'id': item['id']})
    return len(plans), len(runs)


def main(argument_list: list | None = None) -> int:
    '''
        Entry point.

        Args:
            argument_list (list): Arguments, for tests. Defaults to argv.

        Returns:
            int: Process exit code.
    '''
    parser = argparse.ArgumentParser(description = __doc__)
    parser.add_argument('--date', default = None, help = 'Demo day, YYYY-MM-DD. Today by default.')
    parser.add_argument('--yes', action = 'store_true', help = 'Write for real.')
    parser.add_argument('--reset', action = 'store_true',
                        help = 'Delete the DEMO-* plans and runs of those days first.')
    arguments = parser.parse_args(argument_list)

    demo_day = (date.fromisoformat(arguments.date) if arguments.date
                else datetime.now(ZONE).date())
    resource = _session().resource('dynamodb')
    if arguments.reset and arguments.yes:
        days = {(demo_day - timedelta(days = offset)).isoformat()
                for offset in range(PAST_DAYS + 1)}
        for company in COMPANIES:
            removed = reset_demo(resource, company.owner, days)
            print(f'{company.owner}: borrados {removed[0]} plan(es) '
                  f'y {removed[1]} recorrido(s) DEMO')
    for company in COMPANIES:
        seed_company(resource, company, demo_day, arguments.yes)
    if not arguments.yes:
        print('\nSimulación: no se escribió nada. Repite con --yes.')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
