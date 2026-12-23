"""The shared Alembic environment, driven by a one-revision project in a temporary folder."""

import asyncio
from pathlib import Path

from sqlalchemy import text
from testcontainers.core.container import DockerContainer

from hub_common.db import DatabaseSettings, create_database_engine
from hub_tools.testing.service_db import migrated_service_database

ENV_PY = """\
from hub_common.db.migrations import run_migrations

run_migrations(schema="core", target_metadata=None)
"""
REVISION = """\
from alembic import op

revision = "0001"
down_revision = None


def upgrade() -> None:
    op.execute("CREATE TABLE core.probe (id integer)")


def downgrade() -> None:
    op.execute("DROP TABLE core.probe")
"""


def write_project(root: Path) -> Path:
    (root / "versions").mkdir(parents=True)
    (root / "env.py").write_text(ENV_PY, encoding="utf-8")
    (root / "versions" / "0001_probe.py").write_text(REVISION, encoding="utf-8")
    return root


async def table_schemas(database: DatabaseSettings, table: str) -> list[str]:
    engine = create_database_engine(database)
    try:
        async with engine.connect() as conn:
            result = await conn.execute(
                text("SELECT table_schema FROM information_schema.tables WHERE table_name = :t"),
                {"t": table},
            )
            return sorted(row[0] for row in result)
    finally:
        await engine.dispose()


def test_run_migrations_uses_service_schema_for_version_table(
    postgres: DockerContainer, tmp_path: Path
) -> None:
    database = migrated_service_database("core", postgres, write_project(tmp_path / "migrations"))

    assert asyncio.run(table_schemas(database, "alembic_version")) == ["core"]
    assert asyncio.run(table_schemas(database, "probe")) == ["core"]
