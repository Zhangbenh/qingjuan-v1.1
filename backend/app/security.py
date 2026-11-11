import re
from collections import deque
from hashlib import sha256
from math import ceil
from secrets import compare_digest, token_urlsafe
from threading import Lock
from time import monotonic
from urllib.parse import urlsplit

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError

from .errors import ApiError

PASSWORDS = PasswordHasher(time_cost=3, memory_cost=65536, parallelism=4)
DUMMY_HASH = PASSWORDS.hash(token_urlsafe(32))


def hash_password(password):
    return PASSWORDS.hash(password)


def verify_password(encoded, password):
    try:
        return PASSWORDS.verify(encoded, password)
    except (VerificationError, InvalidHashError):
        return False


def new_token():
    return token_urlsafe(32)


def token_hash(token):
    return sha256(token.encode()).hexdigest()


def check_csrf(session, supplied):
    if (
        not supplied
        or not re.fullmatch(r"[A-Za-z0-9_-]{43}", supplied)
        or not compare_digest(session["csrf_token"], supplied)
    ):
        raise ApiError("CSRF_INVALID")


def check_origin(headers, allowed):
    origin = headers.get("origin")
    if origin is None:
        referer = headers.get("referer")
        if referer:
            try:
                parsed = urlsplit(referer)
            except ValueError:
                raise ApiError("ORIGIN_NOT_ALLOWED") from None
            origin = f"{parsed.scheme}://{parsed.netloc}"
    if origin not in allowed:
        raise ApiError("ORIGIN_NOT_ALLOWED")


class LoginLimiter:
    """Single-process sliding windows; bounded memory; no credential logging."""

    def __init__(self, settings, clock=monotonic):
        self.settings = settings
        self.clock = clock
        self.lock = Lock()
        self.ip = {}
        self.accounts = {}
        self.inflight = {}

    def _prune(self, table, now):
        cutoff = now - self.settings.rate_window_seconds
        for key in list(table):
            queue = table[key]
            while queue and queue[0] <= cutoff:
                queue.popleft()
            if not queue:
                del table[key]

    def _window(self, table, key, limit, now):
        queue = table.get(key)
        if queue and len(queue) >= limit:
            raise ApiError(
                "RATE_LIMITED",
                retry_after=max(1, ceil(queue[0] + self.settings.rate_window_seconds - now)),
            )
        if key not in table and len(table) >= self.settings.rate_capacity:
            raise ApiError("RATE_LIMITED", retry_after=self.settings.rate_window_seconds)

    def before(self, account, ip):
        now = self.clock()
        with self.lock:
            self._prune(self.ip, now)
            self._prune(self.accounts, now)
            self._window(self.ip, ip, self.settings.rate_ip_limit, now)
            self._window(self.accounts, account, self.settings.rate_account_limit, now)
            failures = self.accounts.get(account, ())
            if len(failures) + self.inflight.get(account, 0) >= self.settings.rate_account_limit:
                wait = (
                    ceil(failures[0] + self.settings.rate_window_seconds - now) if failures else 1
                )
                raise ApiError("RATE_LIMITED", retry_after=max(1, wait))
            if (
                account not in self.accounts
                and account not in self.inflight
                and len(self.accounts.keys() | self.inflight.keys()) >= self.settings.rate_capacity
            ):
                raise ApiError("RATE_LIMITED", retry_after=self.settings.rate_window_seconds)
            self.ip.setdefault(ip, deque()).append(now)
            self.inflight[account] = self.inflight.get(account, 0) + 1

    def _release(self, account):
        count = self.inflight.get(account, 0)
        if count <= 1:
            self.inflight.pop(account, None)
        else:
            self.inflight[account] = count - 1

    def cancelled(self, account):
        with self.lock:
            self._release(account)

    def failed(self, account):
        now = self.clock()
        with self.lock:
            self._release(account)
            self._prune(self.accounts, now)
            if account not in self.accounts and len(self.accounts) >= self.settings.rate_capacity:
                raise ApiError("RATE_LIMITED", retry_after=self.settings.rate_window_seconds)
            self.accounts.setdefault(account, deque()).append(now)

    def succeeded(self, account):
        with self.lock:
            self._release(account)
            self.accounts.pop(account, None)
