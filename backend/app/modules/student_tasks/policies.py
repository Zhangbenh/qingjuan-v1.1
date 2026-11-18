"""Shared read/write timing decisions; reads never finalize an attempt."""

from datetime import timedelta

from ..tasks.timing import availability


def effective_deadline(task, started_at):
    candidates = []
    if task["closes_at"] is not None:
        candidates.append(task["closes_at"])
    if task["time_limit_minutes"] is not None:
        candidates.append(started_at + timedelta(minutes=task["time_limit_minutes"]))
    return min(candidates) if candidates else None


def open_window(task, now):
    return availability(task, now) == "active" and (
        task.get("published_at") is None or now >= task["published_at"]
    )


def can_read_questions(task, attempt, now):
    if attempt["status"] == "submitted":
        return False
    if attempt["status"] == "draft":
        return attempt["started_at"] is not None and (
            task["opens_at"] is None or now >= task["opens_at"]
        )
    return open_window(task, now) and task["time_limit_minutes"] is None


def auto_submit_pending(task, attempt, now):
    deadline = attempt["effective_deadline_at"]
    return (
        task["status"] == "open"
        and attempt["status"] == "draft"
        and deadline is not None
        and now >= deadline
    )


def can_write_answers(task, attempt, now):
    return (
        attempt["status"] == "draft"
        and open_window(task, now)
        and (attempt["effective_deadline_at"] is None or now < attempt["effective_deadline_at"])
    )


def blank_answer(content):
    if content["question_type"] == "multiple":
        return []
    if content["question_type"] == "blank":
        return [""] * content["blank_count"]
    return ""


def valid_answer(answer, content):
    kind = content["question_type"]
    options = {option["id"] for option in content["options"]}
    if kind in {"single", "judge", "essay"}:
        if not isinstance(answer, str):
            return False
        if kind == "single":
            return answer == "" or answer in options
        if kind == "judge":
            return answer in {"", "true", "false"}
        return True
    if not isinstance(answer, list) or any(not isinstance(value, str) for value in answer):
        return False
    if kind == "multiple":
        return len(answer) == len(set(answer)) and set(answer) <= options
    return kind == "blank" and len(answer) == content["blank_count"]
