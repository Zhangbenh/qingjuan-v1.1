"""Process-local concurrency and rate limits for AI import keys."""

from collections import defaultdict, deque
from threading import Lock
from time import monotonic

from ...errors import ApiError

WINDOW = 60.0
KEY_LIMIT = 120
MEDIA_LIMIT = 20
FAILED_KEY_LIMIT = 20
KEY_CONCURRENCY = 3
GLOBAL_CONCURRENCY = 3
MEDIA_CONCURRENCY = 1


class AiImportLimiter:
    def __init__(self, clock=monotonic):
        self.clock = clock
        self._lock = Lock()
        self._hits = defaultdict(deque)
        self._media_hits = defaultdict(deque)
        self._failed = defaultdict(deque)
        self._key_active = defaultdict(int)
        self._global_active = 0
        self._media_active = 0

    def _trim(self, bucket, now):
        while bucket and now - bucket[0] >= WINDOW:
            bucket.popleft()

    def _retry_after(self, bucket, now):
        if not bucket:
            return 1
        return max(1, int(WINDOW - (now - bucket[0]) + 0.999))

    def admit(self, key_id, *, media=False):
        now = self.clock()
        with self._lock:
            hits = self._hits[key_id]
            self._trim(hits, now)
            if len(hits) >= KEY_LIMIT:
                raise ApiError("RATE_LIMITED", retry_after=self._retry_after(hits, now))
            if media:
                media_hits = self._media_hits[key_id]
                self._trim(media_hits, now)
                if len(media_hits) >= MEDIA_LIMIT:
                    raise ApiError("RATE_LIMITED", retry_after=self._retry_after(media_hits, now))
            if (
                self._global_active >= GLOBAL_CONCURRENCY
                or self._key_active[key_id] >= KEY_CONCURRENCY
                or (media and self._media_active >= MEDIA_CONCURRENCY)
            ):
                raise ApiError("CONCURRENCY_LIMITED", retry_after=1)
            hits.append(now)
            if media:
                self._media_hits[key_id].append(now)
                self._media_active += 1
            self._key_active[key_id] += 1
            self._global_active += 1

    def admit_media(self, key_id):
        now = self.clock()
        with self._lock:
            media_hits = self._media_hits[key_id]
            self._trim(media_hits, now)
            if len(media_hits) >= MEDIA_LIMIT:
                raise ApiError("RATE_LIMITED", retry_after=self._retry_after(media_hits, now))
            if self._media_active >= MEDIA_CONCURRENCY:
                raise ApiError("CONCURRENCY_LIMITED", retry_after=1)
            media_hits.append(now)
            self._media_active += 1

    def release_media(self, key_id):
        with self._lock:
            if self._media_active > 0:
                self._media_active -= 1

    def release(self, key_id, *, media=False):
        with self._lock:
            if self._key_active[key_id] > 0:
                self._key_active[key_id] -= 1
            if self._global_active > 0:
                self._global_active -= 1
            if media and self._media_active > 0:
                self._media_active -= 1

    def note_failed_key(self, ip):
        now = self.clock()
        with self._lock:
            bucket = self._failed[ip or "unknown"]
            self._trim(bucket, now)
            if len(bucket) >= FAILED_KEY_LIMIT:
                raise ApiError("RATE_LIMITED", retry_after=self._retry_after(bucket, now))
            bucket.append(now)

    def snapshot(self):
        return {
            "requestsPerMinute": KEY_LIMIT,
            "mediaUploadsPerMinute": MEDIA_LIMIT,
            "concurrentRequests": KEY_CONCURRENCY,
            "concurrentMediaUploads": MEDIA_CONCURRENCY,
        }
