'''
    Commercial efficiency engine — the quality of each sale, not its size.

    In mass consumption the total is driven by three levers that a summary of
    revenue alone never exposes:

        * Drop size: how many units and how many distinct products travel in a
          single order. Growing it is cheaper than winning a new client.
        * Seller productivity: sales, clients served, average ticket and lines
          per order side by side, so the team is compared on the same yardstick.
        * Selling price drift: the average price actually charged per product
          against the previous period, which surfaces silent discounting.
'''

import pandas as pd

from core.service_parameters import load_parameters
from core.logger_config import custom_logger as logger
from schemas.modules import AnalysisUnavailable
from schemas.analytics import (
    EfficiencyBlock,
    KpiCard,
    MetricCode,
    PriceDrift,
    SellerProductivity
)

from services.analytics_utils import (
    QUANTITY,
    CLIENT_ID,
    AMOUNT,
    PRODUCT_ID,
    PRODUCT_NAME,
    SELLER,
    dates,
    label_series,
    order_count,
    percent_change,
    ratio
)
from services.currency import money_row, money_total

# Price drift is only reported for products with enough movement in both halves
# of the period; a single invoice is an anecdote, not a trend.
_SETTINGS = load_parameters({
    'EFFICIENCY_MAX_SELLERS': int,
    'EFFICIENCY_MAX_PRICE_ROWS': int,
    'EFFICIENCY_MIN_UNITS_FOR_PRICE': int
})
_MAX_SELLERS = _SETTINGS['EFFICIENCY_MAX_SELLERS']
_MAX_PRICE_ROWS = _SETTINGS['EFFICIENCY_MAX_PRICE_ROWS']
_MIN_UNITS_FOR_PRICE = _SETTINGS['EFFICIENCY_MIN_UNITS_FOR_PRICE']


def _drop_size_kpis(dataframe: pd.DataFrame) -> list[KpiCard]:
    '''
        Builds the drop-size cards: units per order, distinct lines per order
        and the average amount per order.

        Args:
            dataframe (pd.DataFrame): Normalized sales rows.

        Returns:
            list[dict[str, Any]]: KPI cards ready for the UI.
    '''
    orders = order_count(dataframe)
    units = float(dataframe[QUANTITY].sum()) if QUANTITY in dataframe.columns else 0.0
    amount = (money_total(dataframe, dataframe[AMOUNT]) if AMOUNT in dataframe.columns
              else pd.Series({'bob': 0.0}))
    # Every row of the normalized frame is one product line of one order.
    lines_per_order = ratio(len(dataframe), orders)

    return [
        KpiCard(metric_code = MetricCode.UNITS_PER_ORDER,
                value = round(ratio(units, orders), 2), format = 'decimal'),
        KpiCard(metric_code = MetricCode.PRODUCTS_PER_ORDER,
                value = round(lines_per_order, 2), format = 'decimal'),
        KpiCard(metric_code = MetricCode.AMOUNT_PER_ORDER,
                value = money_row(amount / orders) if orders else 0.0, format = 'money'),
        KpiCard(metric_code = MetricCode.ORDER_COUNT,
                value = float(orders), format = 'int'),
    ]


def _seller_productivity(dataframe: pd.DataFrame) -> list[SellerProductivity]:
    '''
        Compares sellers on sales, clients served, orders, average ticket and
        lines per order.

        Args:
            dataframe (pd.DataFrame): Normalized sales rows.

        Returns:
            list[dict[str, Any]]: One row per seller, best sales first. Empty
                when the file has no seller column.
    '''
    if SELLER not in dataframe.columns or AMOUNT not in dataframe.columns:
        return []

    labelled = dataframe.assign(
        _seller = dataframe[SELLER].fillna('').astype(str))
    rows: list[SellerProductivity] = []
    for seller, group in labelled.groupby('_seller'):
        orders = order_count(group)
        amount = money_total(group, group[AMOUNT])
        clients = int(group[CLIENT_ID].nunique()) if CLIENT_ID in group.columns else 0
        rows.append((float(amount['bob']), SellerProductivity(
            seller = str(seller),
            amount = money_row(amount),
            orders = orders,
            clients = clients,
            average_ticket = money_row(amount / orders) if orders else 0.0,
            lines_per_order = round(ratio(len(group), orders), 2),
            amount_per_client = money_row(amount / clients) if clients else 0.0
        )))
    rows.sort(key = lambda pair: pair[0], reverse = True)
    return [row for _, row in rows[:_MAX_SELLERS]]


