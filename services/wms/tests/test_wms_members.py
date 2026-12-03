'''
    Who works in each facility and what they see.

    What they protect: a user works in one facility at a time, with its
    role; the company's managers see every facility, anybody else only the
    one they work in (another answers as if it did not exist, and so do its
    warehouses and their receipts); only managers and the facility's person
    in charge change its layout; the portal looks as the company says.
'''
import pytest

from core.exceptions import ForbiddenError, InvalidInputError, RegisterNotFoundError
from models.wms import ClientParameter, ClientSubdomain
from schemas.wms import Brand, FacilityRole, MemberIn, WmsError
from services import wms, wms_inbound, wms_inbound_records, wms_members, wms_warehouses
from services.wms_members import CALLER
from tests.layout_fixtures import (  # pylint: disable=unused-import
    A2,
    CLIENT,
    MANAGER,
    OTHER_CLIENT,
    _database,
    facility_in,
    warehouse_in
)
from tests.test_wms_inbound import VENDER, load_catalog, matched_warehouse, receipt

OPERATOR = 'operador@proani.com.bo'
CHIEF = 'encargado@proani.com.bo'


@pytest.fixture(autouse = True)
def _no_caller():
    '''Each test starts and ends without a caller, as the service's own work.'''
    token = CALLER.set(None)
    yield
    CALLER.reset(token)


def _as(
    db,
    email: str,
    role: str = 'SELLER'
) -> wms_members.Caller:
    '''Calls as a user of the company with that AUTH role.'''
    return wms_members.load_caller(db, {'email': email, 'role': role, 'client': CLIENT})


def _two_facilities(db) -> tuple:
    '''Planta Central with A1, and a second one; the chief and the operator work in the first.'''
    first = wms.find_facility(db, CLIENT, wms.create_facility(db, CLIENT, facility_in(),
                                                              MANAGER).facility_id)
    second = wms.find_facility(db, CLIENT, wms.create_facility(db, CLIENT, facility_in('PLANTA-02'),
                                                               MANAGER).facility_id)
    load_catalog(db)
    warehouse_id = matched_warehouse(db, first.id)
    chief = MemberIn(user_email = CHIEF, role = FacilityRole.RESPONSIBLE)
    wms_members.save_member(db, first, chief, MANAGER)
    wms_members.save_member(db, first, MemberIn(user_email = OPERATOR.upper(),
                                                role = FacilityRole.OPERATOR), MANAGER)
    return first, second, warehouse_id


def test_a_user_works_in_one_facility_at_a_time(db):
    '''Listed by e-mail; refused in a second facility; out of the first, free for the second.'''
    first, second, _ = _two_facilities(db)
    assert [(one.user_email, one.role) for one in wms_members.list_members(db, first).items] == [
        (CHIEF, FacilityRole.RESPONSIBLE), (OPERATOR, FacilityRole.OPERATOR)]
    with pytest.raises(InvalidInputError) as elsewhere:
        wms_members.save_member(db, second, MemberIn(user_email = OPERATOR,
                                                     role = FacilityRole.OPERATOR), MANAGER)
    assert elsewhere.value.detail == WmsError.USER_IN_OTHER_FACILITY.value
    wms_members.remove_member(db, first, OPERATOR, MANAGER)
    with pytest.raises(RegisterNotFoundError) as gone:
        wms_members.remove_member(db, first, OPERATOR, MANAGER)
    assert gone.value.detail == WmsError.MEMBER_NOT_FOUND.value
    moved = wms_members.save_member(db, second, MemberIn(user_email = OPERATOR,
                                                         role = FacilityRole.OPERATOR), MANAGER)
    assert moved.facility_id == second.id
    # Another company's memberships never block nor reveal this one's users.
    foreign = wms.find_facility(db, OTHER_CLIENT, wms.create_facility(
        db, OTHER_CLIENT, facility_in(), MANAGER).facility_id)
    taken = wms_members.save_member(db, foreign, MemberIn(user_email = OPERATOR,
                                                          role = FacilityRole.RESPONSIBLE), MANAGER)
    assert taken.facility_id == foreign.id
    assert _as(db, OPERATOR).facility_id == second.id


