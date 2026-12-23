"""Reconciliation must notice damage, so these tests cause some and then roll it back."""

from collections.abc import Iterator
from uuid import UUID

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.ops import reconcile
from tests.helpers import register


@pytest.fixture
def damaged(client: TestClient, session: Session) -> Iterator[tuple[Session, UUID]]:
    """A session with triggers off, and one entry to damage."""
    entry = register(client).post("/wallet/top-ups", {"amount_paise": 100})
    session.execute(text("SET LOCAL session_replication_role = replica"))
    yield session, UUID(entry["entry_id"])
    session.rollback()


def test_healthy_ledger_passes_and_is_reported(client: TestClient) -> None:
    register(client).post("/wallet/top-ups", {"amount_paise": 100})

    report = reconcile.run_once()

    assert report.ok
    assert report.entries_checked > 0
    assert reconcile.MISMATCHES.labels("drifted_accounts")._value.get() == 0
    assert reconcile.LAST_SUCCESS._value.get() > 0


def test_detects_a_changed_posting(damaged: tuple[Session, UUID]) -> None:
    session, entry = damaged
    session.execute(
        text("UPDATE postings SET amount = 101 WHERE entry_id = :e AND amount > 0"), {"e": entry}
    )
    report = reconcile.check_ledger(session)

    assert report.unbalanced_entries == [entry]
    assert len(report.drifted_accounts) == 1


def test_detects_a_changed_balance(damaged: tuple[Session, UUID]) -> None:
    session, entry = damaged
    session.execute(
        text(
            "UPDATE accounts SET balance = balance + 1 WHERE id ="
            " (SELECT account_id FROM postings WHERE entry_id = :e AND amount > 0)"
        ),
        {"e": entry},
    )
    report = reconcile.check_ledger(session)

    assert report.unbalanced_entries == []
    assert len(report.drifted_accounts) == 1


def test_detects_missing_postings(damaged: tuple[Session, UUID]) -> None:
    session, entry = damaged
    session.execute(text("DELETE FROM postings WHERE entry_id = :e"), {"e": entry})

    assert reconcile.check_ledger(session).unbalanced_entries == [entry]


def test_old_idempotency_keys_are_deleted(client: TestClient, session: Session) -> None:
    asha = register(client)
    asha.post("/wallet/top-ups", {"amount_paise": 1}, key="old-key-1")
    asha.post("/wallet/top-ups", {"amount_paise": 1}, key="new-key-1")
    session.execute(
        text(
            "UPDATE idempotency_keys SET created_at = now() - interval '31 days'"
            " WHERE user_id = :u AND key = 'old-key-1'"
        ),
        {"u": asha.id},
    )
    session.commit()

    reconcile.delete_old_idempotency_keys()

    left = session.scalars(
        text("SELECT key FROM idempotency_keys WHERE user_id = :u"), {"u": asha.id}
    )
    assert list(left) == ["new-key-1"]
