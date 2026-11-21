'''
    Pharmacy billing: a sale priced against the batches it will take.

    Money is rounded where it is charged, never where it is added: totals
    come from already-rounded line amounts, so the printed note adds up.
'''
from dataclasses import dataclass
from typing import Any

from sqlalchemy.orm import Session

from core.exceptions import InvalidInputError, RegisterNotFoundError
from schemas.billing import BillingError, SaleAllocation, SaleLineIn, SaleLineOut, SaleNoteIn
from services.billing import MONEY_DECIMALS, products_by_sku
from services.billing_stock import allocate, shop_lots


@dataclass(frozen = True)
class PricedSale:
    '''
        A sale priced against its batches, before anything moves: the lines,
        the units each SKU takes from each batch, and the catalogue — which
        the invoice reads for the SIN codes, so it is read once.
    '''
    lines: list[SaleLineOut]
    consumption: dict[str, list[SaleAllocation]]
    products: dict[str, dict[str, Any]]


def price_lines(
    db: Session,
    owner: str,
    note: SaleNoteIn,
    discounts_enabled: bool
) -> PricedSale:
    '''
        Every line priced against the batches it will actually take.

        Nothing is written here: if a line cannot be covered this raises before
        a single unit has moved, which is what keeps a failed sale from leaving
        the shelf short.

        Args:
            db (Session): The database session.
            owner (str): The pharmacy.
            note (SaleNoteIn): What is being sold.
            discounts_enabled (bool): Whether this pharmacy allows discounts.

        Returns:
            PricedSale: The priced lines, the units each SKU takes from each
                batch, and the catalogue they were priced against.

        Raises:
            RegisterNotFoundError: A SKU is not in the catalogue.
            InvalidInputError: The SKU is inactive or there is not enough stock.
    '''
    products = products_by_sku(db, owner)
    lots = available_lots_by_sku(db, owner)

    lines: list[SaleLineOut] = []
    consumption: dict[str, list[SaleAllocation]] = {}
    for line in note.lines:
        product = products.get(line.sku)
        if product is None:
            raise RegisterNotFoundError(detail = BillingError.PRODUCT_NOT_FOUND.value)
        if not product.get('is_active', True):
            raise InvalidInputError(detail = BillingError.PRODUCT_INACTIVE.value)

        allocations = allocate(lots.get(line.sku, []), line.quantity)
        consumption[line.sku] = allocations
        lines.append(_line_out(line, product['description'],
                               allocations, discounts_enabled))
    return PricedSale(lines = lines, consumption = consumption, products = products)


def at_paper_prices(
    priced: PricedSale,
    prices: dict[str, float]
) -> PricedSale:
    '''
        The lines charged at what the paper invoice says, whatever the lots
        say now; the units still leave the lots they were allocated from.

        Args:
            priced (PricedSale): The lines priced against the lots.
            prices (dict[str, float]): The paper's unit price per SKU.

        Returns:
            PricedSale: The same units, at the paper's prices.
    '''
    lines = []
    for line in priced.lines:
        price = prices[line.sku]
        allocations = [allocation.model_copy(update = {
            'unit_price': price, 'amount': round(allocation.quantity * price, MONEY_DECIMALS)
        }) for allocation in line.allocations]
        subtotal = round(sum(allocation.amount for allocation in allocations), MONEY_DECIMALS)
        lines.append(line.model_copy(update = {'allocations': allocations,
                                               'subtotal': subtotal, 'total': subtotal}))
    return PricedSale(lines = lines, consumption = priced.consumption,
                      products = priced.products)


def sale_totals(lines: list[SaleLineOut]) -> dict[str, float]:
    '''
        What the note adds up to.

        The sums are taken over line amounts that were already rounded where
        they are charged, so the printed note adds up to what it says.

        Args:
            lines (list[SaleLineOut]): The priced lines.

        Returns:
            dict[str, float]: subtotal, discount, total and cost.
    '''
    return {
        'subtotal': round(sum(line.subtotal for line in lines), MONEY_DECIMALS),
        'discount': round(sum(line.discount for line in lines), MONEY_DECIMALS),
        'total': round(sum(line.total for line in lines), MONEY_DECIMALS),
        'cost': round(sum(line.cost for line in lines), MONEY_DECIMALS)
    }


def _line_out(
    line: SaleLineIn,
    description: str,
    allocations: list[SaleAllocation],
    discounts_enabled: bool
) -> SaleLineOut:
    '''
        One sold line with its money.

        Args:
            line (SaleLineIn): The line as sent.
            description (str): What the product is called.
            allocations (list[SaleAllocation]): Units taken from each batch.
            discounts_enabled (bool): Whether this pharmacy allows discounts.

        Returns:
            SaleLineOut: The line as stored and printed.

        Raises:
            InvalidInputError: A discount arrived with discounts turned off, or
                one larger than the line it is discounting.
    '''
    if line.discount and not discounts_enabled:
        raise InvalidInputError(detail = BillingError.DISCOUNTS_DISABLED.value)

    subtotal = round(sum(allocation.amount for allocation in allocations), MONEY_DECIMALS)
    if line.discount > subtotal:
        raise InvalidInputError(detail = BillingError.DISCOUNT_ABOVE_LINE.value)

    cost = round(sum(allocation.quantity * allocation.unit_cost
                     for allocation in allocations), MONEY_DECIMALS)
    return SaleLineOut(
        sku = line.sku, description = description, quantity = line.quantity,
        discount = line.discount, allocations = allocations, subtotal = subtotal,
        total = round(subtotal - line.discount, MONEY_DECIMALS), cost = cost
    )


def available_lots_by_sku(
    db: Session,
    owner: str
) -> dict[str, list[dict[str, Any]]]:
    '''
        Every batch with units left, grouped by SKU.

        One read for the whole note: a query per line turned a basket of twelve
        items into twelve round trips before anything was charged.

        Args:
            db (Session): The database session.
            owner (str): The pharmacy.

        Returns:
            dict[str, list[dict[str, Any]]]: {sku: lots}.
    '''
    grouped: dict[str, list[dict[str, Any]]] = {}
    for row in shop_lots(db, owner):
        if row.get('quantity_remaining', 0) > 0:
            grouped.setdefault(row['sku'], []).append(row)
    return grouped
