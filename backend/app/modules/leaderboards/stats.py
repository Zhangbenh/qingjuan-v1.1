"""Recent-score projections and competition ranking for leaderboards.

Only fully graded whole-class submissions contribute a score rate. Pending,
ungraded and unsubmitted work is omitted, never treated as zero.
"""

from decimal import Decimal

from ..analytics.service import number
from ..cohort_analysis.stats import mean, rate

RULE = (
    "仅统计发给全班的已阅任务，排除指定学生补测；"
    "进退步按最近 1 次对比前 2 次均值计算。"
)
GENTLE_REMINDER = {
    "title": "小小波动，继续加油",
    "message": "最近一次成绩比前几次略有起伏，这很常见。按自己的节奏复习错题，下一步会更稳。老师和同学都在为你加油。",
}


def recent_window(rows):
    """Keep the latest up to three graded whole-class tasks, oldest first."""
    ordered = sorted(rows, key=lambda row: (row["publishedAt"], row["taskId"]))
    return ordered[-3:]


def score_rate(row):
    return rate(row["totalScore"], row["fullScore"])


def recent_delta(rates):
    """Compare the latest rate with earlier recent work. Need at least two scores."""
    values = [Decimal(str(value)) for value in rates]
    if len(values) < 2:
        return None
    if len(values) == 2:
        return number(values[1] - values[0])
    previous = (values[0] + values[1]) / 2
    return number(values[2] - previous)


def previous_average(rates):
    values = [Decimal(str(value)) for value in rates]
    if len(values) < 2:
        return None
    if len(values) == 2:
        return number(values[0])
    return number((values[0] + values[1]) / 2)


def competition_ranks(rows, metric):
    """Standard competition ranking on the primary metric rounded to 2 decimals."""
    ranked = []
    previous = object()
    rank = 0
    for index, row in enumerate(rows, start=1):
        value = row[metric]
        if value != previous:
            rank = index
            previous = value
        ranked.append({**row, "rank": rank})
    return ranked


def student_metrics(person, rows):
    graded = [row for row in rows if row["gradingStatus"] == "graded"]
    recent = recent_window(graded)
    rates = [value for row in recent if (value := score_rate(row)) is not None]
    latest = None if not rates else number(rates[-1])
    return {
        **person,
        "avgScoreRate": mean(rates),
        "latestScoreRate": latest,
        "previousAvgScoreRate": previous_average(rates),
        "delta": recent_delta(rates),
        "gradedCount": len(graded),
        "recentScores": [
            {
                "taskId": row["taskId"],
                "title": row["title"],
                "publishedAt": row["publishedAt"],
                "scoreRate": number(score_rate(row)),
            }
            for row in recent
            if score_rate(row) is not None
        ],
        "_rates": rates,
    }


def excellence_board(students, limit):
    eligible = [row for row in students if row["gradedCount"] >= 1 and row["avgScoreRate"] is not None]
    eligible.sort(
        key=lambda row: (
            -Decimal(str(row["avgScoreRate"])),
            -row["gradedCount"],
            -Decimal(str(row["latestScoreRate"] or 0)),
            row.get("studentNo") or "",
            row["studentId"],
        )
    )
    return competition_ranks(eligible, "avgScoreRate")[:limit]


def lagging_board(students, limit):
    eligible = [row for row in students if row["gradedCount"] >= 1 and row["avgScoreRate"] is not None]
    eligible.sort(
        key=lambda row: (
            Decimal(str(row["avgScoreRate"])),
            Decimal(str(row["latestScoreRate"] or 0)),
            -row["gradedCount"],
            row.get("studentNo") or "",
            row["studentId"],
        )
    )
    return competition_ranks(eligible, "avgScoreRate")[:limit]


def progress_board(students, limit):
    eligible = [
        row
        for row in students
        if row["gradedCount"] >= 2 and row["delta"] is not None and Decimal(str(row["delta"])) > 0
    ]
    eligible.sort(
        key=lambda row: (
            -Decimal(str(row["delta"])),
            -Decimal(str(row["latestScoreRate"] or 0)),
            -Decimal(str(row["avgScoreRate"] or 0)),
            row.get("studentNo") or "",
            row["studentId"],
        )
    )
    return competition_ranks(eligible, "delta")[:limit]


def decline_board(students, limit):
    eligible = [
        row
        for row in students
        if row["gradedCount"] >= 2 and row["delta"] is not None and Decimal(str(row["delta"])) < 0
    ]
    eligible.sort(
        key=lambda row: (
            Decimal(str(row["delta"])),
            Decimal(str(row["latestScoreRate"] or 0)),
            row.get("studentNo") or "",
            row["studentId"],
        )
    )
    return competition_ranks(eligible, "delta")[:limit]


def public_teacher_item(row, *, include_delta):
    item = {
        "rank": row["rank"],
        "studentId": row["studentId"],
        "studentName": row["studentName"],
        "studentNo": row["studentNo"],
        "classId": row["classId"],
        "className": row["className"],
        "avgScoreRate": row["avgScoreRate"],
        "latestScoreRate": row["latestScoreRate"],
        "previousAvgScoreRate": row["previousAvgScoreRate"] if include_delta else None,
        "delta": row["delta"] if include_delta else None,
        "gradedCount": row["gradedCount"],
        "recentScores": row["recentScores"],
    }
    return item


def public_student_item(row, self_id, *, include_delta):
    return {
        "rank": row["rank"],
        "studentId": row["studentId"],
        "studentName": row["studentName"],
        "avgScoreRate": row["avgScoreRate"],
        "latestScoreRate": row["latestScoreRate"],
        "delta": row["delta"] if include_delta else None,
        "gradedCount": row["gradedCount"],
        "recentScores": row["recentScores"],
        "isSelf": row["studentId"] == self_id,
    }


def find_rank(board, student_id):
    found = next((row["rank"] for row in board if row["studentId"] == student_id), None)
    return found
