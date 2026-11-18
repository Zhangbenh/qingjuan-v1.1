from ..auth.service import timestamp
from ..tasks.service import summary
from . import repository


class DashboardService:
    def __init__(self, auth):
        self.auth = auth

    def read(self, raw, filters):
        with self.auth.authorized(raw, teacher=True) as (conn, actor, _):
            packet, recent, pending = repository.read_dashboard(conn, actor["id"], filters)
            now = packet["as_of"]
            return {
                "openTasks": packet["open_tasks"],
                "pendingSubmissions": packet["pending_submissions"],
                "submittedSubmissions": packet["submitted_submissions"],
                "gradedSubmissions": packet["graded_submissions"],
                "recentTasks": [summary(task, now) for task in recent],
                "pendingTasks": [summary(task, now) for task in pending],
                "asOf": timestamp(now),
            }
