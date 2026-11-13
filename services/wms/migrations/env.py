'''
    Alembic's entry point for the WMS: the migrations run on the connection
    the service hands over when it starts (`main.py`), never on a URL of
    their own, so they reach the same database with the same settings.
'''
# alembic.context is a proxy Alembic fills when it runs this file: its members
# do not exist for a static reader.
# pylint: disable=no-member
from alembic import context

from core.db_connection import Base
# Imported for what it does: it registers every table of the model.
import models.wms  # pylint: disable=unused-import

connection = context.config.attributes['connection']
# The version table carries the service's prefix, like every table of its own.
context.configure(connection = connection, target_metadata = Base.metadata,
                  version_table = 'wms_alembic_version')
with context.begin_transaction():
    context.run_migrations()
