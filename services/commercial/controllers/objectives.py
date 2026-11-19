'''
    Objectives: what the company decided each client should buy in a month,
    loaded against an existing sales dataset and measured against it.
'''
from boto3.resources.base import ServiceResource
from fastapi import Request

from core.utils import audit_event, handle_service_errors
from controllers.common import CompanionSpec, load_companion_file
from schemas.commercial import ObjectivesResponse
from services.objectives_load import parse_and_validate


# A client has ONE objective per month. Sending March again corrects March
# instead of leaving two objectives for it — they get revised mid-quarter,
# and a second truth for one month makes every percentage below it
# meaningless.
#
# It names clients and therefore feeds the master: a company sets objectives
# for the client it intends to activate, who by definition has no invoice yet.
SPEC = CompanionSpec(
    name = 'objectives',
    response_model = ObjectivesResponse,
    merge_keys = ('pos_id', 'period'),
    names_clients = True
)


@handle_service_errors('COMMERCIAL')
@audit_event('COMMERCIAL', 'Objectives', 'UPLOAD')
async def ingest_objectives_controller(  # pylint: disable=too-many-arguments,too-many-positional-arguments
    dynamodb_resource: ServiceResource,
    dataset_id: str,
    upload: tuple[bytes, str],
    current_user: str,
    auth_token: str,
    request: Request # pylint: disable=unused-argument
) -> ObjectivesResponse:
    '''
        Loads an objectives file against an existing sales dataset.

            1. Read the dataset the caller owns, and its stored sales rows.
            2. Validate the objectives and match them to the clients billed.
            3. Store the accepted rows and attach them to the dataset.

        Args:
            dynamodb_resource (ServiceResource): The DynamoDB resource.
            dataset_id (str): Sales dataset the objectives belong to.
            upload (tuple[bytes, str]): Raw content of the uploaded file and
                its original name.
            current_user (str): Authenticated caller and owner of the dataset.
            auth_token (str): The caller's Authorization header, forwarded to FILES.

        Returns:
            ObjectivesResponse: Summary of the load and its issues.
    '''
    return await load_companion_file(dynamodb_resource, (dataset_id, current_user),
                                     (*upload, auth_token), (SPEC, parse_and_validate, None))
