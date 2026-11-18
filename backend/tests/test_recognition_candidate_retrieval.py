"""Curriculum recall regressions; no supplier calls or application database writes."""

from __future__ import annotations

import json
from pathlib import Path
from uuid import UUID, uuid4

from app.modules.question_recognitions.repository import candidate_points


class CurriculumRows:
    def __init__(self, rows):
        self.rows = rows
        self.calls = []

    def execute(self, statement, params):
        self.calls.append((statement, params))
        return self

    def fetchall(self):
        return self.rows


def point(number, name, description="", lesson="", unit=""):
    return {
        "id": UUID(int=number),
        "name": name,
        "description": description,
        "boundary": "",
        "lesson": lesson,
        "unit": unit,
        "book": "测试册书",
    }


def curriculum_rows():
    path = Path(__file__).resolve().parents[2] / "database/seeds/jk2026-science-5a.json"
    nodes = json.loads(path.read_text())["nodes"]
    index = {node["id"]: node for node in nodes}
    rows = []
    for node in nodes:
        if node["node_type"] != "point" or node["status"] != "active":
            continue
        lesson = index[node["parent_id"]]
        unit = index[lesson["parent_id"]]
        book = index[unit["parent_id"]]
        if any(parent["status"] != "active" for parent in (lesson, unit, book)):
            continue
        rows.append(
            {key: node[key] for key in ("id", "name", "description", "boundary")}
            | {"lesson": lesson["name"], "unit": unit["name"], "book": book["name"]}
        )
    return rows


def test_real_curriculum_recalls_convex_shape_from_description_without_image_hints():
    """The printed stem never says 凸透镜; its description must make it discoverable."""
    rows = curriculum_rows()
    assert len(rows) > 100
    result = candidate_points(
        CurriculumRows(rows),
        uuid4(),
        "科学",
        "下图是四种透明玻璃片的侧面示意图，适合做普通放大镜镜片的是 A B C D",
    )
    names = [entry["name"] for entry in result]
    assert "凸透镜的形状特征" in names[:5]
    assert "放大镜的观察作用" in names
    assert "普通小车与月球车的结构比较" not in names
    assert "洋葱表皮临时装片的铺展要求" not in names
    assert 1 <= len(result) <= 20


def test_lesson_context_can_recall_point_with_different_name():
    rows = [
        point(1, "中央厚边缘薄", "根据镜片厚度判断形状。", "研究放大镜"),
        *[point(i, "无关概念", "无关描述") for i in range(2, 30)],
    ]
    result = candidate_points(CurriculumRows(rows), uuid4(), "科学", "观察放大镜")
    assert [entry["pointId"] for entry in result] == [str(UUID(int=1))]


def test_generic_question_framing_and_grammar_do_not_create_topic_matches():
    rows = [
        point(1, "普通小车", "分析车辆结构。"),
        point(2, "临时装片的制作", "借助显微镜观察细胞。"),
        *[point(i, "无关概念") for i in range(3, 30)],
    ]
    assert candidate_points(CurriculumRows(rows), uuid4(), "科学", "普通透明片的侧面") == []


def test_matching_is_repeat_insensitive_and_deterministic_with_twenty_candidate_cap():
    rows = [point(i, "观察", "根据实验观察现象。") for i in range(1, 40)]
    expected = [str(UUID(int=i)) for i in range(1, 21)]
    once = candidate_points(CurriculumRows(list(reversed(rows))), uuid4(), "科学", "观察")
    repeated = candidate_points(CurriculumRows(rows), uuid4(), "科学", "观察" * 100)
    assert [entry["pointId"] for entry in once] == expected
    assert [entry["pointId"] for entry in repeated] == expected


def test_small_curriculum_fallback_preserved_and_empty_large_book_not_fabricated():
    book_id = uuid4()
    conn = CurriculumRows([point(1, "观察"), point(2, "控制变量")])
    result = candidate_points(conn, book_id, "科学", "")
    assert len(result) == 2
    assert conn.calls[0][1] == (book_id, "科学")
    sql = conn.calls[0][0]
    assert "p.status='active'" in sql and "l.status='active'" in sql
    assert "u.status='active'" in sql and "b.status='active'" in sql
    assert "b.id=%s AND b.subject=%s" in sql
    assert (
        candidate_points(
            CurriculumRows([point(i, "无关概念") for i in range(1, 30)]), book_id, "科学", ""
        )
        == []
    )


def test_meaningful_chinese_description_works_without_spaces_and_normalizes_latin_case():
    rows = [
        point(1, "记录温度", "比较温度计测量物体温度的结果。"),
        point(2, "电路记录", "使用 LED 记录电路状态。"),
        *[point(i, "无关概念") for i in range(3, 30)],
    ]
    assert (
        candidate_points(CurriculumRows(rows), uuid4(), "科学", "温度计读数")[0]["name"]
        == "记录温度"
    )
    assert (
        candidate_points(CurriculumRows(rows), uuid4(), "科学", "ＬＥＤ")[0]["name"] == "电路记录"
    )
