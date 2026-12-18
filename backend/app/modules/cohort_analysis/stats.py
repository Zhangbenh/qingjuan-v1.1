"""Score and frozen-knowledge projections shared by class and grade analysis.

A submission contributes a score rate only when every question on that paper has a
formal score. Pending and ungraded answers are omitted, never treated as zero.
Knowledge rates use each formally scored answer, including answers inside a
still-pending submission. Parent nodes receive each answer once, matching the
student-analysis projection.
"""

from decimal import Decimal

from ..analytics.service import number
from ..knowledge.snapshot import frozen_nodes

BANDS = (
    (0, 20, False, "0%—20%（不含上限）"),
    (20, 40, False, "20%—40%（不含上限）"),
    (40, 60, False, "40%—60%（不含上限）"),
    (60, 80, False, "60%—80%（不含上限）"),
    (80, 100, True, "80%—100%（含满分）"),
)
LOW_AVERAGE = Decimal(60)
SHARP_DECLINE = Decimal(-10)
WEAK_RATE = Decimal(80)
CLASS_SPREAD = Decimal(15)


def mean(values):
    numbers = [Decimal(value) for value in values]
    if not numbers:
        return None
    return number(sum(numbers, Decimal(0)) / len(numbers))


def rate(score, full):
    if score is None or full is None:
        return None
    denominator = Decimal(full)
    if denominator <= 0:
        return None
    return Decimal(score) / denominator * 100


def score_bands(rates):
    counts = [0, 0, 0, 0, 0]
    for value in rates:
        if value is None:
            continue
        counts[min(4, int(Decimal(value) // 20))] += 1
    return [
        {
            "label": label,
            "lowerRate": lower,
            "upperRate": upper,
            "upperInclusive": inclusive,
            "count": count,
        }
        for (lower, upper, inclusive, label), count in zip(BANDS, counts, strict=True)
    ]


def submission_rate(submitted, assigned):
    if not assigned:
        return None
    return number(Decimal(submitted) / Decimal(assigned) * 100)


def student_flags(score_rate, graded, assigned, unsubmitted, delta):
    flags = []
    if graded >= 1 and score_rate is not None and Decimal(score_rate) < LOW_AVERAGE:
        flags.append("low-average")
    if unsubmitted >= 2 and assigned and unsubmitted * 2 >= assigned:
        flags.append("missing")
    if delta is not None and Decimal(delta) <= SHARP_DECLINE:
        flags.append("declining")
    if flags:
        flags.insert(0, "attention")
    return flags


def task_halves(rates):
    """Compare the later half of graded tasks with the earlier half. Need at least two."""
    if len(rates) < 2:
        return None
    split = len(rates) // 2
    earlier = sum((Decimal(value) for value in rates[:split]), Decimal(0)) / split
    later_values = rates[split:]
    later = sum((Decimal(value) for value in later_values), Decimal(0)) / len(later_values)
    return number(later - earlier)


def cohort_knowledge(items):
    grouped, unclassified_tasks = {}, set()
    classified = unclassified = 0
    for item in items:
        nodes = frozen_nodes(item["knowledge"])
        task_ids = set(item["taskIds"])
        student_ids = set(item["studentIds"])
        if nodes is None:
            unclassified += item["answerCount"]
            unclassified_tasks.update(task_ids)
            continue
        classified += item["answerCount"]
        for key, node in nodes.items():
            value = grouped.setdefault(
                key,
                {
                    **node,
                    "scoreSum": Decimal(0),
                    "fullScoreSum": Decimal(0),
                    "answerCount": 0,
                    "taskIds": set(),
                    "studentIds": set(),
                },
            )
            value["scoreSum"] += Decimal(item["scoreSum"])
            value["fullScoreSum"] += Decimal(item["fullScoreSum"])
            value["answerCount"] += item["answerCount"]
            value["taskIds"].update(task_ids)
            value["studentIds"].update(student_ids)
    children = {}
    for value in grouped.values():
        children.setdefault(value["parentId"], []).append(value)
    for values in children.values():
        values.sort(key=lambda value: (value["sortOrder"], value["nodeId"]))
    result, seen = [], set()

    def append(node):
        if node["nodeId"] in seen:
            return
        seen.add(node["nodeId"])
        result.append(
            {
                "nodeId": node["nodeId"],
                "nodeType": node["nodeType"],
                "parentId": node["parentId"],
                "name": node["name"],
                "sortOrder": node["sortOrder"],
                "scoreSum": number(node["scoreSum"]),
                "fullScoreSum": number(node["fullScoreSum"]),
                "rate": number(node["scoreSum"] / node["fullScoreSum"] * 100),
                "answerCount": node["answerCount"],
                "taskCount": len(node["taskIds"]),
                "studentCount": len(node["studentIds"]),
            }
        )
        for child in children.get(node["nodeId"], []):
            append(child)

    for node in children.get(None, []):
        append(node)
    for key in sorted(grouped):
        append(grouped[key])
    return result, {
        "gradedAnswers": classified + unclassified,
        "classifiedAnswers": classified,
        "unclassifiedAnswers": unclassified,
        "unclassifiedTasks": len(unclassified_tasks),
    }


def weakness_kind(grade_rate, class_rates):
    """grade-wide when the low rate is shared; class-specific when classes diverge."""
    present = [Decimal(value) for value in class_rates if value is not None]
    if grade_rate is None or not present or not any(value < WEAK_RATE for value in present):
        return "stable"
    spread = max(present) - min(present)
    if len(present) >= 2 and Decimal(grade_rate) < WEAK_RATE and (
        spread <= CLASS_SPREAD or all(value < WEAK_RATE for value in present)
    ):
        return "grade-wide"
    return "class-specific"
