'''
    WMS Schemas: the codes the service answers with.

    The service returns data and stable codes, never text: the portal and
    VENDER translate them.
'''
from enum import Enum


class ParameterType(str, Enum):
    '''
        How a business value of docs/parametros.md is read.
    '''
    NUMBER = 'NUMBER'
    TEXT = 'TEXT'
