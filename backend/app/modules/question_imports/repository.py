"""Append-only successful receipts. The application has no update/delete privilege."""

from psycopg.types.json import Jsonb


def find_receipt(conn, teacher_id, package_id):
    return conn.execute(
        "SELECT * FROM public.question_imports WHERE teacher_id=%s AND package_id=%s",
        (teacher_id, package_id),
    ).fetchone()


def insert_receipt(conn, import_id, teacher_id, package_id, content_hash, result):
    return conn.execute(
        """INSERT INTO public.question_imports(id,teacher_id,package_id,content_hash,result_json)
        VALUES(%s,%s,%s,%s,%s) RETURNING *""",
        (import_id, teacher_id, package_id, content_hash, Jsonb(result)),
    ).fetchone()
