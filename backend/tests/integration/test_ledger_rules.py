"""The database itself must refuse a bad ledger write, even one that skips our code."""

from uuid import UUID, uuid4

import pytest
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.ledger.models import Account, AccountKind, EntryKind, JournalEntry, Posting
from app.ledger.service import Leg, UnbalancedEntryError, get_external_account, post_entry
from app.models import Base
from tests.helpers import Person, register


@pytest.fixture
def person(client: object) -> Person:
    return register(client)  # type: ignore[arg-type]


def wallet_id(session: Session, person: Person) -> UUID:
    return session.scalars(
        select(Account.id).where(
            Account.user_id == UUID(person.id), Account.kind == AccountKind.WALLET
        )
    ).one()


def raw_entry(session: Session, person: Person, *amounts: int) -> UUID:
    """Write rows directly, as a careless script would."""
    entry = JournalEntry(
        kind=EntryKind.TOP_UP, description="raw", created_by=UUID(person.id), id=uuid4()
    )
    session.add(entry)
    session.flush()
    wallet = wallet_id(session, person)
    session.add_all(Posting(entry_id=entry.id, account_id=wallet, amount=a) for a in amounts)
    session.flush()
    return entry.id


def test_service_refuses_unbalanced_legs(session: Session) -> None:
    with pytest.raises(UnbalancedEntryError):
        post_entry(
            session,
            kind=EntryKind.TRANSFER,
            legs=[Leg(uuid4(), 100), Leg(uuid4(), -99)],
            created_by=uuid4(),
            description="x",
        )


@pytest.mark.parametrize("amounts", [(100, -99), (100,), ()])
def test_database_refuses_unbalanced_entries(
    session: Session, person: Person, amounts: tuple[int, ...]
) -> None:
    raw_entry(session, person, *amounts)  # allowed for now: the check is deferred
    with pytest.raises(IntegrityError, match="not balanced"):
        session.commit()


def test_committed_entries_are_sealed(session: Session, person: Person) -> None:
    entry_id = raw_entry(session, person, 100, -100)
    session.commit()

    wallet = wallet_id(session, person)
    session.add_all(Posting(entry_id=entry_id, account_id=wallet, amount=a) for a in (5, -5))
    with pytest.raises(IntegrityError, match="already committed"):
        session.flush()


@pytest.mark.parametrize("table", ["journal_entries", "postings", "expenses", "audit_log"])
@pytest.mark.parametrize("statement", ["DELETE FROM {}", "TRUNCATE {} CASCADE"])
def test_history_cannot_be_deleted(session: Session, table: str, statement: str) -> None:
    with pytest.raises(IntegrityError, match="append-only"):
        session.execute(text(statement.format(table)))


def test_history_cannot_be_edited(session: Session) -> None:
    with pytest.raises(IntegrityError, match="append-only"):
        session.execute(text("UPDATE postings SET amount = amount * 2"))


def test_database_refuses_a_wallet_overdraft(session: Session, person: Person) -> None:
    with pytest.raises(IntegrityError, match="no_overdraft"):
        session.execute(
            text("UPDATE accounts SET balance = -1 WHERE id = :id"),
            {"id": wallet_id(session, person)},
        )


def test_failed_entry_leaves_nothing_behind(session: Session, person: Person) -> None:
    wallet = wallet_id(session, person)
    external = get_external_account(session).id
    post_entry(
        session,
        kind=EntryKind.TOP_UP,
        legs=[Leg(external, -100), Leg(wallet, 100)],
        created_by=UUID(person.id),
        description="x",
    )
    session.rollback()

    assert person.wallet == 0
    assert person.get("/wallet/history")["items"] == []


def test_models_and_migrations_agree(session: Session) -> None:
    context = MigrationContext.configure(session.connection())
    assert compare_metadata(context, Base.metadata) == []
