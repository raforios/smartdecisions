'''
    Companion contracts — HTTP layer of the API channel.

    The other door of the same three contracts. `POST /{dataset_id}/<name>`
    takes the file; these take the rows, so the client's ERP pushes yesterday's
    payments without anybody exporting a workbook.
'''
from boto3.resources.base import ServiceResource
from fastapi import APIRouter, Depends, Header, Path as PathParam, Request, status

from core.db_connection import GET_DB_DEPENDENCY
from core.logger_config import custom_logger as logger
from core.security import get_current_owner
from controllers.channels import (
    live_collections_controller,
    live_purchases_controller,
    live_sales_controller,
    live_stock_controller,
    ingest_collections_from_s3_controller,
    ingest_purchases_from_s3_controller,
    ingest_objectives_from_s3_controller,
    create_sales_dataset_controller,
    push_sales_controller,
    ingest_stock_from_s3_controller,
    ingest_visits_from_s3_controller,
    push_collections_controller,
    push_purchases_controller,
    push_objectives_controller,
    push_stock_controller,
    push_visits_controller
)
from schemas.channels import (
    CollectionsLiveSchema,
    CollectionsPushSchema,
    PurchasesPushSchema,
    ObjectivesPushSchema,
    SalesPushSchema,
    SalesRowsSchema,
    IngestFromS3CompanionRequest,
    StockPushSchema,
    VisitsPushSchema
)
from schemas.commercial import (
    CollectionsResponse,
    PurchasesResponse,
    ObjectivesResponse,
    IngestResponse,
    StockResponse,
    VisitsResponse
)

router = APIRouter(prefix = '/v1/commercial', tags = ['Daily data (API)'])

# A FastAPI endpoint declares its dependencies as parameters —resource,
# token, caller, body— so the five-argument budget does not describe it.
# pylint: disable=too-many-arguments, too-many-positional-arguments

_DATASET_ID = PathParam(..., min_length = 8, max_length = 64)

_APPEND_NOTE = (
    'Default mode is APPEND: the rows land on top of what is stored and the '
    'contract\'s own key decides what is a repeat, so a retry does not count '
    'twice. Send REPLACE to make this load the whole one, as the file does. '
    'The summary describes everything stored; the issues, only this push.'
)


@router.post(
    '/{dataset_id}/objectives/rows',
    response_model = ObjectivesResponse,
    status_code = status.HTTP_200_OK,
    summary = 'Push the monthly objectives, from an ERP',
    description = ('An objective is a client, a month and an amount. '
                   'Re-sending a month corrects it. ') + _APPEND_NOTE
)
async def push_objectives_endpoint(
    request: Request,
    push: ObjectivesPushSchema,
    dataset_id: str = _DATASET_ID,
    dynamodb_resource: ServiceResource = Depends(GET_DB_DEPENDENCY),
    authorization: str = Header(None),
    current_user: str = Depends(get_current_owner)
) -> ObjectivesResponse:
    '''
        Endpoint to push monthly objectives as JSON.
    '''
    message = (f'User: {current_user}. Pushing {len(push.rows)} objective(s) '
               f'({push.mode.value}) to dataset {dataset_id}.')
    logger.info(message)
    return await push_objectives_controller(
        dynamodb_resource = dynamodb_resource,
        dataset_id = dataset_id,
        push = push,
        current_user = current_user,
        auth_token = authorization,
        request = request
    )


@router.post(
    '/{dataset_id}/collections/rows',
    response_model = CollectionsResponse,
    status_code = status.HTTP_200_OK,
    summary = 'Push the payments collected, from an ERP',
    description = 'A payment is its invoice, its date and its amount. ' + _APPEND_NOTE
)
async def push_collections_endpoint(
    request: Request,
    push: CollectionsPushSchema,
    dataset_id: str = _DATASET_ID,
    dynamodb_resource: ServiceResource = Depends(GET_DB_DEPENDENCY),
    authorization: str = Header(None),
    current_user: str = Depends(get_current_owner)
) -> CollectionsResponse:
    '''
        Endpoint to push payments as JSON.
    '''
    message = (f'User: {current_user}. Pushing {len(push.rows)} payment(s) '
               f'({push.mode.value}) to dataset {dataset_id}.')
    logger.info(message)
    return await push_collections_controller(
        dynamodb_resource = dynamodb_resource,
        dataset_id = dataset_id,
        push = push,
        current_user = current_user,
        auth_token = authorization,
        request = request
    )