def test_each_user_sees_only_their_facility(db):
    '''The manager sees both; the operator one, not the other's warehouses; nobody, nothing.'''
    first, second, warehouse_id = _two_facilities(db)
    _as(db, MANAGER, 'MANAGER')
    assert len(wms.list_facilities(db, CLIENT).items) == 2
    wms.find_facility(db, CLIENT, second.id)

    caller = _as(db, OPERATOR)
    assert (caller.facility_id, caller.facility_role) == (first.id, FacilityRole.OPERATOR)
    assert [one.facility_id for one in wms.list_facilities(db, CLIENT).items] == [first.id]
    assert wms.find_warehouse(db, CLIENT, warehouse_id).facility_id == first.id
    with pytest.raises(RegisterNotFoundError) as hidden:
        wms.find_facility(db, CLIENT, second.id)
    assert hidden.value.detail == WmsError.FACILITY_NOT_FOUND.value
    wms_inbound.receive_inbound(db, CLIENT, receipt(), VENDER)
    assert len(wms_inbound_records.list_inbound(db, CLIENT, None).items) == 1
    assert not wms_inbound_records.list_inbound(db, CLIENT, warehouse_id + 1).items

    _as(db, 'nadie@proani.com.bo')
    assert not wms.list_facilities(db, CLIENT).items
    assert not wms_inbound_records.list_inbound(db, CLIENT, None).items
    with pytest.raises(RegisterNotFoundError):
        wms.find_warehouse(db, CLIENT, warehouse_id)


def test_only_managers_and_the_person_in_charge_design(db):
    '''The operator is refused a warehouse; the chief draws one in their facility.'''
    first, second, _ = _two_facilities(db)
    _as(db, OPERATOR)
    with pytest.raises(ForbiddenError) as refused:
        wms_warehouses.create_warehouse(db, CLIENT, first.id, warehouse_in(A2, code = 'A2'),
                                        OPERATOR)
    assert refused.value.detail == WmsError.DESIGN_NOT_ALLOWED.value
    _as(db, CHIEF)
    drawn = wms_warehouses.create_warehouse(db, CLIENT, first.id, warehouse_in(A2, code = 'B1'),
                                            CHIEF)
    assert drawn.code == 'B1'
    assert wms_members.caller_out(db, CLIENT).facility_role is FacilityRole.RESPONSIBLE
    _as(db, MANAGER, 'ADMIN')
    assert wms_members.caller_out(db, CLIENT).sees_all
    wms_members.check_design(second.id)


def test_the_portal_looks_as_the_company_says(db):
    '''Without its own value, BearSoft's; a company that comes through VENDER, VENDER's.'''
    assert wms_members.brand_of(db, CLIENT) is Brand.BEARSOFT
    db.add(ClientParameter(client = CLIENT, code = wms_members.BRAND, value = 'VENDER'))
    db.flush()
    assert wms_members.brand_of(db, CLIENT) is Brand.VENDER
    assert wms_members.brand_of(db, OTHER_CLIENT) is Brand.BEARSOFT


def test_a_company_with_its_own_subdomain_enters_only_through_it(db):
    '''proani only by its subdomain, one without only by BearSoft's, any from its own machine.'''
    # The registry is read on its own session of the shared database: committed.
    db.add(ClientSubdomain(client = CLIENT, subdomain = 'proani'))
    db.commit()
    for client, origin in ((CLIENT, 'https://proani.wms-vender.com'), (CLIENT, None),
                           (CLIENT, 'http://localhost:8090'), (CLIENT, 'http://127.0.0.1:8095'),
                           (OTHER_CLIENT, 'https://wms.bearsoft.com.bo'),
                           (OTHER_CLIENT, 'http://localhost:8095'), (OTHER_CLIENT, None)):
        wms_members.check_origin(client, origin)
    for client, origin in ((CLIENT, 'https://wms-vender.com'),
                           (CLIENT, 'https://wms.bearsoft.com.bo'),
                           (CLIENT, 'https://test.wms-vender.com'),
                           (OTHER_CLIENT, 'https://proani.wms-vender.com'),
                           (OTHER_CLIENT, 'https://wms-vender.com'),
                           (OTHER_CLIENT, 'https://www.wms-vender.com'),
                           (OTHER_CLIENT, 'https://nadie.wms-vender.com')):
        with pytest.raises(ForbiddenError) as refused:
            wms_members.check_origin(client, origin)
        assert refused.value.detail == WmsError.DOMAIN_NOT_ALLOWED.value


def test_the_subdomain_is_the_first_label_under_the_client_domain():
    '''The shared addresses and foreign hosts give none.'''
    assert wms_members.subdomain_of('https://PROANI.wms-vender.com') == 'proani'
    assert [wms_members.subdomain_of(one) for one in (
        'https://wms-vender.com', 'https://www.wms-vender.com', 'http://localhost:8095',
        'https://wms.bearsoft.com.bo', 'https://wms-vender.com.evil.io', None)] == [None] * 6
