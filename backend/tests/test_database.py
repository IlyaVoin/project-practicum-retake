import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

from psycopg import IntegrityError, errors, sql
from psycopg.conninfo import make_conninfo

from app.database import connect, migrate


class MigrationTest(unittest.TestCase):
    def setUp(self):
        self.base_dsn = os.environ.get(
            "CAMPUSEVENTS_TEST_DATABASE_URL",
            os.environ.get("CAMPUSEVENTS_DATABASE_URL", ""),
        )
        self.schema = f"test_{uuid4().hex}"
        with connect(self.base_dsn) as connection:
            connection.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(self.schema)))
        self.addCleanup(self.drop_schema)
        self.dsn = make_conninfo(self.base_dsn, options=f"-csearch_path={self.schema}")

    def drop_schema(self):
        with connect(self.base_dsn) as connection:
            connection.execute(sql.SQL("DROP SCHEMA {} CASCADE").format(sql.Identifier(self.schema)))

    def test_installs_schema_and_preserves_records_on_restart(self):
        migrate(self.dsn)
        with connect(self.dsn) as connection:
            connection.execute("INSERT INTO categories (name) VALUES (%s)", ("Лекции",))

        migrate(self.dsn)
        with connect(self.dsn) as connection:
            tables = {
                row["tablename"]
                for row in connection.execute("SELECT tablename FROM pg_tables WHERE schemaname = current_schema()")
            }
            self.assertEqual(
                tables,
                {
                    "roles", "users", "sessions", "categories", "tags", "venues",
                    "events", "event_tags", "registrations", "tickets", "check_ins",
                    "reviews", "notifications", "schema_migrations",
                },
            )
            versions = connection.execute("SELECT version FROM schema_migrations")
            self.assertEqual([row["version"] for row in versions], [1])
            roles = connection.execute("SELECT code FROM roles ORDER BY id")
            self.assertEqual([row["code"] for row in roles], ["student", "organizer", "admin"])
            self.assertEqual(connection.execute("SELECT name FROM categories").fetchone()["name"], "Лекции")

    def test_rejects_registration_with_missing_references(self):
        migrate(self.dsn)
        with self.assertRaises(IntegrityError), connect(self.dsn) as connection:
            connection.execute(
                """
                INSERT INTO registrations (event_id, user_id, status, created_at, updated_at)
                VALUES (1, 1, 'confirmed', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)
                """
            )

    def test_rolls_back_failed_migration_without_advancing_version(self):
        migrate(self.dsn)
        with tempfile.TemporaryDirectory() as directory:
            migrations = Path(directory)
            (migrations / "002_invalid.sql").write_text(
                "CREATE TABLE partial (id INTEGER PRIMARY KEY);\n"
                "INSERT INTO missing VALUES (1);\n",
                encoding="utf-8",
            )
            with patch("app.database.MIGRATIONS", migrations), self.assertRaises(errors.UndefinedTable):
                migrate(self.dsn)

        with connect(self.dsn) as connection:
            versions = connection.execute("SELECT version FROM schema_migrations")
            self.assertEqual([row["version"] for row in versions], [1])
            self.assertIsNone(connection.execute("SELECT to_regclass('partial') AS name").fetchone()["name"])
