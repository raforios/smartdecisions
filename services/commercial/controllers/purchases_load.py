'''
    Purchases: what came into the warehouse and at what cost, married to the
    product catalogue of the sales dataset.
'''
from boto3.resources.base import ServiceResource
from fastapi import Request

from core.utils import audit_event, handle_service_errors
from controllers.common import CompanionSpec, load_companion_file
from schemas.commercial import PurchasesResponse
from services.purchases_load import parse_and_validate, validate_rows


# A purchase is a ledger row: the same product bought from the same supplier
# on the same day at the same cost and quantity is the same row, so an ERP
# retry does not double it. Every load adds to the stored ones: the point of
# purchases is comparing the last one with the previous ones.
SPEC = CompanionSpec(
    name = 'purchases',
    response_model = PurchasesResponse,
    merge_keys = ('purchase_date', 'supplier', 'product_id', 'quantity', 'unit_cost',
                  'currency'),
    keeps_history = True
)


@handle_service_errors('COMMERCIAL')
@audit_event('COMMERCIAL', 'Purchases', 'UPLOAD')
async def ingest_purchases_controller(  # pylint: disable=too-many-arguments,too-many-positional-arguments
    dynamodb_resource: ServiceResource,
    dataset_id: str,
    upload: tuple[bytes, str],
    current_user: str,
    auth_token: str,
    request: Request # pylint: disable=unused-argument
) -> PurchasesResponse:
    '''
        Loads a purchases file against an existing sales dataset, on top of
        the purchases already stored.

        Args:
            dynamodb_resource (ServiceResource): The DynamoDB resource.
            dataset_id (str): Sales dataset the purchases belong to.
            upload (tuple[bytes, str]): Raw content of the uploaded file and
                its original name.
            current_user (str): Authenticated caller and owner of the dataset.
            auth_token (str): The caller's Authorization header, forwarded to FILES.

        Returns:
            PurchasesResponse: Summary of the load and its issues.
    '''
    return await load_companion_file(dynamodb_resource, (dataset_id, current_user),
                                     (*upload, auth_token),
                                     (SPEC, parse_and_validate, validate_rows))
