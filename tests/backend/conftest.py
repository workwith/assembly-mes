from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

from app.config import settings
from app.db import engine
from app.modules.bom.storage import s3


@pytest.fixture(scope="module")
def isolated_schema():
    url = make_url(settings().database_url)
    assert url.database == "mes_test", "Integration tests require the dedicated mes_test database"
    connection_engine = create_engine(url)
    schema = f"test_{uuid4().hex}"
    with connection_engine.begin() as connection:
        connection.execute(text(f"CREATE SCHEMA {schema}"))
    try:
        with pytest.MonkeyPatch.context() as patch:
            patch.setenv("DATABASE_URL", url.update_query_dict(
                {"options": f"-csearch_path={schema}"}
            ).render_as_string(hide_password=False))
            engine.cache_clear()
            settings.cache_clear()
            s3.cache_clear()
            try:
                yield
            finally:
                if engine.cache_info().currsize:
                    engine().dispose()
                engine.cache_clear()
                settings.cache_clear()
                s3.cache_clear()
    finally:
        with connection_engine.begin() as connection:
            connection.execute(text(f"DROP SCHEMA {schema} CASCADE"))
        connection_engine.dispose()

@pytest.fixture(scope="module")
def migrate_isolated_schema(isolated_schema):
    config = Config("alembic.ini")
    command.upgrade(config, "head")
    command.check(config)
