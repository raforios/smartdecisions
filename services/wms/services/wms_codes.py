'''
    The codes a product is read by, and reading a code.

    Besides the barcode VENDER sends in the catalog (read as the unit's), a
    product may carry the client's codes: per presentation (unit or
    package) and per kind (barcode, QR or the client's own code, even one
    written by hand). A code is the client's: none is shared by two
    products, nor by a product and a location. Reading a code says what it
    is: a location (by the label printed on it or by its code), a product
    with its presentation, or nothing known, which the walk of an initial
    load then associates to a product of the catalog.
'''
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from core.exceptions import RegisterAlreadyExistsError, RegisterNotFoundError
from core.logger_config import custom_logger as logger
from models.wms import Facility, Warehouse
from models.wms_inbound import Product, ProductCode
from schemas.wms_codes import (
    CodeError,
    CodeIn,
    CodeKind,
    CodeOut,
    CodePresentation,
    CodesResponse,
    ReadKind,
    ReadLocation,
    ReadOut,
    ReadProduct
)
from services.wms_members import sees
from services.wms_stock import spots_of


def _product(
    db: Session,
    client: str,
    product_id: int
) -> Product:
    '''
        One of the client's products.

        Args:
            db (Session): The database session.
            client (str): The company the token names.
            product_id (int): The product.

        Raises:
            RegisterNotFoundError: PRODUCT_NOT_FOUND, also for another client's.
    '''
    product = db.scalar(select(Product).where(Product.id == product_id, Product.client == client))
    if product is None:
        raise RegisterNotFoundError(detail = CodeError.PRODUCT_NOT_FOUND.value)
    return product


def _location(
    db: Session,
    client: str,
    code: str
) -> ReadLocation | None:
    '''
        The location a code names, by its label or by its code, in a
        warehouse the caller sees.

        Args:
            db (Session): The database session.
            client (str): The company the token names.
            code (str): The code read.
    '''
    warehouses = [one for one in db.scalars(select(Warehouse).join(Facility).where(
        Facility.client == client, Warehouse.is_active.is_(True))) if sees(one.facility_id)]
    for warehouse in warehouses:
        for spot in spots_of(db, client, [warehouse]):
            if code in (spot.level.label_id, spot.code):
                return ReadLocation(warehouse_id = warehouse.id, label_id = spot.level.label_id,
                                    code = spot.code)
    return None


def _product_by_code(
    db: Session,
    client: str,
    code: str
) -> tuple[Product, CodePresentation] | None:
    '''
        The product a code names and its presentation: one of the client's
        codes, or VENDER's barcode, read as the unit's.

        Args:
            db (Session): The database session.
            client (str): The company the token names.
            code (str): The code read.
    '''
    given = db.scalar(select(ProductCode).where(ProductCode.client == client,
                                                ProductCode.code == code))
    if given is not None:
        return given.product, given.presentation
    product = db.scalar(select(Product).where(Product.client == client, Product.barcode == code))
    return (product, CodePresentation.UNIT) if product is not None else None


def read_code(
    db: Session,
    client: str,
    code: str
) -> ReadOut:
    '''
        What a code read is: a location, a product with its presentation,
        or nothing known (CODE_UNKNOWN).

        Args:
            db (Session): The database session.
            client (str): The company the token names.
            code (str): The code read, trimmed.
    '''
    location = _location(db, client, code)
    if location is not None:
        return ReadOut(code = code, kind = ReadKind.LOCATION, location = location)
    found = _product_by_code(db, client, code)
    if found is None:
        return ReadOut(code = code, kind = ReadKind.UNKNOWN, reason = CodeError.CODE_UNKNOWN)
    product, presentation = found
    return ReadOut(code = code, kind = ReadKind.PRODUCT, product = ReadProduct(
        product_id = product.id, sku = product.sku, name = product.name,
        factor = product.factor, presentation = presentation))


def list_codes(
    db: Session,
    client: str,
    product_id: int
) -> CodesResponse:
    '''
        A product's codes: VENDER's barcode first, then the client's.

        Args:
            db (Session): The database session.
            client (str): The company the token names.
            product_id (int): The product.

        Raises:
            RegisterNotFoundError: PRODUCT_NOT_FOUND.
    '''
    product = _product(db, client, product_id)
    items = [CodeOut(code_id = None, code = product.barcode, kind = CodeKind.BARCODE,
                     presentation = CodePresentation.UNIT, from_vender = True)
             ] if product.barcode else []
    items += [CodeOut(code_id = row.id, code = row.code, presentation = row.presentation,
                      kind = row.kind, from_vender = False)
              for row in db.scalars(select(ProductCode).where(ProductCode.product_id == product.id)
                                    .order_by(ProductCode.id))]
    return CodesResponse(product_id = product.id, sku = product.sku, items = items)


def add_code(
    db: Session,
    target: tuple[str, int],
    data: CodeIn,
    user: str
) -> CodesResponse:
    '''
        Gives a product a code: from the catalog, or the walk associating a
        code it did not know.

        Args:
            db (Session): The database session.
            target (tuple[str, int]): The company the token names and the product.
            data (CodeIn): The code, its presentation and kind.
            user (str): Who adds it.

        Returns:
            CodesResponse: The product's codes.

        Raises:
            RegisterNotFoundError: PRODUCT_NOT_FOUND.
            RegisterAlreadyExistsError: CODE_TAKEN, by a product (even as
                VENDER's barcode) or a location.
    '''
    client, product_id = target
    product = _product(db, client, product_id)
    taken = db.scalar(
        select(Product.id).outerjoin(ProductCode, ProductCode.product_id == Product.id)
        .where(Product.client == client,
               or_(Product.barcode == data.code, ProductCode.code == data.code)))
    if taken is not None or _location(db, client, data.code) is not None:
        error_msg = f'{user} gave {product.sku} the code {data.code}, already taken in {client}.'
        logger.warning(error_msg)
        raise RegisterAlreadyExistsError(detail = CodeError.CODE_TAKEN.value)
    db.add(ProductCode(client = client, product_id = product.id, code = data.code,
                       presentation = data.presentation, kind = data.kind, created_by = user))
    db.flush()
    message = (f'{user} gave {product.sku} of {client} the code {data.code} '
               f'({data.kind.value}, {data.presentation.value}).')
    logger.info(message)
    return list_codes(db, client, product.id)


def remove_code(
    db: Session,
    client: str,
    code_id: int,
    user: str
) -> CodesResponse:
    '''
        Takes a code off its product; VENDER's barcode only changes in the catalog.

        Args:
            db (Session): The database session.
            client (str): The company the token names.
            code_id (int): The code.
            user (str): Who removes it.

        Returns:
            CodesResponse: The product's codes left.

        Raises:
            RegisterNotFoundError: CODE_NOT_FOUND, also for another client's.
    '''
    row = db.scalar(select(ProductCode).where(ProductCode.id == code_id,
                                              ProductCode.client == client))
    if row is None:
        raise RegisterNotFoundError(detail = CodeError.CODE_NOT_FOUND.value)
    product_id, sku = row.product_id, row.product.sku
    db.delete(row)
    db.flush()
    message = f'{user} took the code {row.code} off {sku} of {client}.'
    logger.info(message)
    return list_codes(db, client, product_id)
