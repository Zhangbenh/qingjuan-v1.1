"""Recently used bank questions from the current teacher's own papers."""

from uuid import UUID


def require_own_paper(conn, teacher_id, paper_id):
    if paper_id is None:
        return
    row = conn.execute(
        "SELECT id FROM public.papers WHERE id=%s AND created_by=%s",
        (paper_id, teacher_id),
    ).fetchone()
    if row is None:
        from ...errors import ApiError

        raise ApiError("RESOURCE_NOT_FOUND")


def recently_used_map(conn, teacher_id, subject, question_ids, except_paper_id=None):
    ids = [UUID(str(value)) for value in question_ids]
    if not ids or not subject:
        return {}
    rows = conn.execute(
        """
        SELECT DISTINCT ON (item.source_question_id)
               item.source_question_id, paper.id, paper.title
        FROM public.paper_items item
        JOIN public.papers paper ON paper.id=item.paper_id
        WHERE paper.created_by=%s
          AND paper.subject=%s
          AND paper.status<>'archived'
          AND item.source_question_id=ANY(%s)
          AND (%s::uuid IS NULL OR paper.id<>%s)
        ORDER BY item.source_question_id, paper.updated_at DESC, paper.id DESC
        """,
        (teacher_id, subject, ids, except_paper_id, except_paper_id),
    ).fetchall()
    return {
        str(row["source_question_id"]): {
            "paperId": str(row["id"]),
            "paperTitle": row["title"],
        }
        for row in rows
    }


def hide_recently_used_clause():
    return """NOT EXISTS (
      SELECT 1 FROM public.paper_items item
      JOIN public.papers paper ON paper.id=item.paper_id
      WHERE item.source_question_id=q.id
        AND paper.created_by=%s
        AND paper.subject=%s
        AND paper.status<>'archived'
        AND (%s::uuid IS NULL OR paper.id<>%s)
    )"""
