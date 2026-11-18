"""Independent single-task executor. Expired in-flight work is not silently re-billed."""

import asyncio
import logging

LOGGER = logging.getLogger("qingjuan.recognition")


class RecognitionWorker:
    def __init__(self, service):
        self.service = service
        self._task = None
        self._stop = None

    async def start(self):
        if self._task is None and self.service.configured:
            self._stop = asyncio.Event()
            self._task = asyncio.create_task(self._run(), name="qingjuan-question-recognition")

    async def stop(self):
        if self._task is not None:
            self._stop.set()
            await self._task
            self._task = None

    async def _run(self):
        while not self._stop.is_set():
            try:
                count = await asyncio.to_thread(self.service.run_once)
            except Exception:  # noqa: BLE001 -- background boundary must redact provider/SQL details
                LOGGER.warning("Recognition sweep unavailable; no provider details were logged")
                count = 0
            if count:
                await asyncio.sleep(0)
                continue
            try:
                await asyncio.wait_for(
                    self._stop.wait(), timeout=self.service.settings.recognition_interval_seconds
                )
            except TimeoutError:
                pass
