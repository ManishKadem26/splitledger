"""Tables that make operations safe and traceable."""

from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import BigInteger, ForeignKey, Identity, Index, String, func
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class IdempotencyRecord(Base):
    __tablename__ = "idempotency_keys"

    # Scoped to the user, so nobody can collide with or read another user's result.
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"), primary_key=True)
    key: Mapped[str] = mapped_column(String(128), primary_key=True)
    request_hash: Mapped[str] = mapped_column(String(64))
    # Filled in before commit, so other transactions never see it empty.
    response: Mapped[dict[str, Any] | None]
    created_at: Mapped[datetime] = mapped_column(server_default=func.now(), index=True)


class AuditRecord(Base):
    """Who did what, when, and through which request. Append-only, by trigger."""

    __tablename__ = "audit_log"
    __table_args__ = (Index("ix_audit_log_group_id_id", "group_id", "id"),)

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    at: Mapped[datetime] = mapped_column(server_default=func.now())
    actor_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    action: Mapped[str] = mapped_column(String(40))
    entry_id: Mapped[UUID] = mapped_column(ForeignKey("journal_entries.id"))
    group_id: Mapped[UUID | None] = mapped_column(ForeignKey("groups.id"))
    request_id: Mapped[str] = mapped_column(String(64))
    details: Mapped[dict[str, Any]]


class ReconciliationRun(Base):
    __tablename__ = "reconciliation_runs"

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    finished_at: Mapped[datetime] = mapped_column(server_default=func.clock_timestamp())
    entries_checked: Mapped[int] = mapped_column(BigInteger)
    accounts_checked: Mapped[int] = mapped_column(BigInteger)
    unbalanced_entries: Mapped[int] = mapped_column(BigInteger)
    drifted_accounts: Mapped[int] = mapped_column(BigInteger)
    details: Mapped[dict[str, Any]]
