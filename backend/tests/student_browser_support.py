"""Five-type student fixtures, confined to the disposable browser database."""

from copy import deepcopy

from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app

from .paper_support import create_paper, new_item
from .question_support import question_payload, uploaded_image
from .support import ORIGIN
from .test_foundation_api import login


def seed_student_browser_fixture(database, records, media_directory):
    database.require_disposable()
    with database.connect() as conn:
        conn.execute(
            "UPDATE public.class_members SET left_at=clock_timestamp() "
            "WHERE user_id=%s AND left_at IS NULL",
            (records["student_b"],),
        )
        conn.execute(
            "INSERT INTO public.class_members(class_id,user_id,joined_at) "
            "VALUES(%s,%s,clock_timestamp())",
            (records["class_a"], records["student_b"]),
        )
    settings = Settings(
        db_dsn=database.app_dsn,
        allowed_origins=(ORIGIN,),
        media_root=media_directory,
        auto_submit_enabled=False,
    )
    with TestClient(create_app(settings), base_url=ORIGIN) as client:
        login(client)
        image = uploaded_image(client)
        expected = {
            "single": "A",
            "multiple": ["A", "C"],
            "judge": "true",
            "blank": ["水", "温度"],
            "essay": "依据实验说明",
        }
        items = []
        for order, kind in enumerate(expected, 1):
            content = deepcopy(question_payload(kind)["content"])
            content["stem"] = [{"type": "text", "text": f"真实学生验证题 {order} · {kind}"}]
            content["referenceAnswer"] = expected[kind]
            if kind in {"single", "multiple"}:
                content["options"].append(
                    {"id": "C", "content": [{"type": "text", "text": "选项丙"}]}
                )
            if kind == "single":
                block = {"type": "image", "mediaId": image["mediaId"], "alt": "实验配图"}
                content["stem"].append(block)
                content["options"][0]["content"].append(deepcopy(block))
            items.append(new_item(kind, order=order, score=5, content=content))
        paper = create_paper(
            client, items, title="真实学生五题型验证", description="独立作答并检查保存状态"
        )["paper"]
    return {
        "paperId": paper["id"],
        "classId": str(records["class_a"]),
        "studentAId": str(records["student"]),
        "studentBId": str(records["student_b"]),
        "expectedByType": expected,
        "mediaId": image["mediaId"],
    }
