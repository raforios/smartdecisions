'''
    Who works in each facility and what they see. The company's managers
    (ADMIN and MANAGER in AUTH) see every facility and design every layout;
    anybody else sees only the facility they work in: its person in charge
    also designs its layout, an operator receives, places and dispatches. A
    user who works in none sees nothing.

    Every request loads its caller once; finding a facility or a warehouse
    then answers as if it did not exist when it is not the caller's, so no
    endpoint can forget the check.
'''
from contextvars import ContextVar
from dataclasses import dataclass
from urllib.parse import urlsplit

from sqlalchemy import select
from sqlalchemy.orm import Session

from core.db_connection import ENGINE

from core.environment import load_and_validate_env_vars
from core.exceptions import ForbiddenError, InvalidInputError, RegisterNotFoundError
from core.logger_config import custom_logger as logger
from core.service_parameters import load_parameters
from models.wms import ClientParameter, ClientSubdomain, Facility, FacilityMember, Warehouse
from schemas.wms import Brand, CallerOut, FacilityRole, MemberIn, MemberOut, MembersResponse
from schemas.wms import WmsError

# The AUTH roles of the company's managers: they see and design everything.
MANAGERS = ('ADMIN', 'MANAGER')
# The portal's brand: the shared value, unless the client has its own.
BRAND = 'WMS_BRAND'
PARAMETERS = load_parameters({BRAND: str})
# The domain whose subdomains are the companies' own portals.
# The domain whose subdomains are the partner's companies' portals, and the
# portal of BearSoft's own companies.
ENV_VARS = load_and_validate_env_vars(env_vars = {'WMS_CLIENT_DOMAIN': str,
                                                  'WMS_BEARSOFT_HOST': str})
CLIENT_DOMAIN = ENV_VARS['WMS_CLIENT_DOMAIN'].lower()
BEARSOFT_HOST = ENV_VARS['WMS_BEARSOFT_HOST'].lower()
# The domain's own address with `www`: no company's portal.
SHARED_LABELS = ('www',)
# The portal served from the developer's computer, for a company without a
# subdomain: the token is what proves who calls, the Origin only narrows it.
LOOPBACK_HOSTS = ('localhost', '127.0.0.1')


@dataclass(frozen = True)
class Caller:
    '''
        Who is calling: their e-mail, whether they see every facility, and
        the facility they work in with their role there.
    '''
    email: str
    sees_all: bool
    facility_id: int | None = None
    facility_role: FacilityRole | None = None


# The caller of the request being served. Without one (the service's own
# work, the tests) nothing is restricted.
CALLER: ContextVar[Caller | None] = ContextVar('wms_caller', default = None)


def load_caller(
    db: Session,
    payload: dict
) -> Caller:
    '''
        Works out who is calling from their token and keeps it for the rest
        of the request.

        Args:
            db (Session): The database session.
            payload (dict): The token's claims: email, role, client.

        Returns:
            Caller: Who is calling.
    '''
    email = payload['email'].lower()
    if payload.get('role') in MANAGERS:
        caller = Caller(email = email, sees_all = True)
    else:
        member = db.scalar(select(FacilityMember).where(
            FacilityMember.client == (payload.get('client') or payload['email']),
            FacilityMember.user_email == email, FacilityMember.active.is_(True)))
        caller = Caller(email = email, sees_all = False,
                        facility_id = member.facility_id if member else None,
                        facility_role = member.role if member else None)
    CALLER.set(caller)
    return caller


def subdomain_of(origin: str | None) -> str | None:
    '''
        The company subdomain a request comes from: the first label of a
        page under the client domain, never the domain itself nor `www`.

        Args:
            origin (str | None): The Origin header the browser sent.

        Returns:
            str | None: The subdomain, or None for the shared portals.
    '''
    host = (urlsplit(origin).hostname or '') if origin else ''
    if not host.endswith(f'.{CLIENT_DOMAIN}'):
        return None
    label = host[:-len(CLIENT_DOMAIN) - 1]
    return None if label in SHARED_LABELS else label


def check_origin(
    client: str,
    origin: str | None
) -> None:
    '''
        Refuses a request from a portal that is not the company's: a company
        with its own subdomain (the partner's) enters only through it, and a
        subdomain lets no one else in; a company without one (BearSoft's)
        enters only through BearSoft's portal. A call without a browser
        (VENDER, the app) has no Origin and is not concerned, and a page
        served on the caller's own machine (the app's web build) lets any
        company in: only that machine can send it.

        Args:
            client (str): The company the token names.
            origin (str | None): The Origin header the browser sent.

        Raises:
            ForbiddenError: DOMAIN_NOT_ALLOWED.
    '''
    host = (urlsplit(origin or '').hostname or '').lower()
    if not origin or host in LOOPBACK_HOSTS:
        return
    # The registry lives in the shared database, whichever the caller's is.
    with Session(ENGINE) as shared:
        own = shared.scalar(select(ClientSubdomain.subdomain)
                            .where(ClientSubdomain.client == client))
    allowed = subdomain_of(origin) == own if own else host == BEARSOFT_HOST
    if allowed:
        return
    error_msg = f'{client} called from {origin}; its portal is {own or BEARSOFT_HOST}.'
    logger.warning(error_msg)
    raise ForbiddenError(detail = WmsError.DOMAIN_NOT_ALLOWED.value)


def sees(facility_id: int) -> bool:
    '''
        Whether the caller sees a facility.

        Args:
            facility_id (int): The facility.
    '''
    caller = CALLER.get()
    return caller is None or caller.sees_all or caller.facility_id == facility_id


