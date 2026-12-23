"""Runs a money operation: exactly once per Idempotency-Key, audited and counted.

Every money-moving endpoint goes through MoneyOperation.run(), so none of them can
forget a step.

How idempotency works. The key is inserted in the same transaction as the ledger
entry, and (user_id, key) is the primary key. If the same request arrives twice at
once, the second INSERT blocks inside Postgres until the first transaction ends:
- if the first committed, the second finds the stored response and returns it
- if the first rolled back, no key was saved, and the second does the work
There is no "in progress" state to clean up after a crash. A failed operation does
not use up its key, which is safe because it did not post anything.
"""

import hashlib
import json
import logging
from collections.abc import Callable
from datetime import datetime
from typing import Annotated, Any, Literal
from uuid import UUID

from fastapi import Depends, Header, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from sqlalchemy import update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import SQLAlchemyError

from app.auth.dependencies import CurrentUserId
from app.core.context import request_id_var
from app.core.problems import IdempotencyKeyReusedError, ProblemError
from app.db.session import SessionDep
from app.ledger.models import EntryKind, JournalEntry
from app.ops.metrics import MONEY_OPERATIONS
from app.ops.models import AuditRecord, IdempotencyRecord

logger = logging.getLogger(__name__)

Operation = Literal["top_up", "transfer", "expense", "settlement", "reversal"]


class EntryReceipt(BaseModel):
    """What every money operation returns."""

    entry_id: UUID
    kind: EntryKind
    description: str
    created_at: datetime


class MoneyOperation:
    def __init__(
        self,
        request: Request,
        session: SessionDep,
        user_id: CurrentUserId,
        idempotency_key: Annotated[
            str,
            Header(
                min_length=8,
                max_length=128,
                pattern=r"^[\x21-\x7e]+$",
                description="Unique per operation, such as a UUID. Resend it when retrying.",
            ),
        ],
    ) -> None:
        self.session = session
        self.user_id = user_id
        self._key = idempotency_key
        self._path = request.url.path

    def run(
        self, operation: Operation, payload: BaseModel | None, action: Callable[[], JournalEntry]
    ) -> JSONResponse:
        outcome = "error"
        try:
            body, replayed = self._run_once(operation, payload, action)
            outcome = "replayed" if replayed else "success"
        except ProblemError as exc:
            outcome = exc.slug
            raise
        except SQLAlchemyError:
            outcome = "database-error"
            raise
        finally:
            MONEY_OPERATIONS.labels(operation, outcome).inc()
            logger.info(
                "money operation",
                extra={
                    "data": {
                        "operation": operation,
                        "outcome": outcome,
                        "user_id": self.user_id,
                    }
                },
            )
        return JSONResponse(
            body, status_code=201, headers={"Idempotent-Replayed": str(replayed).lower()}
        )

    def _run_once(
        self, operation: Operation, payload: BaseModel | None, action: Callable[[], JournalEntry]
    ) -> tuple[dict[str, Any], bool]:
        details = payload.model_dump(mode="json") if payload else {}
        request_hash = _hash_request(self._path, details)

        # Waits here if another transaction is currently using the same key.
        claimed = self.session.scalar(
            insert(IdempotencyRecord)
            .values(user_id=self.user_id, key=self._key, request_hash=request_hash)
            .on_conflict_do_nothing()
            .returning(IdempotencyRecord.key)
        )
        if claimed is None:
            return self._stored_response(request_hash), True

        entry = action()
        body = EntryReceipt(
            entry_id=entry.id,
            kind=entry.kind,
            description=entry.description,
            created_at=entry.created_at,
        ).model_dump(mode="json")

        self.session.add(
            AuditRecord(
                actor_id=self.user_id,
                action=operation,
                entry_id=entry.id,
                group_id=entry.group_id,
                request_id=request_id_var.get(),
                details=details,
            )
        )
        self.session.execute(
            update(IdempotencyRecord)
            .where(IdempotencyRecord.user_id == self.user_id, IdempotencyRecord.key == self._key)
            .values(response=body)
        )
        self.session.commit()
        return body, False

    def _stored_response(self, request_hash: str) -> dict[str, Any]:
        record = self.session.get_one(IdempotencyRecord, (self.user_id, self._key))
        if record.request_hash != request_hash:
            raise IdempotencyKeyReusedError(
                "This Idempotency-Key was already used for a different request. Use a new key."
            )
        if record.response is None:
            raise RuntimeError("A committed idempotency record has no response")
        return record.response


def _hash_request(path: str, details: dict[str, Any]) -> str:
    canonical = json.dumps([path, details], sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode()).hexdigest()


MoneyDep = Annotated[MoneyOperation, Depends()]