@router.post(
    '/{dataset_id}/stock/rows',
    response_model = StockResponse,
    status_code = status.HTTP_200_OK,
    summary = 'Push the stock of the day, from an ERP',
    description = ('The snapshot is per product and day, so pushing today '
                   'replaces today and leaves every other day alone. ' + _APPEND_NOTE)
)
async def push_stock_endpoint(
    request: Request,
    push: StockPushSchema,
    dataset_id: str = _DATASET_ID,
    dynamodb_resource: ServiceResource = Depends(GET_DB_DEPENDENCY),
    authorization: str = Header(None),
    current_user: str = Depends(get_current_owner)
) -> StockResponse:
    '''
        Endpoint to push the day's stock as JSON.
    '''
    message = (f'User: {current_user}. Pushing {len(push.rows)} stock row(s) '
               f'({push.mode.value}) to dataset {dataset_id}.')
    logger.info(message)
    return await push_stock_controller(
        dynamodb_resource = dynamodb_resource,
        dataset_id = dataset_id,
        push = push,
        current_user = current_user,
        auth_token = authorization,
        request = request
    )


@router.post(
    '/{dataset_id}/visits/rows',
    response_model = VisitsResponse,
    status_code = status.HTTP_200_OK,
    summary = 'Push the visits of the day, from an ERP',
    description = ('Feeds the client master too: this is the load that reaches '
                   'a prospect nobody billed. ' + _APPEND_NOTE)
)
async def push_visits_endpoint(
    request: Request,
    push: VisitsPushSchema,
    dataset_id: str = _DATASET_ID,
    dynamodb_resource: ServiceResource = Depends(GET_DB_DEPENDENCY),
    authorization: str = Header(None),
    current_user: str = Depends(get_current_owner)
) -> VisitsResponse:
    '''
        Endpoint to push the day's visits as JSON.
    '''
    message = (f'User: {current_user}. Pushing {len(push.rows)} visit(s) '
               f'({push.mode.value}) to dataset {dataset_id}.')
    logger.info(message)
    return await push_visits_controller(
        dynamodb_resource = dynamodb_resource,
        dataset_id = dataset_id,
        push = push,
        current_user = current_user,
        auth_token = authorization,
        request = request
    )


@router.post(
    '/sales/rows',
    response_model = IngestResponse,
    status_code = status.HTTP_200_OK,
    summary = 'Create a sales dataset from an ERP',
    description = (
        'For a client whose ERP is the system of record and never exports a '
        'workbook: the first push creates the dataset. Same contract, partial '
        'acceptance and client master as the file. Identical lines are the '
        'same dataset, so a retry returns the one already created. Later '
        'pushes go to /{dataset_id}/sales/rows.'
    )
)
async def create_sales_dataset_endpoint(
    request: Request,
    rows: SalesRowsSchema,
    dynamodb_resource: ServiceResource = Depends(GET_DB_DEPENDENCY),
    authorization: str = Header(None),
    current_user: str = Depends(get_current_owner)
) -> IngestResponse:
    '''
        Endpoint to create a sales dataset from pushed lines.
    '''
    message = f'User: {current_user}. Creating a dataset from {len(rows.rows)} line(s).'
    logger.info(message)
    return await create_sales_dataset_controller(
        dynamodb_resource = dynamodb_resource,
        rows = rows,
        current_user = current_user,
        auth_token = authorization,
        request = request
    )


