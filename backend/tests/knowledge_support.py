"""Stable fictional curriculum IDs, confined to disposable test databases."""

from uuid import NAMESPACE_URL, uuid5


def kid(name):
    return uuid5(NAMESPACE_URL, "qingjuan:fixture:knowledge:" + name)


POINT_A, POINT_B, POINT_C, MATH_POINT = [kid(name) for name in ["a", "b", "c", "math"]]


def seed_knowledge(conn, teacher):
    for subject, key in [("科学", "science"), ("数学", "math")]:
        book, unit, lesson = [kid(key + name) for name in ["book", "unit", "lesson"]]
        conn.execute(
            "INSERT INTO public.knowledge_nodes(id,node_type,parent_id,name,subject,publisher,edition,grade_level,volume,created_by,updated_by) VALUES(%s,'book',NULL,'五年级上册',%s,'验证出版社','验证版',5,'上册',%s,%s)",
            (book, subject, teacher, teacher),
        )
        for node, kind, parent, label in [
            (unit, "unit", book, "验证单元"),
            (lesson, "lesson", unit, "第1课验证课"),
        ]:
            conn.execute(
                "INSERT INTO public.knowledge_nodes(id,node_type,parent_id,name,created_by,updated_by) VALUES(%s,%s,%s,%s,%s,%s)",
                (node, kind, parent, label, teacher, teacher),
            )
        for point, label in (
            [(POINT_A, "观察"), (POINT_B, "控制变量"), (POINT_C, "测量")]
            if subject == "科学"
            else [(MATH_POINT, "计算")]
        ):
            conn.execute(
                "INSERT INTO public.knowledge_nodes(id,node_type,parent_id,name,content_scope,description,boundary,source_refs,created_by,updated_by) VALUES(%s,'point',%s,%s,'textbook','验证内容','', '[]',%s,%s)",
                (point, lesson, label, teacher, teacher),
            )


def seed_legacy_browser_paper(database, records):
    from uuid import uuid4

    from psycopg.types.json import Jsonb

    from app.modules.questions.content import to_database

    from .question_support import question_payload

    paper_id, item_id = uuid4(), uuid4()
    snapshot = to_database(question_payload()["content"])
    snapshot["knowledge_tags"] = ["五年级 上册", "第4课 测量力的大小", "摩擦 力"]
    with database.connect() as conn:
        conn.execute(
            "INSERT INTO public.papers(id,title,subject,created_by) VALUES(%s,'旧知识点快照验收','科学',%s)",
            (paper_id, records["teacher_a"]),
        )
        conn.execute(
            "INSERT INTO public.paper_items(id,paper_id,sort_order,score,question_snapshot) VALUES(%s,%s,1,3,%s)",
            (item_id, paper_id, Jsonb(snapshot)),
        )
    return {"paperId": str(paper_id), "itemId": str(item_id), "snapshot": snapshot}
