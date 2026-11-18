#!/usr/bin/env python3
"""Strict, repeatable migration of the reviewed 37-question catalog.

Read-only by default. Run with backend/.venv/bin/python; never infer a point
from an array position, a display name, or the current source-paper snapshot.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path
from uuid import UUID

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))

import psycopg
from app.config import Settings
from psycopg.conninfo import conninfo_to_dict, make_conninfo
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

SEED = ROOT / "database/seeds/jk2026-science-5a.json"
NODE_COLUMNS = (
    "id",
    "node_type",
    "parent_id",
    "name",
    "sort_order",
    "status",
    "subject",
    "publisher",
    "edition",
    "grade_level",
    "volume",
    "content_scope",
    "description",
    "boundary",
    "source_refs",
)


def digest(value):
    return hashlib.sha256(
        json.dumps(
            value, sort_keys=True, ensure_ascii=False, separators=(",", ":")
        ).encode()
    ).hexdigest()


def public_rows(connection):
    tables = connection.execute(
        "SELECT tablename FROM pg_tables WHERE schemaname='public' ORDER BY tablename"
    ).fetchall()
    result = {}
    for item in tables:
        table = item["tablename"]
        if not re.fullmatch(r"[a-z_]+", table):
            raise ValueError("Unexpected table name")
        # The new association table has a composite key, not an id column.
        order = "question_id,point_id" if table == "question_knowledge_links" else "id"
        result[table] = connection.execute(
            f"SELECT coalesce(jsonb_agg(to_jsonb(t) ORDER BY {order}),'[]') AS rows "
            f"FROM public.{table} t"
        ).fetchone()["rows"]
    return result


def validate_seed(seed):
    nodes, questions = seed["nodes"], seed["questions"]
    if (len(nodes), len(questions), sum(len(q["pointIds"]) for q in questions)) != (
        229,
        37,
        50,
    ):
        raise ValueError("Reviewed seed counts differ from 229/37/50")
    if (
        len({n["id"] for n in nodes}) != 229
        or len({q["questionId"] for q in questions}) != 37
    ):
        raise ValueError("Duplicate seed identifiers")
    by_id = {n["id"]: n for n in nodes}
    for node in nodes:
        UUID(node["id"])
        if not node["name"] or re.search(r"\s", node["name"]):
            raise ValueError("Node name contains whitespace")
        parent = by_id.get(node["parent_id"])
        required = {"book": None, "unit": "book", "lesson": "unit", "point": "lesson"}[
            node["node_type"]
        ]
        if node["node_type"] == "book" and node["parent_id"] is not None:
            raise ValueError("Book must have no parent")
        if (parent["node_type"] if parent else None) != required:
            raise ValueError("Seed has a nonadjacent parent")
    for question in questions:
        ids = question["pointIds"]
        if not 1 <= len(ids) <= 20 or len(set(ids)) != len(ids):
            raise ValueError("Invalid selected-point set")
        if any(
            point not in by_id or by_id[point]["node_type"] != "point" for point in ids
        ):
            raise ValueError("Question selected a nonpoint node")


def expected_tags(question, nodes):
    groups = {kind: {} for kind in ("book", "unit", "lesson", "point")}
    for point in question["pointIds"]:
        node = nodes[point]
        while node:
            groups[node["node_type"]][node["id"]] = node
            node = nodes.get(node["parent_id"])
    # The original atomic tags were ordered by the main/related point traversal,
    # within each of the four levels. Do not compare by tag-array position.
    return {node["name"] for group in groups.values() for node in group.values()}


def check_questions(current, baseline, seed, *, migrated):
    by_id = {q["id"]: q for q in current["questions"]}
    before = {q["id"]: q for q in baseline["questions"]}
    expected = {q["questionId"] for q in seed["questions"]}
    if set(by_id) != expected or set(before) != expected:
        raise ValueError(
            "Question identifiers no longer match the reviewed 37-question list"
        )
    creators = {q["created_by"] for q in before.values()}
    if len(creators) != 1:
        raise ValueError("Migration requires the single reviewed creating teacher")
    nodes = {n["id"]: n for n in seed["nodes"]}
    for mapped in seed["questions"]:
        key = mapped["questionId"]
        old, now = before[key], by_id[key]
        if {k: v for k, v in old.items() if k != "updated_at"} != {
            k: v for k, v in now.items() if k != "updated_at"
        }:
            raise ValueError(
                f"Question content, owner, status, or original labels changed: {key}"
            )
        if not migrated and old["updated_at"] != now["updated_at"]:
            raise ValueError(f"Question edit token changed since backup: {key}")
        if set(now["knowledge_tags"]) != expected_tags(mapped, nodes):
            raise ValueError(
                f"Original atomic labels disagree with reviewed point mapping: {key}"
            )
    for table, old in baseline.items():
        if table == "questions":
            continue
        if current.get(table) != old:
            raise ValueError(
                f"Preserved business records changed since backup: {table}"
            )
    return next(iter(creators))


def check_catalog(current, seed, owner):
    actual = current.get("knowledge_nodes", [])
    if not actual:
        if current.get("question_knowledge_links"):
            raise ValueError("Links exist without the reviewed catalog")
        return False
    if len(actual) != 229:
        raise ValueError(
            "Existing catalog has an unexpected node count; no overwrite performed"
        )
    actual_by_id = {n["id"]: n for n in actual}
    for expected in seed["nodes"]:
        row = actual_by_id.get(expected["id"])
        if row is None or any(
            row.get(column) != expected[column] for column in NODE_COLUMNS
        ):
            raise ValueError(
                "Existing deterministic catalog differs; no overwrite performed"
            )
        if row["created_by"] != owner or row["updated_by"] != owner:
            raise ValueError("Catalog maintenance teacher differs")
    expected_links = {
        (q["questionId"], point) for q in seed["questions"] for point in q["pointIds"]
    }
    actual_links = {
        (link["question_id"], link["point_id"])
        for link in current.get("question_knowledge_links", [])
    }
    if (
        actual_links != expected_links
        or len(current.get("question_knowledge_links", [])) != 50
    ):
        raise ValueError(
            "Existing question associations differ; no overwrite performed"
        )
    if any(link["created_by"] != owner for link in current["question_knowledge_links"]):
        raise ValueError("Association creator differs")
    return True


def migrate(connection, seed, baseline, apply=False):
    validate_seed(seed)
    with connection.transaction():
        if not apply:
            connection.execute("SET TRANSACTION READ ONLY")
        if apply:
            connection.execute("SELECT pg_advisory_xact_lock(175033, 5)")
            connection.execute(
                "SELECT id FROM public.questions ORDER BY id FOR UPDATE"
            ).fetchall()
        current = public_rows(connection)
        initial_owner = {q["created_by"] for q in baseline["questions"]}
        if len(initial_owner) != 1:
            raise ValueError("Baseline must identify a single creating teacher")
        owner = next(iter(initial_owner))
        migrated = check_catalog(current, seed, owner)
        check_questions(current, baseline, seed, migrated=migrated)
        schema_ready = (
            "knowledge_nodes" in current and "question_knowledge_links" in current
        )
        if apply and not schema_ready:
            raise ValueError(
                "Apply additive migration 005 before backfilling the catalog"
            )
        if apply and not migrated:
            # Parent-before-child order is part of the reviewed seed, independent
            # from the question array and the visible label order.
            for node in seed["nodes"]:
                values = [
                    Jsonb(node[column])
                    if column == "source_refs" and node[column] is not None
                    else node[column]
                    for column in NODE_COLUMNS
                ]
                connection.execute(
                    "INSERT INTO public.knowledge_nodes("
                    + ",".join(NODE_COLUMNS)
                    + ",created_by,updated_by) "
                    "VALUES(" + ",".join(["%s"] * (len(NODE_COLUMNS) + 2)) + ")",
                    [*values, owner, owner],
                )
            for question in seed["questions"]:
                for point in question["pointIds"]:
                    connection.execute(
                        "INSERT INTO public.question_knowledge_links(question_id,point_id,created_by) VALUES(%s,%s,%s)",
                        (question["questionId"], point, owner),
                    )
            connection.execute("SET CONSTRAINTS ALL IMMEDIATE")
            after = public_rows(connection)
            check_catalog(after, seed, owner)
            check_questions(after, baseline, seed, migrated=True)
        return {
            "mode": "apply" if apply else "preflight",
            "alreadyMigrated": migrated,
            "schemaReady": schema_ready,
            "questionCount": 37,
            "nodeCount": 229,
            "linkCount": 50,
            "seedSha256": digest(seed),
            "preservedTables": [t for t in baseline if t != "questions"],
        }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", default="qingjuan")
    parser.add_argument(
        "--baseline",
        type=Path,
        required=True,
        help="Private pre-cutover before-public-data.json",
    )
    parser.add_argument("--seed", type=Path, default=SEED)
    parser.add_argument(
        "--apply",
        action="store_true",
        help="Explicitly commit the verified catalog and associations",
    )
    parser.add_argument("--report", type=Path)
    args = parser.parse_args()
    if not re.fullmatch(r"qingjuan(?:_verify_[a-z0-9_]+)?", args.database):
        parser.error(
            "Only the project main database or isolated verification databases are supported"
        )
    seed = json.loads(args.seed.read_text())
    baseline = json.loads(args.baseline.read_text())
    fields = conninfo_to_dict(Settings.from_env().db_dsn)
    fields["dbname"] = args.database
    with psycopg.connect(make_conninfo(**fields), row_factory=dict_row) as connection:
        result = migrate(connection, seed, baseline, apply=args.apply)
    if args.report:
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n")
        args.report.chmod(0o600)
    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, psycopg.Error) as error:
        # Do not dump connection strings, question bodies, or private records.
        print(
            "Migration stopped: "
            + (
                str(error)
                if not isinstance(error, psycopg.Error)
                else error.__class__.__name__
            ),
            file=sys.stderr,
        )
        raise SystemExit(1)
