"""Independent non-billing-on-recovery worker for knowledge matching only."""

import asyncio
import logging

LOGGER = logging.getLogger("qingjuan.knowledge_matching")


class MatchingWorker:
    def __init__(self, service):
        self.service, self._task, self._stop = service, None, None

    async def start(self):
        if self._task is None and self.service.configured:
            self._stop = asyncio.Event()
            self._task = asyncio.create_task(self._run(), name="qingjuan-knowledge-matching")

    async def stop(self):
        if self._task is not None:
            self._stop.set()
            await self._task
            self._task = None

    async def _run(self):
        while not self._stop.is_set():
            try:
                count = await asyncio.to_thread(self.service.run_once)
            except Exception:  # noqa: BLE001 -- no provider, content or credentials in logs
                LOGGER.warning("Knowledge matching sweep unavailable")
                count = 0
            if count:
                await asyncio.sleep(0)
                continue
            try:
                await asyncio.wait_for(
                    self._stop.wait(), timeout=self.service.settings.matching_interval_seconds
                )
            except TimeoutError:
                pass