@router.post(
    '/stock/live',
    response_model = StockResponse,
    status_code = status.HTTP_200_OK,
    summary = 'The shelf as it moves',
    description = (
        'For a system that holds the real stock —SmartBilling—: the photo of '
        'each product today goes to the company\'s most recent dataset, '
        'appended by day and product. A company with no sales yet has no '
        'dataset to attach it to and the answer says `failed`.'
    )
)
async def live_stock_endpoint(
    request: Request,
    push: StockPushSchema,
    dynamodb_resource: ServiceResource = Depends(GET_DB_DEPENDENCY),
    authorization: str = Header(None),
    current_user: str = Depends(get_current_owner)
) -> StockResponse:
    '''
        Endpoint receiving the live stock.
    '''
    return await live_stock_controller(dynamodb_resource = dynamodb_resource, push = push,
                                       current_user = current_user, auth_token = authorization,
                                       request = request)


@router.post(
    '/purchases/live',
    response_model = PurchasesResponse,
    status_code = status.HTTP_200_OK,
    summary = 'Purchases as they are received',
    description = (
        'For a system that receives the merchandise —SmartBilling—: each '
        'purchase goes to the company\'s most recent dataset, appended.'
    )
)
async def live_purchases_endpoint(
    request: Request,
    push: PurchasesPushSchema,
    dynamodb_resource: ServiceResource = Depends(GET_DB_DEPENDENCY),
    authorization: str = Header(None),
    current_user: str = Depends(get_current_owner)
) -> PurchasesResponse:
    '''
        Endpoint receiving a live purchase.
    '''
    return await live_purchases_controller(dynamodb_resource = dynamodb_resource, push = push,
                                           current_user = current_user,
                                           auth_token = authorization, request = request)


@router.post(
    '/collections/live',
    response_model = CollectionsResponse,
    status_code = status.HTTP_200_OK,
    summary = 'Payments as they are collected',
    description = (
        'For a system that collects the credit sales —SmartBilling—: every '
        'active payment of the company goes to its most recent dataset, with '
        'REPLACE, so a cancelled payment simply stops being there; an empty '
        'photo leaves the dataset with no payments.'
    )
)
async def live_collections_endpoint(
    request: Request,
    push: CollectionsLiveSchema,
    dynamodb_resource: ServiceResource = Depends(GET_DB_DEPENDENCY),
    authorization: str = Header(None),
    current_user: str = Depends(get_current_owner)
) -> CollectionsResponse:
    '''
        Endpoint receiving the live payments.
    '''
    message = f'User: {current_user}. Receiving {len(push.rows)} live payment(s).'
    logger.info(message)
    return await live_collections_controller(dynamodb_resource = dynamodb_resource, push = push,
                                             current_user = current_user,
                                             auth_token = authorization, request = request)


@router.post(
    '/sales/live',
    response_model = IngestResponse,
    status_code = status.HTTP_200_OK,
    summary = 'Sales as they happen',
    description = (
        'For a system that sends each sale when it is made —SmartBilling\'s '
        'till—: the lines go to the company\'s most recent dataset, appended, '
        'and a company with none gets one created. Same contract, partial '
        'acceptance and masters as every other door.'
    )
)
async def live_sales_endpoint(
    request: Request,
    rows: SalesRowsSchema,
    dynamodb_resource: ServiceResource = Depends(GET_DB_DEPENDENCY),
    authorization: str = Header(None),
    current_user: str = Depends(get_current_owner)
) -> IngestResponse:
    '''
        Endpoint receiving live sales lines.
    '''
    message = f'User: {current_user}. Receiving {len(rows.rows)} live sales line(s).'
    logger.info(message)
    return await live_sales_controller(
        dynamodb_resource = dynamodb_resource,
        rows = rows,
        current_user = current_user,
        auth_token = authorization,
        request = request
    )


