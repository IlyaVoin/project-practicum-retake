import os
from pathlib import Path

import psycopg
from psycopg.rows import dict_row

MIGRATIONS = Path(__file__).with_name("migrations")
MIGRATION_LOCK = 6527332149609639551


def connect(dsn: str | None = None):
    if dsn is None:
        dsn = os.environ.get("CAMPUSEVENTS_DATABASE_URL", "")
    return psycopg.connect(dsn, row_factory=dict_row, connect_timeout=5)


def migrate(dsn: str | None = None) -> None:
    with connect(dsn) as connection:
        connection.execute("SELECT pg_advisory_xact_lock(%s)", (MIGRATION_LOCK,))
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS schema_migrations (
                version INTEGER PRIMARY KEY,
                applied_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
            """
        )
        applied_versions = {
            row["version"] for row in connection.execute("SELECT version FROM schema_migrations")
        }
        for migration in sorted(MIGRATIONS.glob("*.sql")):
            version = int(migration.name.split("_", 1)[0])
            if version in applied_versions:
                continue
            connection.execute(migration.read_text(encoding="utf-8"))
            connection.execute("INSERT INTO schema_migrations (version) VALUES (%s)", (version,))
            applied_versions.add(version)
