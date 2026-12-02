import os
import unittest
from uuid import uuid4

from psycopg import sql
from psycopg.conninfo import make_conninfo

from app.database import connect


class PostgresTestCase(unittest.TestCase):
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