@router.post(
    '/{dataset_id}/sales/rows',
    response_model = IngestResponse,
    status_code = status.HTTP_200_OK,
    summary = 'Push sales lines from an ERP',
    description = (
        'The API door of the main contract, for a client whose ERP is the '
        'system of record. A sales line is its invoice and its product, so '
        'pushing the same day twice —a retry, or a correction to one line— '
        'does not count the invoice twice. Default mode is APPEND; send '
        'REPLACE to make this push the whole dataset. Invalid lines are set '
        'aside with their code and the rest load, exactly as in the file.'
    )
)
async def push_sales_endpoint(
    request: Request,
    push: SalesPushSchema,
    dataset_id: str = PathParam(..., min_length = 8, max_length = 64),
    dynamodb_resource: ServiceResource = Depends(GET_DB_DEPENDENCY),
    authorization: str = Header(None),
    current_user: str = Depends(get_current_owner)
) -> IngestResponse:
    '''
        Endpoint to push sales lines as JSON.
    '''
    message = (f'User: {current_user}. Pushing {len(push.rows)} sales line(s) '
               f'({push.mode.value}) to dataset {dataset_id}.')
    logger.info(message)
    return await push_sales_controller(
        dynamodb_resource = dynamodb_resource,
        dataset_id = dataset_id,
        push = push,
        current_user = current_user,
        auth_token = authorization,
        request = request
    )


# ---------------------------------------------------------------------------
# The file channel for a real export: FILES puts it in S3, this reads the key.
# ---------------------------------------------------------------------------
_S3_NOTE = (
    'For a file too big for the 10 MB of API Gateway. FILES uploads it to S3 '
    'with a pre-signed URL and this reads it by its key, so the binary never '
    'crosses the gateway. Default mode is REPLACE, as the multipart upload '
    'does; send APPEND to add it to what is already stored.'
)


@router.post(
    '/{dataset_id}/objectives/from-s3',
    response_model = ObjectivesResponse,
    status_code = status.HTTP_200_OK,
    summary = 'Load an objectives file already staged in S3',
    description = _S3_NOTE
)
async def ingest_objectives_from_s3_endpoint(
    request: Request,
    payload: IngestFromS3CompanionRequest,
    dataset_id: str = _DATASET_ID,
    dynamodb_resource: ServiceResource = Depends(GET_DB_DEPENDENCY),
    authorization: str = Header(None),
    current_user: str = Depends(get_current_owner)
) -> ObjectivesResponse:
    '''
        Endpoint to load an objectives file from S3.
    '''
    message = (f'User: {current_user}. Loading objectives "{payload.file_key}" '
               f'({payload.mode.value}) into dataset {dataset_id}.')
    logger.info(message)
    return await ingest_objectives_from_s3_controller(
        dynamodb_resource = dynamodb_resource,
        dataset_id = dataset_id,
        payload = payload,
        current_user = current_user,
        auth_token = authorization,
        request = request
    )


@router.post(
    '/{dataset_id}/collections/from-s3',
    response_model = CollectionsResponse,
    status_code = status.HTTP_200_OK,
    summary = 'Load a payments file already staged in S3',
    description = _S3_NOTE
)
async def ingest_collections_from_s3_endpoint(
    request: Request,
    payload: IngestFromS3CompanionRequest,
    dataset_id: str = _DATASET_ID,
    dynamodb_resource: ServiceResource = Depends(GET_DB_DEPENDENCY),
    authorization: str = Header(None),
    current_user: str = Depends(get_current_owner)
) -> CollectionsResponse:
    '''
        Endpoint to load a payments file from S3.
    '''
    message = (f'User: {current_user}. Loading payments "{payload.file_key}" '
               f'({payload.mode.value}) into dataset {dataset_id}.')
    logger.info(message)
    return await ingest_collections_from_s3_controller(
        dynamodb_resource = dynamodb_resource,
        dataset_id = dataset_id,
        payload = payload,
        current_user = current_user,
        auth_token = authorization,
        request = request
    )


