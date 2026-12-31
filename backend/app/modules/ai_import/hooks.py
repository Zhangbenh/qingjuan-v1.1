"""Keep AI import items aligned when administrators edit drafts on the web."""

from ..knowledge import repository as knowledge
from ..question_import_jobs.catalog import validate_scope
from ..questions.content import to_public, writable


def linked_item(conn, question_id):
    return conn.execute(
        """SELECT item.*, batch.book_id, batch.status AS batch_status, batch.id AS batch_id
           FROM public.ai_import_items item
           JOIN public.ai_import_batches batch ON batch.id=item.batch_id
           WHERE item.question_id=%s""",
        (question_id,),
    ).fetchone()


def check_web_scope(conn, record, content):
    item = linked_item(conn, record["id"])
    if item is None:
        return None
    validate_scope(conn, item["book_id"], content["knowledgePointIds"], content["subject"])
    return item


def public_batch_status(row):
    if row["status"] == "sealed" and row["review_invalidated"]:
        return "needs_reseal"
    return row["status"]


def invalidate_batch(conn, batch_id):
    conn.execute(
        """UPDATE public.ai_import_batches
           SET review_invalidated=true WHERE id=%s AND status='sealed'""",
        (batch_id,),
    )


def invalidate_linked_question(conn, question_id):
    item = linked_item(conn, question_id)
    if item is not None:
        invalidate_batch(conn, item["batch_id"])


def on_web_update(conn, record, content):
    item = check_web_scope(conn, record, content)
    if item is not None:
        invalidate_batch(conn, item["batch_id"])


def on_web_activate(conn, record, actor_id):
    item = linked_item(conn, record["id"])
    if item is None:
        return
    attached = knowledge.attach(conn, [record])[0]
    content = writable(to_public(attached))
    validate_scope(conn, item["book_id"], content["knowledgePointIds"], content["subject"])
    if item["status"] == "draft":
        conn.execute(
            """UPDATE public.ai_import_items SET status='confirmed',
                 confirmed_at=clock_timestamp(), confirmed_by=%s, confirmed_via='web'
               WHERE id=%s""",
            (actor_id, item["id"]),
        )
    invalidate_batch(conn, item["batch_id"])


def on_web_delete(conn, question_id, actor_id):
    item = linked_item(conn, question_id)
    if item is None:
        return
    if item["status"] == "draft":
        conn.execute(
            """UPDATE public.ai_import_items SET status='withdrawn', question_id=NULL,
                 withdrawn_at=clock_timestamp(), withdrawn_by=%s, withdrawn_via='web'
               WHERE id=%s""",
            (actor_id, item["id"]),
        )
    invalidate_batch(conn, item["batch_id"])
