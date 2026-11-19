'''
    Payments: the collections contract, married to the sale by invoice
    number and loadable after the sales file and in instalments.
'''
from boto3.resources.base import ServiceResource
from fastapi import Request

from core.utils import audit_event, handle_service_errors
from controllers.common import CompanionSpec, load_companion_file
from schemas.commercial import CollectionsResponse
from services.collections import parse_and_validate


# Without an identifier of its own in the contract, a payment IS its invoice,
# its date and its amount. Two identical payments on one day therefore count as
# one: the alternative is that an ERP retry doubles the payment and the
# receivable quietly goes wrong, which is the worse of the two errors.
SPEC = CompanionSpec(
    name = 'collections',
    response_model = CollectionsResponse,
    merge_keys = ('order_id', 'payment_date', 'paid_amount')
)


@handle_service_errors('COMMERCIAL')
@audit_event('COMMERCIAL', 'Collections', 'UPLOAD')
async def ingest_collections_controller(  # pylint: disable=too-many-arguments,too-many-positional-arguments
    dynamodb_resource: ServiceResource,
    dataset_id: str,
    upload: tuple[bytes, str],
    current_user: str,
    auth_token: str,
    request: Request # pylint: disable=unused-argument
) -> CollectionsResponse:
    '''
        Loads a payments file against an existing sales dataset.

            1. Read the dataset the caller owns, and its stored sales rows.
            2. Validate the payments and marry them by invoice number.
            3. Store the accepted rows and attach them to the dataset.

        A separate call and not part of the sales upload because of when the
        data exists: an invoice at 90 days is collected three months after the
        file that registered it, and in instalments.

        Args:
            dynamodb_resource (ServiceResource): The DynamoDB resource.
            dataset_id (str): Sales dataset the payments belongs to.
            upload (tuple[bytes, str]): Raw content of the uploaded file and
                its original name.
            current_user (str): Authenticated caller and owner of the dataset.
            auth_token (str): The caller's Authorization header, forwarded to FILES.

        Returns:
            CollectionsResponse: Summary of the load and its issues.
    '''
    return await load_companion_file(dynamodb_resource, (dataset_id, current_user),
                                     (*upload, auth_token), (SPEC, parse_and_validate, None))
