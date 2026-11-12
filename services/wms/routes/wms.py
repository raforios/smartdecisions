'''
    WMS: HTTP layer.

    Every route lives under `/v1/wms`, the prefix the gateway sends to this
    Lambda. The client is the company the token names, never a parameter.
'''
from fastapi import APIRouter

router = APIRouter(prefix = '/v1/wms', tags = ['WMS'])
