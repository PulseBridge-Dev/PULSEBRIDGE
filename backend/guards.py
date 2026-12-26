"""Bound resource use before JWT verification, password verification and MongoDB."""
from collections import OrderedDict
from math import ceil
from time import monotonic

from starlette.requests import Request


class ApiGuard:
    """Per-worker token buckets. The server, not client-supplied headers, sets the peer."""

    def __init__(self, app, error, prefix=""):
        self.app = app
        self.error = error
        self.prefix = prefix
        self.buckets = OrderedDict()

    def consume(self, peer, bucket, capacity):
        now = monotonic()
        key = peer, bucket
        balance, last = self.buckets.pop(key, (capacity, now))
        tokens = min(capacity, balance + (now - last) * capacity / 60)
        self.buckets[key] = (tokens - 1 if tokens >= 1 else tokens, now)
        if len(self.buckets) > 16384:
            self.buckets.popitem(last=False)
        return 0 if tokens >= 1 else ceil((1 - tokens) * 60 / capacity)

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or scope["method"] == "OPTIONS":
            return await self.app(scope, receive, send)
        path = scope["path"].removeprefix(self.prefix).rstrip("/")
        if not path.startswith(("/v1/", "/sandbox/")):
            return await self.app(scope, receive, send)
        request = Request(scope)
        peer = request.client.host if request.client else "unknown"
        if path == "/sandbox/pause":
            bucket, limit = "admin", 6
        elif path.startswith("/v1/setup/"):
            bucket, limit = "setup", 12
        elif scope["method"] == "POST" and path.startswith("/v1/events/"):
            bucket, limit = "intake", 600
        elif scope["method"] == "POST":
            bucket, limit = "write", 30
        elif path == "/v1/me":
            bucket, limit = "session", 30
        else:
            bucket, limit = "read", 240
        delay = self.consume(peer, bucket, limit)
        if delay:
            response = self.error(request, 429, "RATE_LIMITED", "Too many requests.",
                                  {"Retry-After": str(delay), "Cache-Control": "no-store"})
            return await response(scope, receive, send)
        # MongoDB operators are server-owned. Query keys must be flat scalars.
        if any(not key.isascii() or not key.replace("_", "").isalnum()
               for key in request.query_params):
            response = self.error(request, 400, "BAD_REQUEST", "Invalid query parameter.")
            return await response(scope, receive, send)
        return await self.app(scope, receive, send)