@router.post(
    '/{dataset_id}/stock/from-s3',
    response_model = StockResponse,
    status_code = status.HTTP_200_OK,
    summary = 'Load a stock file already staged in S3',
    description = _S3_NOTE
)
async def ingest_stock_from_s3_endpoint(
    request: Request,
    payload: IngestFromS3CompanionRequest,
    dataset_id: str = _DATASET_ID,
    dynamodb_resource: ServiceResource = Depends(GET_DB_DEPENDENCY),
    authorization: str = Header(None),
    current_user: str = Depends(get_current_owner)
) -> StockResponse:
    '''
        Endpoint to load a stock file from S3.
    '''
    message = (f'User: {current_user}. Loading stock "{payload.file_key}" '
               f'({payload.mode.value}) into dataset {dataset_id}.')
    logger.info(message)
    return await ingest_stock_from_s3_controller(
        dynamodb_resource = dynamodb_resource,
        dataset_id = dataset_id,
        payload = payload,
        current_user = current_user,
        auth_token = authorization,
        request = request
    )


@router.post(
    '/{dataset_id}/visits/from-s3',
    response_model = VisitsResponse,
    status_code = status.HTTP_200_OK,
    summary = 'Load a visits file already staged in S3',
    description = _S3_NOTE
)
async def ingest_visits_from_s3_endpoint(
    request: Request,
    payload: IngestFromS3CompanionRequest,
    dataset_id: str = _DATASET_ID,
    dynamodb_resource: ServiceResource = Depends(GET_DB_DEPENDENCY),
    authorization: str = Header(None),
    current_user: str = Depends(get_current_owner)
) -> VisitsResponse:
    '''
        Endpoint to load a visits file from S3.
    '''
    message = (f'User: {current_user}. Loading visits "{payload.file_key}" '
               f'({payload.mode.value}) into dataset {dataset_id}.')
    logger.info(message)
    return await ingest_visits_from_s3_controller(
        dynamodb_resource = dynamodb_resource,
        dataset_id = dataset_id,
        payload = payload,
        current_user = current_user,
        auth_token = authorization,
        request = request
    )


@router.post(
    '/{dataset_id}/purchases/rows',
    response_model = PurchasesResponse,
    status_code = status.HTTP_200_OK,
    summary = 'Push the purchases made, from an ERP',
    description = 'A purchase is its day, supplier, product, quantity, unit cost and '
                  'currency. ' + _APPEND_NOTE
)
async def push_purchases_endpoint(
    request: Request,
    push: PurchasesPushSchema,
    dataset_id: str = _DATASET_ID,
    dynamodb_resource: ServiceResource = Depends(GET_DB_DEPENDENCY),
    authorization: str = Header(None),
    current_user: str = Depends(get_current_owner)
) -> PurchasesResponse:
    '''
        Endpoint to push purchases as JSON.
    '''
    message = (f'User: {current_user}. Pushing {len(push.rows)} purchase(s) '
               f'({push.mode.value}) to dataset {dataset_id}.')
    logger.info(message)
    return await push_purchases_controller(
        dynamodb_resource = dynamodb_resource,
        dataset_id = dataset_id,
        push = push,
        current_user = current_user,
        auth_token = authorization,
        request = request
    )


@router.post(
    '/{dataset_id}/purchases/from-s3',
    response_model = PurchasesResponse,
    status_code = status.HTTP_200_OK,
    summary = 'Load a purchases file already staged in S3',
    description = _S3_NOTE
)
async def ingest_purchases_from_s3_endpoint(
    request: Request,
    payload: IngestFromS3CompanionRequest,
    dataset_id: str = _DATASET_ID,
    dynamodb_resource: ServiceResource = Depends(GET_DB_DEPENDENCY),
    authorization: str = Header(None),
    current_user: str = Depends(get_current_owner)
) -> PurchasesResponse:
    '''
        Endpoint to load a purchases file from S3.
    '''
    message = (f'User: {current_user}. Loading purchases "{payload.file_key}" '
               f'({payload.mode.value}) into dataset {dataset_id}.')
    logger.info(message)
    return await ingest_purchases_from_s3_controller(
        dynamodb_resource = dynamodb_resource,
        dataset_id = dataset_id,
        payload = payload,
        current_user = current_user,
        auth_token = authorization,
        request = request
    )
