'''
    The audit is the controller's: it is the one that holds the request, and
    with it the caller's token EVENTS asks for.

    `persist_run` and `persist_dataset` do not carry `@audit_event`: in
    `services/` there is no request, so such a record would go out with no
    token and EVENTS would refuse it (401), while the controller already
    audits the same change.
'''
from services.analytics_utils import persist_run
from services.commercial_utils import persist_dataset


def test_storing_a_run_or_a_dataset_does_not_audit_on_its_own():
    '''Neither is wrapped by `audit_event`: their controllers audit them.'''
    assert not hasattr(persist_run, '__wrapped__')
    assert not hasattr(persist_dataset, '__wrapped__')
