"""Summary-review browser data is confined to disposable databases and private media.

The fixture uses the real V3 upload and confirmation operations. Only the
already-finished matching facts are seeded; no provider or test HTTP endpoint
is enabled, and the production API process keeps matching disabled.
"""

from pathlib import Path
from uuid import uuid4

from fastapi.testclient import TestClient
from psycopg.types.json import Jsonb

from app.config import Settings
from app.main import create_app
from app.modules.questions.content import writable

from .knowledge_support import POINT_A, POINT_B, POINT_C, kid
from .question_support import image_bytes, question_payload
from .roster_support import request_write
from .support import ORIGIN
from .test_foundation_api import API, bootstrap, headers, login
from .test_question_imports import zip_bytes


def seed_import_review_browser_fixture(database, records, media_directory):
    database.require_disposable()
    settings = Settings(
        db_dsn=database.app_dsn,
        allowed_origins=(ORIGIN,),
        media_root=Path(media_directory),
        auto_submit_enabled=False,
        recognition_enabled=False,
        matching_enabled=False,
        matching_model="fixture-summary-no-cloud",
    )
    book_id = kid("sciencebook")
    points = [
        {"id": str(POINT_A), "name": "观察"},
        {"id": str(POINT_B), "name": "控制变量"},
        {"id": str(POINT_C), "name": "测量"},
    ]
    cases = [
        ("fresh", "single", "汇总校对：观察叶片时，哪种记录方法更完整？"),
        ("image", "single", "图文校对：对照配图，比较实验方案时应怎样控制条件？"),
        ("failed", "essay", "人工补充知识点：怎样记录一次测量活动的数据？"),
        ("stale", "judge", "旧建议校验：比较温度影响时，应保持其他实验条件相同。"),
        ("active", "blank", "已确认示例：科学活动中既要____，也要如实____。"),
        ("empty", "multiple", "无推荐示例：下列哪些内容应写入测量记录？"),
    ]
    titles = {key: title for key, _, title in cases}
    questions = []
    for index, (key, kind, title) in enumerate(cases, 1):
        request = question_payload(kind, defaultScore=2)
        content = request["content"]
        content.pop("knowledgePointIds")
        content["stem"] = [{"type": "text", "text": title}]
        content["rubric"] = "本题为隔离验收样例，依据参考答案评分。"
        if kind == "single":
            values = (
                ["记录观察到的事实和条件。", "只凭印象，不保留记录。"]
                if key == "fresh"
                else ["只改变研究因素，其他条件保持相同。", "一次改变所有实验条件。"]
            )
            content["options"] = [
                {"id": letter, "content": [{"type": "text", "text": value}]}
                for letter, value in zip("AB", values, strict=True)
            ]
        elif kind == "essay":
            content["referenceAnswer"] = "记录测量对象、数值和单位，保留重复测量的原始结果。"
        elif kind == "blank":
            content["referenceAnswer"] = ["观察", "记录"]
        elif kind == "multiple":
            content["options"] = [
                {"id": "A", "content": [{"type": "text", "text": "测量数值与单位"}]},
                {"id": "B", "content": [{"type": "text", "text": "测量时的实验条件"}]},
            ]
        if key == "image":
            block = {
                "type": "image",
                "assetPath": "assets/summary-review.png",
                "alt": "隔离验收配图",
            }
            content["stem"].append(dict(block))
            content["options"][0]["content"].insert(0, dict(block))
        questions.append({"importKey": key, "sourceNumber": str(index), "request": request})
    document = {"version": 3, "packageId": str(uuid4()), "questions": questions}
    assets = {"assets/summary-review.png": image_bytes(size=(120, 80))}
    long_warning = "图文校对需检查图内标记与选项对应。" + (
        "此说明只用于验证长提示的折叠展示，不应撑高汇总行。" * 12
    )

    def suggestion(point, reason, evidence, *, auto_fill_eligible):
        return {
            "knowledgePointId": point["id"],
            "path": ["五年级上册", "验证单元", "第1课验证课", point["name"]],
            "reason": reason,
            "evidence": evidence,
            "autoFillEligible": auto_fill_eligible,
        }

    with TestClient(create_app(settings), base_url=ORIGIN, raise_server_exceptions=False) as client:
        login(client)
        response = client.post(
            API + "/teacher/question-import-jobs",
            headers=headers(bootstrap(client)["csrfToken"]),
            files={"file": ("summary-review.zip", zip_bytes(document, assets), "application/zip")},
            data={"bookId": str(book_id)},
        )
        assert response.status_code == 202, response.text
        batch = response.json()["job"]
        mapped = {item["importKey"]: item for item in batch["items"]}
        with database.connect() as conn:
            for key, item in mapped.items():
                if key == "failed":
                    status, proposals, warnings, failure = (
                        "failed",
                        [],
                        [],
                        {
                            "code": "MATCHING_PROVIDER_UNAVAILABLE",
                            "message": "隔离验收：匹配未完成，请手工选择知识点。",
                        },
                    )
                else:
                    status, failure = "matched", None
                    if key == "image":
                        proposals = [
                            suggestion(
                                points[1],
                                "直接考查实验条件控制。",
                                "其他条件保持相同。",
                                auto_fill_eligible=False,
                            ),
                            suggestion(
                                points[2],
                                "结合实验记录进行比较。",
                                "对照配图比较实验方案。",
                                auto_fill_eligible=False,
                            ),
                        ]
                        warnings = [long_warning]
                    elif key == "empty":
                        proposals = []
                        warnings = ["未找到可靠的同册匹配，请手工选择知识点。"]
                    else:
                        point = points[1] if key == "stale" else points[0]
                        proposals = [
                            suggestion(
                                point,
                                "隔离验收已有知识点建议。",
                                titles[key],
                                auto_fill_eligible=True,
                            )
                        ]
                        warnings = []
                conn.execute(
                    """UPDATE public.question_import_items SET status=%s,
                       suggestions_json=%s,warnings_json=%s,error_json=%s,
                       attempt_count=1,usage_json=%s WHERE id=%s""",
                    (
                        status,
                        Jsonb(proposals),
                        Jsonb(warnings),
                        None if failure is None else Jsonb(failure),
                        Jsonb({"callCount": 0, "fixture": True}),
                        item["id"],
                    ),
                )
            # An actual later edit establishes stale suggestions without fake A07 data.
            conn.execute(
                "UPDATE public.questions SET updated_at=updated_at WHERE id=%s",
                (mapped["stale"]["questionId"],),
            )
            conn.execute(
                """UPDATE public.question_import_jobs SET status='partially_failed',
                   started_at=clock_timestamp(),finished_at=clock_timestamp()
                   WHERE id=%s""",
                (batch["id"],),
            )
        active_id = mapped["active"]["questionId"]
        record = client.get(API + f"/teacher/questions/{active_id}").json()
        content = writable(record["content"])
        content["knowledgePointIds"] = [str(POINT_A)]
        saved = request_write(
            client,
            "PUT",
            f"/teacher/questions/{active_id}",
            {
                "content": content,
                "defaultScore": record["defaultScore"],
                "expectedUpdatedAt": record["updatedAt"],
                "knowledgeMatchingReview": {
                    "runId": record["importMatching"]["runId"],
                    "basedOnUpdatedAt": record["importMatching"]["basedOnUpdatedAt"],
                },
            },
        )
        assert saved.status_code == 200, saved.text
        confirmed = request_write(
            client,
            "PATCH",
            f"/teacher/questions/{active_id}/status",
            {"status": "active", "expectedUpdatedAt": saved.json()["updatedAt"]},
        )
        assert confirmed.status_code == 200, confirmed.text
        current = client.get(API + f"/teacher/question-import-jobs/{batch['id']}").json()
        assert current["questionCount"] == 6 and current["activeCount"] == 1
        assert current["draftCount"] == 5 and current["failedCount"] == 1
        stale = client.get(API + f"/teacher/questions/{mapped['stale']['questionId']}").json()
        assert stale["importMatching"]["stale"]

    return {
        "jobId": batch["id"],
        "packageId": document["packageId"],
        "bookId": str(book_id),
        "items": {
            key: {
                "questionId": mapped[key]["questionId"],
                "importKey": key,
                "sourceNumber": mapped[key]["sourceNumber"],
                "title": title,
            }
            for key, _, title in cases
        },
        "points": points,
        "longWarning": long_warning,
    }
