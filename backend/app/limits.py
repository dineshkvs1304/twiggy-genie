"""Process-local limits for the single-worker demo deployment."""
from collections import deque
from contextlib import contextmanager
from math import ceil
from threading import BoundedSemaphore, Lock
from time import monotonic

from fastapi import HTTPException


class Window:
    def __init__(self, capacity, seconds=60, clock=monotonic, *, per_account=10):
        self.capacity = capacity
        self.per_account = per_account
        self.seconds = seconds
        self.clock = clock
        self.events = deque()
        self.lock = Lock()

    def retry_after(self, account=None):
        with self.lock:
            now = self.clock()
            while self.events and self.events[0][0] <= now - self.seconds:
                self.events.popleft()
            if len(self.events) >= self.capacity:
                return ceil(self.events[0][0] + self.seconds - now)
            if account:
                attempts = [t for t, key in self.events if key == account]
                if len(attempts) >= self.per_account:
                    return ceil(attempts[0] + self.seconds - now)
            self.events.append((now, account))
            return 0


# Guest sessions and the public evaluation client share this endpoint. Leave
# room for a full evaluation from one address, with a hard process-wide cap.
guest_requests = Window(240, per_account=200)


def check_guest_limit(request):
    peer = request.client.host if request.client else "unknown"
    delay = guest_requests.retry_after(peer)
    if delay:
        raise HTTPException(429, f"Too many guest sessions. Try again in {delay} seconds.",
                            headers={"Retry-After": str(delay)})


password_slots = BoundedSemaphore(2)
password_requests = Window(90)
model_requests = Window(20)


@contextmanager
def password_check(email):
    delay = password_requests.retry_after(email.casefold())
    if delay or not password_slots.acquire(blocking=False):
        raise HTTPException(429, "Try again shortly", headers={"Retry-After": str(delay or 2)})
    try:
        yield
    finally:
        password_slots.release()


class CachePolicy:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        private = scope["path"].startswith(("/api/", "/mcp"))

        async def respond(message):
            if message["type"] == "http.response.start":
                headers = message.setdefault("headers", [])
                headers.extend([
                    (b"x-frame-options", b"DENY"),
                    (b"x-content-type-options", b"nosniff"),
                    (b"referrer-policy", b"no-referrer"),
                    (b"permissions-policy", b"microphone=(self), camera=()"),
                ])
                if scope["path"] in {"/", "/index.html"}:
                    headers.append((b"content-security-policy",
                                    b"default-src 'self'; object-src 'none'; base-uri 'none'; "
                                    b"frame-ancestors 'none'; form-action 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'"))
                if private:
                    headers[:] = [(k, v) for k, v in headers if k.lower() != b"cache-control"]
                    headers.append((b"cache-control", b"no-store"))
                elif not any(k.lower() == b"cache-control" for k, _ in headers):
                    headers.append((b"cache-control", b"no-cache"))
            await send(message)

        await self.app(scope, receive, respond)
