import tempfile
from pathlib import Path
from unittest.mock import patch

from psycopg import IntegrityError, errors

from app.database import connect, migrate
from tests.database_fixture import PostgresTestCase


class MigrationTest(PostgresTestCase):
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
                    "reviews", "notifications", "activity_log", "schema_migrations",
                },
            )
            versions = connection.execute("SELECT version FROM schema_migrations ORDER BY version")
            self.assertEqual([row["version"] for row in versions], [1, 2, 3])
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
            (migrations / "004_invalid.sql").write_text(
                "CREATE TABLE partial (id INTEGER PRIMARY KEY);\n"
                "INSERT INTO missing VALUES (1);\n",
                encoding="utf-8",
            )
            with patch("app.database.MIGRATIONS", migrations), self.assertRaises(errors.UndefinedTable):
                migrate(self.dsn)

        with connect(self.dsn) as connection:
            versions = connection.execute("SELECT version FROM schema_migrations ORDER BY version")
            self.assertEqual([row["version"] for row in versions], [1, 2, 3])
            self.assertIsNone(connection.execute("SELECT to_regclass('partial') AS name").fetchone()["name"])
