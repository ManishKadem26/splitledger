"""Errors as RFC 7807 problem details (application/problem+json)."""

import logging
from collections.abc import Mapping
from http import HTTPStatus
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from sqlalchemy.exc import OperationalError
from sqlalchemy.exc import TimeoutError as PoolTimeoutError
from starlette.exceptions import HTTPException

from app.core.context import request_id_var

logger = logging.getLogger(__name__)


class Problem(BaseModel):
    """The body of every error response."""

    type: str
    title: str
    status: int
    detail: str
    instance: str
    request_id: str
    errors: list[dict[str, Any]] | None = None


class ProblemError(Exception):
    """An expected failure that the caller should be told about."""

    status = 400
    slug = "bad-request"
    title = "Bad request"

    def __init__(self, detail: str) -> None:
        super().__init__(detail)
        self.detail = detail


class NotFoundError(ProblemError):
    status, slug, title = 404, "not-found", "Not found"


class ForbiddenError(ProblemError):
    status, slug, title = 403, "forbidden", "Not allowed"


class UnauthorizedError(ProblemError):
    status, slug, title = 401, "unauthorized", "Sign in required"


class ConflictError(ProblemError):
    status, slug, title = 409, "conflict", "Conflict"


class InsufficientFundsError(ProblemError):
    status, slug, title = 409, "insufficient-funds", "Insufficient funds"


class SettlementExceedsDebtError(ProblemError):
    status, slug, title = 409, "settlement-exceeds-debt", "Settlement is more than is owed"


class AlreadyReversedError(ProblemError):
    status, slug, title = 409, "already-reversed", "Entry already reversed"


class IdempotencyKeyReusedError(ProblemError):
    status, slug, title = 422, "idempotency-key-reused", "Idempotency key reused"


class InvalidSplitError(ProblemError):
    status, slug, title = 422, "invalid-split", "Split does not add up"


def problem_response(
    path: str,
    *,
    status: int,
    slug: str,
    title: str,
    detail: str,
    errors: list[dict[str, Any]] | None = None,
    headers: Mapping[str, str] | None = None,
) -> JSONResponse:
    problem = Problem(
        type=f"urn:splitledger:problem:{slug}",
        title=title,
        status=status,
        detail=detail,
        instance=path,
        request_id=request_id_var.get(),
        errors=errors,
    )
    return JSONResponse(
        problem.model_dump(exclude_none=True),
        status_code=status,
        media_type="application/problem+json",
        headers=headers,
    )


async def _on_problem(request: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, ProblemError)  # noqa: S101 - narrows the type for mypy
    return problem_response(
        request.url.path,
        status=exc.status,
        slug=exc.slug,
        title=exc.title,
        detail=exc.detail,
        headers={"WWW-Authenticate": "Bearer"} if exc.status == 401 else None,
    )


async def _on_validation_error(request: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, RequestValidationError)  # noqa: S101
    # Pydantic also reports the rejected input. Leave it out: it may be a password.
    errors = [
        {"field": ".".join(str(part) for part in e["loc"][1:]), "message": e["msg"]}
        for e in exc.errors()
    ]
    return problem_response(
        request.url.path,
        status=422,
        slug="validation-error",
        title="Request is not valid",
        detail="One or more fields are missing or invalid.",
        errors=errors,
    )


async def _on_http_exception(request: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, HTTPException)  # noqa: S101
    return problem_response(
        request.url.path,
        status=exc.status_code,
        slug="http-error",
        title=HTTPStatus(exc.status_code).phrase,
        detail=str(exc.detail),
        headers=exc.headers,
    )


async def _on_database_unavailable(request: Request, exc: Exception) -> JSONResponse:
    """Lost connection, lock timeout or exhausted pool: nothing was committed."""
    logger.error("Database unavailable", exc_info=exc)
    return problem_response(
        request.url.path,
        status=503,
        slug="temporarily-unavailable",
        title="Temporarily unavailable",
        detail="The service is busy. Retry with the same Idempotency-Key.",
        headers={"Retry-After": "1"},
    )


def install_problem_handlers(app: FastAPI) -> None:
    app.add_exception_handler(ProblemError, _on_problem)
    app.add_exception_handler(RequestValidationError, _on_validation_error)
    app.add_exception_handler(HTTPException, _on_http_exception)
    app.add_exception_handler(OperationalError, _on_database_unavailable)
    app.add_exception_handler(PoolTimeoutError, _on_database_unavailable)
