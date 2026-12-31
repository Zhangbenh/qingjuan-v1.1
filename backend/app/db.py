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
            # Establish the contract before any identity, advisory-lock or business SQL.
            # Do not inherit a different administrator default or a reused connection setting.
            connection.execute("SET TRANSACTION ISOLATION LEVEL READ COMMITTED")
            yield connection

    def ready(self):
        with self.transaction() as connection:
            connection.execute("SELECT id,node_type,parent_id FROM public.knowledge_nodes LIMIT 0")
            connection.execute(
                "SELECT question_id,point_id FROM public.question_knowledge_links LIMIT 0"
            )
            connection.execute("SELECT 1 FROM public.users LIMIT 0")
            connection.execute(
                "SELECT id,teacher_id,package_id,book_id,run_id,status FROM public.question_import_jobs LIMIT 0"
            )
            connection.execute(
                "SELECT job_id,import_key,question_id,run_id,based_on_updated_at FROM public.question_import_items LIMIT 0"
            )
            connection.execute(
                "SELECT recognition_job_id,source_item_key,confirmed_by,confirmed_at FROM public.questions LIMIT 0"
            )
            connection.execute(
                "SELECT id,teacher_id,request_id,status FROM public.question_recognition_jobs LIMIT 0"
            )
            quality_ready = connection.execute(
                "SELECT pg_get_constraintdef(oid) AS definition FROM pg_constraint WHERE conrelid='public.question_recognition_jobs'::regclass AND conname='question_recognition_jobs_run_kind_check'"
            ).fetchone()
            if not quality_ready or "'quality'" not in quality_ready["definition"]:
                raise psycopg.OperationalError("Recognition quality migration is required")
            connection.execute(
                "SELECT effective_deadline_at, submission_source FROM public.task_students LIMIT 0"
            )
            connection.execute("SELECT token_hash, csrf_token, policy FROM auth.sessions LIMIT 0")
            connection.execute(
                "SELECT opens_at, closes_at, time_limit_minutes FROM public.tasks LIMIT 0"
            )
            connection.execute(
                "SELECT id, teacher_id, package_id, content_hash, result_json, created_at "
                "FROM public.question_imports LIMIT 0"
            )
            connection.execute(
                "SELECT id, key_hash, owner_admin_id FROM public.ai_import_keys LIMIT 0"
            )
            connection.execute(
                "SELECT id, key_id, client_batch_id, status FROM public.ai_import_batches LIMIT 0"
            )
            connection.execute(
                "SELECT id, batch_id, import_key, request_hash FROM public.ai_import_items LIMIT 0"
            )
