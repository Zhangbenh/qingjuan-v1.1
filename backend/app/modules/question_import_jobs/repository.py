"""Teacher-owned jobs and immutable source mappings. Lock teacher before these rows."""

from psycopg.types.json import Jsonb


def find_job(conn, job_id, teacher_id, *, lock=False):
    return conn.execute(
        "SELECT * FROM public.question_import_jobs WHERE id=%s AND teacher_id=%s"
        + (" FOR UPDATE" if lock else ""),
        (job_id, teacher_id),
    ).fetchone()


def by_package(conn, teacher_id, package_id):
    return conn.execute(
        "SELECT * FROM public.question_import_jobs WHERE teacher_id=%s AND package_id=%s",
        (teacher_id, package_id),
    ).fetchone()


def items(conn, job_id, *, lock=False):
    return conn.execute(
        "SELECT i.*,q.status AS question_status,q.updated_at AS question_updated_at "
        "FROM public.question_import_items i LEFT JOIN public.questions q ON q.id=i.question_id "
        "WHERE i.job_id=%s ORDER BY i.created_at,i.id" + (" FOR UPDATE OF i" if lock else ""),
        (job_id,),
    ).fetchall()


def linked(conn, question_id):
    return conn.execute(
        "SELECT * FROM public.question_import_items WHERE question_id=%s", (question_id,)
    ).fetchone()


def lock_linked(conn, question_id, teacher_id):
    row = linked(conn, question_id)
    if row is None:
        return None, None
    job = find_job(conn, row["job_id"], teacher_id, lock=True)
    if job is None:
        return None, None
    item = conn.execute(
        "SELECT * FROM public.question_import_items WHERE id=%s FOR UPDATE", (row["id"],)
    ).fetchone()
    return job, item


def insert_job(conn, job_id, teacher_id, package, book_id, run_id, model, prompt):
    return conn.execute(
        """INSERT INTO public.question_import_jobs
        (id,teacher_id,package_id,book_id,content_hash,media_count,run_id,run_item_keys,model,prompt_version)
        VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING *""",
        (
            job_id,
            teacher_id,
            package.package_id,
            book_id,
            package.content_hash,
            len(package.media),
            run_id,
            Jsonb([q.import_key for q in package.questions]),
            model,
            prompt,
        ),
    ).fetchone()


def insert_item(conn, item_id, job_id, source, question, run_id):
    return conn.execute(
        """INSERT INTO public.question_import_items
        (id,job_id,import_key,source_number,question_id,run_id,based_on_updated_at)
        VALUES(%s,%s,%s,%s,%s,%s,%s) RETURNING *""",
        (
            item_id,
            job_id,
            source.import_key,
            source.source_number,
            question["id"],
            run_id,
            question["updated_at"],
        ),
    ).fetchone()


def set_item(conn, item_id, **values):
    allowed = {
        "status",
        "run_id",
        "based_on_updated_at",
        "suggestions_json",
        "warnings_json",
        "error_json",
        "usage_json",
        "attempt_count",
        "discarded_at",
        "question_id",
    }
    if not values or set(values) - allowed:
        raise ValueError("Unexpected import item update")
    return conn.execute(
        "UPDATE public.question_import_items SET "
        + ",".join(key + "=%s" for key in values)
        + " WHERE id=%s RETURNING *",
        tuple(
            Jsonb(v) if key.endswith("_json") and v is not None else v for key, v in values.items()
        )
        + (item_id,),
    ).fetchone()


def set_job(conn, job_id, **values):
    allowed = {
        "status",
        "run_id",
        "run_kind",
        "run_item_keys",
        "run_requests",
        "attempt_count",
        "lease_until",
        "error_json",
        "started_at",
        "finished_at",
        "model",
        "prompt_version",
    }
    if not values or set(values) - allowed:
        raise ValueError("Unexpected import job update")
    return conn.execute(
        "UPDATE public.question_import_jobs SET "
        + ",".join(key + "=%s" for key in values)
        + " WHERE id=%s RETURNING *",
        tuple(
            Jsonb(v)
            if (key.endswith("_json") or key in {"run_item_keys", "run_requests"}) and v is not None
            else v
            for key, v in values.items()
        )
        + (job_id,),
    ).fetchone()
