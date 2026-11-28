'''
    Tests for the business values read from the service's parameters table
    (`core/service_parameters.py`).

    The table was seeded in moto from `docs/parametros.md` before the modules
    were imported (tests/conftest.py); here the reading itself is tested.
'''
from decimal import Decimal

import pytest


from core import service_parameters
from core.service_parameters import load_parameters


def test_the_values_come_typed_from_the_table():
    '''A NUMBER stored as Decimal comes back as the type the module reads.'''
    values = load_parameters({'RATE_DECIMALS': int, 'FIXED_REGIME_RATE': float,
                              'PARALLEL_CURRENCY': str})
    assert values == {'RATE_DECIMALS': 4, 'FIXED_REGIME_RATE': 6.86,
                      'PARALLEL_CURRENCY': 'USDT'}


def test_a_missing_value_stops_the_service():
    '''A code nobody seeded is not replaced by a number nobody chose.'''
    with pytest.raises(ValueError, match = 'NOT_SEEDED'):
        load_parameters({'NOT_SEEDED': int})


def test_a_whole_number_must_be_whole(monkeypatch: pytest.MonkeyPatch):
    '''2.5 days is refused where the module counts whole days.'''
    monkeypatch.setitem(service_parameters._SERVICE_PARAMETERS, 'HALF', Decimal('2.5')) # pylint: disable=protected-access
    with pytest.raises(ValueError, match = 'whole number'):
        load_parameters({'HALF': int})


def test_the_table_is_read_page_by_page(monkeypatch: pytest.MonkeyPatch):
    '''Every page of the scan is read, and the items come back by code.'''
    pages = [{'Items': [{'code': 'A', 'value': 1}], 'LastEvaluatedKey': {'code': 'A'}},
             {'Items': [{'code': 'B', 'value': 'x'}]}]

    class _Table:  # pylint: disable=too-few-public-methods
        '''A table that answers two pages.'''

        def scan(
            self,
            **kwargs: dict
        ) -> dict:
            '''The second page when asked to continue, the first otherwise.'''
            return pages[1] if kwargs else pages[0]

    class _Resource:  # pylint: disable=too-few-public-methods
        '''The DynamoDB resource, with that table.'''

        def Table(  # pylint: disable=invalid-name
            self,
            name: str  # pylint: disable=unused-argument
        ) -> _Table:
            '''The table.'''
            return _Table()

    monkeypatch.setattr(service_parameters.boto3, 'resource', lambda service: _Resource())
    assert service_parameters._read_service_parameters() == {'A': 1, 'B': 'x'}  # pylint: disable=protected-access
