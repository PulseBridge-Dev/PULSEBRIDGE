"""Optional short-lived overview cache and negotiated HTTP compression."""
import asyncio
import hashlib
import json
import logging
import os

from pydantic import ValidationError
from redis.asyncio import Redis
from redis.exceptions import RedisError
from starlette_compress import CompressMiddleware

if __package__:
    from .metrics import Metrics, Window, project_metrics
else:
    from metrics import Metrics, Window, project_metrics


class ReadCompression:
    """Do not compress setup secrets, mutations or range responses."""
    def __init__(self, app):
        self.app = app
        self.compressed = CompressMiddleware(app, minimum_size=1024, zstd=False, brotli_quality=4)

    async def __call__(self, scope, receive, send):
        if (scope["type"] == "http" and scope["method"] == "GET"
                and not scope["path"].startswith("/v1/setup/")
                and b"range" not in dict(scope["headers"])):
            return await self.compressed(scope, receive, send)
        return await self.app(scope, receive, send)


def open_cache() -> Redis | None:
    url = os.getenv("PB_REDIS_URL", "").strip()
    if not url:
        return None
    try:
        return Redis.from_url(url, socket_connect_timeout=.1, socket_timeout=.1,
                              max_connections=16)
    except (ValueError, TypeError):
        logging.getLogger(__name__).warning("Invalid Redis configuration. Reading MongoDB directly.")
        return None


async def overview(cache: Redis | None, db, project: str, window: Window, fresh: bool) -> Metrics:
    if cache is None:
        return await project_metrics(db, project, window)
    # Only authorized members of the same project share this redacted aggregate.
    scope = json.dumps([os.getenv("CLERK_ISSUER"), db.name, project, window])
    key = "pulsebridge:metrics:v1:" + hashlib.sha256(scope.encode()).hexdigest()
    if not fresh:
        try:
            raw = await asyncio.wait_for(cache.get(key), timeout=.15)
            if raw is not None:
                return Metrics.model_validate_json(raw)
        except ValidationError:
            pass
        except (RedisError, OSError, TimeoutError):
            return await project_metrics(db, project, window)
    result = await project_metrics(db, project, window)
    try:
        await asyncio.wait_for(cache.set(key, result.model_dump_json(), ex=5), timeout=.15)
    except (RedisError, OSError, TimeoutError):
        pass
    return result
