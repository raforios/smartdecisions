'''
    The WMS models. Importing any of them loads the package, and so
    every table of the service: a relationship named by its class always
    finds it, and MODEL_TABLES lists them all.
'''
from core.db_connection import Base
from models import (
    wms,
    wms_history,
    wms_inbound,
    wms_integration,
    wms_layout,
    wms_layout_history,
    wms_outbound,
    wms_stock
)

MODEL_TABLES = [table for table in Base.metadata.sorted_tables
                if table.name.startswith('wms_')]
