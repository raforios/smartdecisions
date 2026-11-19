'''
    The BILLING models. Importing any of them loads the package, and so
    every table of the service: a relationship named by its class always
    finds it, and MODEL_TABLES lists them all.
'''
from core.db_connection import Base
from models import (
    billing,
    billing_cash,
    billing_catalog,
    billing_inventory,
    billing_records,
    billing_sales,
    billing_siat,
    billing_tables
)

MODEL_TABLES = [table for table in Base.metadata.sorted_tables
                if table.name.startswith('billing_')]