def _average_price(group: pd.DataFrame) -> pd.Series | None:
    '''
        Average price actually charged: amount divided by units, which reflects
        discounts far better than the nominal unit price.

        Args:
            group (pd.DataFrame): Rows of a single product.

        Returns:
            pd.Series | None: The realized average price in `bob` and, with
                the day factors, in the dollars; None when the group does not
                move enough units to be meaningful.
    '''
    units = float(group[QUANTITY].sum())
    if units < _MIN_UNITS_FOR_PRICE:
        return None
    return money_total(group, group[AMOUNT]) / units


def _price_drift(dataframe: pd.DataFrame) -> list[PriceDrift]:
    '''
        Realized average price per product in the second half of the period
        against the first half.

        Splitting by the median date (instead of by month) keeps the comparison
        available on short datasets, where a month-over-month cut would leave
        most products with no base period.

        Args:
            dataframe (pd.DataFrame): Normalized sales rows.

        Returns:
            list[dict[str, Any]]: Products whose price moved, largest drop
                first. Empty when quantities, amounts or dates are missing.
    '''
    parsed_dates = dates(dataframe)
    labels = label_series(dataframe, PRODUCT_ID, PRODUCT_NAME)
    if parsed_dates is None or labels is None:
        return []
    if QUANTITY not in dataframe.columns or AMOUNT not in dataframe.columns:
        return []

    valid = parsed_dates.notna()
    scoped = dataframe.loc[valid].assign(
        _label = labels[valid].values, _date = parsed_dates[valid].values)
    if scoped.empty:
        return []

    cut = scoped['_date'].median()
    recent = scoped.loc[scoped['_date'] >= cut]
    earlier = scoped.loc[scoped['_date'] < cut]
    if earlier.empty or recent.empty:
        return []

    recent_prices = {
        label: _average_price(group) for label, group in recent.groupby('_label')
    }
    earlier_prices = {
        label: _average_price(group) for label, group in earlier.groupby('_label')
    }

    rows: list[PriceDrift] = []
    for label, current in recent_prices.items():
        previous = earlier_prices.get(label)
        if current is None or previous is None:
            continue
        variation = percent_change(float(current['bob']), float(previous['bob']))
        if variation is None or variation == 0:
            continue
        rows.append(PriceDrift(
            product = str(label),
            current_price = money_row(current),
            previous_price = money_row(previous),
            change = variation
        ))
    rows.sort(key = lambda row: row.change)
    return rows[:_MAX_PRICE_ROWS]


def build_efficiency(dataframe: pd.DataFrame) -> EfficiencyBlock:
    '''
        Builds the commercial efficiency block of the summary.

        Args:
            dataframe (pd.DataFrame): Normalized sales rows as produced by ingest.

        Returns:
            dict[str, Any]: 'kpis' (drop size), 'sellers' (productivity
                table) and 'prices' (realized price drift). Sections the data
                cannot support come back empty rather than raising.
    '''
    message = f'Building efficiency block over {len(dataframe)} rows.'
    logger.info(message)
    prices = _price_drift(dataframe)
    return EfficiencyBlock(
        kpis = _drop_size_kpis(dataframe),
        sellers = _seller_productivity(dataframe),
        prices = prices,
        prices_reason = None if prices else AnalysisUnavailable.NO_PRICE_HISTORY
    )
