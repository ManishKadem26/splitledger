"""Request IDs, access logs and the last-resort error handler."""

import logging
import re
import time
from uuid import uuid4

from starlette.datastructures import Headers, MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.core.context import request_id_var
from app.core.problems import problem_response

logger = logging.getLogger("app.access")

# Callers may supply an ID, but only a tame one: it ends up in logs.
_SAFE_ID = re.compile(r"[A-Za-z0-9._-]{8,64}")
_QUIET_PATHS = ("/health", "/metrics")


class RequestContextMiddleware:
    """Plain ASGI rather than BaseHTTPMiddleware, so context variables reach the endpoint."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        supplied = Headers(scope=scope).get("x-request-id", "")
        request_id = supplied if _SAFE_ID.fullmatch(supplied) else uuid4().hex
        token = request_id_var.set(request_id)
        started = time.perf_counter()
        status: int | None = None

        async def send_with_id(message: Message) -> None:
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
                MutableHeaders(scope=message)["X-Request-ID"] = request_id
            await send(message)

        try:
            await self.app(scope, receive, send_with_id)
        except Exception:
            logger.exception("Unhandled error")
            if status is not None:
                raise  # too late to send a clean error
            response = problem_response(
                scope["path"],
                status=500,
                slug="internal-error",
                title="Internal error",
                detail="Something went wrong. Quote the request ID when reporting it.",
            )
            await response(scope, receive, send_with_id)
        finally:
            failed = status is None or status >= 500
            quiet = scope["path"].startswith(_QUIET_PATHS) and not failed
            logger.log(
                logging.DEBUG if quiet else logging.INFO,
                "request",
                extra={
                    "data": {
                        "method": scope["method"],
                        "path": scope["path"],
                        "status": status,
                        "duration_ms": round((time.perf_counter() - started) * 1000, 1),
                        "user_id": scope.get("state", {}).get("user_id"),
                    }
                },
            )
            request_id_var.reset(token)
