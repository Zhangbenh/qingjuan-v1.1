"""Recoverable auto-submission: short transactions, no user/session lock."""

import asyncio
import logging
from time import monotonic

from ..auth.service import utcnow
from .service import finalize_attempt

LOGGER = logging.getLogger("qingjuan.auto_submit")


class AutoSubmitWorker:
    def __init__(self, db, interval_seconds=5, batch_size=50, *, clock=None):
        self.db = db
        self.interval_seconds = interval_seconds
        self.batch_size = batch_size
        self.clock = clock or (lambda: utcnow())
        self._stop = None
        self._task = None
        self.last_metrics = {"completed": 0, "failed": 0, "elapsedMilliseconds": 0}
        self._retry_attempts = {}
        self._retry_tasks = {}

    async def start(self):
        if self._task is None:
            self._stop = asyncio.Event()
            self._task = asyncio.create_task(self._run(), name="qingjuan-auto-submit")

    async def stop(self):
        if self._task is not None:
            self._stop.set()
            await self._task
            self._task = None

    async def _run(self):
        while not self._stop.is_set():
            try:
                count = await asyncio.to_thread(self.run_batch)
            except Exception:  # noqa: BLE001 -- the independent sweep retries without exposing data
                # No SQL, DSN, student identifiers or exception details in logs.
                LOGGER.warning("Automatic submission failed; a later sweep will retry")
                count = 0
            if count >= self.batch_size or self.last_metrics.get("scanLimited", False):
                await asyncio.sleep(0)
                continue
            try:
                await asyncio.wait_for(self._stop.wait(), self.interval_seconds)
            except TimeoutError:
                pass

    def run_batch(self):
        started = monotonic()
        completed, failed, examined = 0, 0, 0
        skipped_tasks = [key for key, value in self._retry_tasks.items() if value[0] > started]
        skipped_attempts = [
            key for key, value in self._retry_attempts.items() if value[0] > started
        ]
        while (
            completed < self.batch_size
            and examined < self.batch_size * 2
            and (self._stop is None or not self._stop.is_set())
        ):
            examined += 1
            task, attempt = None, None
            try:
                with self.db.transaction() as conn:
                    now = self.clock()
                    task = conn.execute(
                        "SELECT t.* FROM public.tasks t WHERE t.status='open' "
                        "AND NOT(t.id=ANY(%s::uuid[])) AND EXISTS(SELECT FROM public.task_students s "
                        "WHERE s.task_id=t.id AND s.status='draft' AND s.effective_deadline_at<=%s "
                        "AND NOT(s.id=ANY(%s::uuid[]))) "
                        "ORDER BY t.id FOR UPDATE OF t SKIP LOCKED LIMIT 1",
                        (skipped_tasks, now, skipped_attempts),
                    ).fetchone()
                    if task is None:
                        break
                    attempt = conn.execute(
                        "SELECT * FROM public.task_students WHERE task_id=%s AND status='draft' "
                        "AND effective_deadline_at<=%s AND NOT(id=ANY(%s::uuid[])) "
                        "ORDER BY effective_deadline_at,id FOR UPDATE SKIP LOCKED LIMIT 1",
                        (task["id"], now, skipped_attempts),
                    ).fetchone()
                    if attempt is None:
                        skipped_tasks.append(task["id"])
                        continue
                    finalize_attempt(
                        conn, task, attempt, now=self.clock(), source="timeout", clock=self.clock
                    )
                completed += 1
                self._retry_attempts.pop(attempt["id"], None)
                self._retry_tasks.pop(task["id"], None)
            except Exception:  # noqa: BLE001 -- each failed attempt rolls back independently
                failed += 1
                if attempt is not None:
                    skipped_attempts.append(attempt["id"])
                    self._defer(self._retry_attempts, attempt["id"])
                elif task is not None:
                    skipped_tasks.append(task["id"])
                    self._defer(self._retry_tasks, task["id"])
                else:
                    break
        self.last_metrics = {
            "completed": completed,
            "failed": failed,
            "elapsedMilliseconds": round((monotonic() - started) * 1000),
            "scanLimited": examined >= self.batch_size * 2 and failed > 0,
        }
        if completed or failed:
            LOGGER.info(
                "Automatic submission sweep completed=%d failed=%d elapsed_ms=%d",
                completed,
                failed,
                self.last_metrics["elapsedMilliseconds"],
            )
        return completed

    def _defer(self, failures, identity):
        previous = failures.get(identity, (0, 0))[1]
        attempts = min(previous + 1, 8)
        pause = min(self.interval_seconds * 2 ** (attempts - 1), 60)
        failures[identity] = (monotonic() + pause, attempts)