def check_design(facility_id: int) -> None:
    '''
        Refuses a change to the layout of a facility the caller does not
        design: only the company's managers and its person in charge do.

        Args:
            facility_id (int): The facility.

        Raises:
            ForbiddenError: DESIGN_NOT_ALLOWED.
    '''
    caller = CALLER.get()
    if caller is None or caller.sees_all:
        return
    if caller.facility_id != facility_id or caller.facility_role is not FacilityRole.RESPONSIBLE:
        error_msg = f'{caller.email} may not design the layout of facility {facility_id}.'
        logger.warning(error_msg)
        raise ForbiddenError(detail = WmsError.DESIGN_NOT_ALLOWED.value)


def scoped_warehouses(
    db: Session,
    warehouse_id: int | None
) -> list[int] | None:
    '''
        The warehouses whose receipts and orders the caller may list: the one
        asked for, or, for someone working in a facility, its warehouses
        (asking for another one finds nothing).

        Args:
            db (Session): The database session.
            warehouse_id (int | None): The warehouse asked for, if any.

        Returns:
            list[int] | None: The warehouses to list; None for all of them.
    '''
    caller = CALLER.get()
    if caller is None or caller.sees_all:
        return None if warehouse_id is None else [warehouse_id]
    own = list(db.scalars(select(Warehouse.id).where(
        Warehouse.facility_id == caller.facility_id))) if caller.facility_id else []
    if warehouse_id is None:
        return own
    return [warehouse_id] if warehouse_id in own else []


def brand_of(
    db: Session,
    client: str
) -> Brand:
    '''
        How the portal looks for a client: its own value, or the shared one.

        Args:
            db (Session): The database session.
            client (str): The company the token names.
    '''
    return Brand(client_value(db, client, BRAND) or PARAMETERS[BRAND])


def client_value(
    db: Session,
    client: str,
    code: str
) -> str | None:
    '''
        The value a client gives a parameter of wms_parameters in place of the
        shared one, if it gave one.

        Args:
            db (Session): The database session.
            client (str): The company the token names.
            code (str): The parameter.

        Returns:
            str | None: The client's own value, or None.
    '''
    return db.scalar(select(ClientParameter.value).where(ClientParameter.client == client,
                                                         ClientParameter.code == code))


def caller_out(
    db: Session,
    client: str
) -> CallerOut:
    '''
        Who is calling, what they see and how the portal looks for them.

        Args:
            db (Session): The database session.
            client (str): The company the token names.

        Returns:
            CallerOut: Every facility, or theirs with their role, and the brand.
    '''
    caller = CALLER.get()
    return CallerOut(email = caller.email, sees_all = caller.sees_all,
                     facility_id = caller.facility_id, facility_role = caller.facility_role,
                     brand = brand_of(db, client))


def _member_out(row: FacilityMember) -> MemberOut:
    '''
        A member as the API answers it.

        Args:
            row (FacilityMember): The row.
    '''
    return MemberOut(facility_id = row.facility_id, user_email = row.user_email, role = row.role,
                     created_by = row.created_by, created_at = row.created_at)


def list_members(
    db: Session,
    facility: Facility
) -> MembersResponse:
    '''
        The people working in a facility, by e-mail.

        Args:
            db (Session): The database session.
            facility (Facility): The facility.

        Returns:
            MembersResponse: Each with their role.
    '''
    rows = db.scalars(select(FacilityMember).where(
        FacilityMember.facility_id == facility.id, FacilityMember.active.is_(True))
        .order_by(FacilityMember.user_email)).all()
    return MembersResponse(items = [_member_out(row) for row in rows])


def save_member(
    db: Session,
    facility: Facility,
    data: MemberIn,
    user: str
) -> MemberOut:
    '''
        Gives a user a role in a facility, or changes it. A user who works in
        another facility of the company leaves it first; another company's
        memberships are never looked at.

        Args:
            db (Session): The database session.
            facility (Facility): The facility.
            data (MemberIn): The user and the role.
            user (str): Who gives it.

        Returns:
            MemberOut: The member.

        Raises:
            InvalidInputError: USER_IN_OTHER_FACILITY.
    '''
    email = data.user_email.strip().lower()
    elsewhere = db.scalar(select(FacilityMember).where(
        FacilityMember.client == facility.client, FacilityMember.user_email == email,
        FacilityMember.active.is_(True), FacilityMember.facility_id != facility.id))
    if elsewhere is not None:
        raise InvalidInputError(detail = WmsError.USER_IN_OTHER_FACILITY.value)
    row = db.get(FacilityMember, (facility.id, email))
    if row is None:
        row = FacilityMember(facility_id = facility.id, user_email = email,
                             client = facility.client)
        db.add(row)
    row.role, row.active, row.created_by = data.role, True, user
    db.flush()
    message = f'{user} gave {email} the role {data.role.value} in facility {facility.code}.'
    logger.info(message)
    return _member_out(row)


def remove_member(
    db: Session,
    facility: Facility,
    email: str,
    user: str
) -> None:
    '''
        Takes a user out of a facility; the row stays, inactive.

        Args:
            db (Session): The database session.
            facility (Facility): The facility.
            email (str): The user.
            user (str): Who takes them out.

        Raises:
            RegisterNotFoundError: MEMBER_NOT_FOUND.
    '''
    row = db.get(FacilityMember, (facility.id, email.strip().lower()))
    if row is None or not row.active:
        raise RegisterNotFoundError(detail = WmsError.MEMBER_NOT_FOUND.value)
    row.active = False
    db.flush()
    message = f'{user} took {row.user_email} out of facility {facility.code}.'
    logger.info(message)
