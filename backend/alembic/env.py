from alembic import context

from app.config import settings
from app.db import Base, engine
from app.modules.assembly.models import AssemblyRecord  # noqa: F401
from app.modules.audit.models import AuditLog  # noqa: F401
from app.modules.bom.models import BomVersion  # noqa: F401
from app.modules.identity.models import User  # noqa: F401
from app.modules.production.models import WorkOrder  # noqa: F401
from app.modules.routing.models import ProcessRoute  # noqa: F401
from app.modules.warehouse.models import SpareStock  # noqa: F401

if context.is_offline_mode():
    context.configure(url=settings().database_url, target_metadata=Base.metadata, literal_binds=True)
    with context.begin_transaction():
        context.run_migrations()
else:
    with engine().connect() as connection:
        context.configure(connection=connection, target_metadata=Base.metadata)
        with context.begin_transaction():
            context.run_migrations()
