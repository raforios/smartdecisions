'''
    What every route reads from its body exists in the model it receives:
    the controllers' tests never go through a route, so a field renamed in a
    DTO would only fail in production, as `supplier_name` did on purchases.
'''
import ast
import importlib
import inspect
import pkgutil
import textwrap

import routes


def _route_modules() -> list:
    '''Every module of the routes package.'''
    return [importlib.import_module(f'routes.{found.name}')
            for found in pkgutil.iter_modules(routes.__path__)]


def _missing_fields(endpoint) -> list[str]:
    '''The attributes an endpoint reads from a body parameter its model does not declare.'''
    models = {name: parameter.annotation
              for name, parameter in inspect.signature(endpoint).parameters.items()
              if hasattr(parameter.annotation, 'model_fields')}
    tree = ast.parse(textwrap.dedent(inspect.getsource(endpoint)))
    return [f'{endpoint.__name__}: {node.value.id}.{node.attr}'
            for node in ast.walk(tree)
            if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name)
            and node.value.id in models and not hasattr(models[node.value.id], node.attr)
            and node.attr not in models[node.value.id].model_fields]


def test_every_route_reads_only_fields_its_model_declares():
    '''A route reading a field its body no longer has would answer 500 on every call.'''
    endpoints = [route.endpoint for module in _route_modules() for route in module.router.routes]
    assert endpoints
    assert [missing for endpoint in endpoints for missing in _missing_fields(endpoint)] == []
