from contextlib import contextmanager

import psycopg
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool


class Database:
    def __init__(self, settings):
        self.pool = ConnectionPool(
            settings.db_dsn,
            min_size=settings.pool_min_size,
            max_size=settings.pool_max_size,
            timeout=settings.pool_timeout,
            open=False,
            kwargs={
                "autocommit": True,
                "row_factory": dict_row,
                "connect_timeout": settings.connect_timeout,
                "options": "-c timezone=UTC -c statement_timeout=5000",
            },
            # Do not log connection strings or exception messages from the pool.
            name="qingjuan-app",
            configure=self.configure,
        )

    @staticmethod
    def configure(connection):
        identity = connection.execute("""
            SELECT current_user AS username,rolsuper,rolcreatedb,rolcreaterole,
              has_schema_privilege(current_user,'infra','USAGE') AS infra_access
            FROM pg_roles WHERE rolname=current_user
        """).fetchone()
        if (
            not identity
            or identity["username"] != "qingjuan_app"
            or any(
                identity[key]
                for key in ("rolsuper", "rolcreatedb", "rolcreaterole", "infra_access")
            )
        ):
            raise psycopg.OperationalError("Restricted application role verification failed")

    @contextmanager
    def transaction(self):
        with self.pool.connection() as connection, connection.transaction():
            yield connection

    def ready(self):
        with self.transaction() as connection:
            connection.execute("SELECT 1 FROM public.users LIMIT 0")
            connection.execute("SELECT token_hash, csrf_token FROM auth.sessions LIMIT 0")
