'''
    Visits: what the sales force did on the street, the EXECUTED side of
    the routes that OPTIMIZATION compares against the plan.
'''
from boto3.resources.base import ServiceResource
from fastapi import Request

from core.utils import audit_event, handle_service_errors
from controllers.common import CompanionSpec, load_companion_file
from schemas.commercial import VisitsResponse
from services.visits import parse_and_validate


# One seller cannot be at one client twice at the same hour; a visit with no
# hour is one per seller, client and day.
SPEC = CompanionSpec(
    name = 'visits',
    response_model = VisitsResponse,
    merge_keys = ('visit_date', 'seller', 'pos_id', 'visit_time'),
    names_clients = True
)


@handle_service_errors('COMMERCIAL')
@audit_event('COMMERCIAL', 'Visits', 'UPLOAD')
async def ingest_visits_controller(  # pylint: disable=too-many-arguments,too-many-positional-arguments
    dynamodb_resource: ServiceResource,
    dataset_id: str,
    upload: tuple[bytes, str],
    current_user: str,
    auth_token: str,
    request: Request # pylint: disable=unused-argument
) -> VisitsResponse:
    '''
        Loads the visits of the sales force against an existing sales dataset.

            1. Read the dataset the caller owns, and its stored sales rows.
            2. Validate the visits and marry them to clients and sellers.
            3. Store the accepted rows and attach them to the dataset.

        Its own endpoint because the visits arrive after the sales: the file
        of the week is exported when the week is over. A new load REPLACES the
        previous one, so the executed side of the routes is always one file.

        Args:
            dynamodb_resource (ServiceResource): The DynamoDB resource.
            dataset_id (str): Sales dataset the visits belongs to.
            upload (tuple[bytes, str]): Raw content of the uploaded file and
                its original name.
            current_user (str): Authenticated caller and owner of the dataset.
            auth_token (str): The caller's Authorization header, forwarded to FILES.

        Returns:
            VisitsResponse: Summary of the load and its issues.
    '''
    return await load_companion_file(dynamodb_resource, (dataset_id, current_user),
                                     (*upload, auth_token), (SPEC, parse_and_validate, None))
