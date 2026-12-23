"""The only code that writes to the ledger.

Every money movement goes through post_entry(). None of these functions commit:
the caller owns the transaction, so the entry, the balances, the audit record
and the idempotency record are saved together or not at all.
"""

from collections import defaultdict
from collections.abc import Collection, Sequence
from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.problems import AlreadyReversedError, ConflictError, InsufficientFundsError
from app.ledger.models import Account, AccountKind, EntryKind, JournalEntry, Posting


@dataclass(frozen=True, slots=True)
class Leg:
    """One side of an entry. Positive paise go into the account, negative come out."""

    account_id: UUID
    amount: int


class UnbalancedEntryError(Exception):
    """A bug in our code, never the caller's fault, so it surfaces as a 500."""


def lock_accounts(session: Session, account_ids: Collection[UUID]) -> dict[UUID, Account]:
    """Lock account rows until the transaction ends, and return their fresh state.

    Locks are always taken in ID order. If one transfer locked A then B while
    another locked B then A, each could end up waiting for the other forever.

    An operation that inspects balances before posting must lock every account it
    will touch in a single call, or that ordering is lost.
    """
    ids = set(account_ids)
    accounts = session.scalars(
        select(Account)
        .where(Account.id.in_(ids))
        .order_by(Account.id)
        .with_for_update()
        # Overwrite anything this session read before it held the lock.
        .execution_options(populate_existing=True)
    ).all()
    if len(accounts) != len(ids):
        raise LookupError(f"Unknown accounts: {ids - {a.id for a in accounts}}")
    return {account.id: account for account in accounts}


def post_entry(
    session: Session,
    *,
    kind: EntryKind,
    legs: Sequence[Leg],
    created_by: UUID,
    description: str,
    group_id: UUID | None = None,
    reverses_entry_id: UUID | None = None,
) -> JournalEntry:
    """Append a balanced entry and update the stored balances to match."""
    if len(legs) < 2 or any(leg.amount == 0 for leg in legs):
        raise UnbalancedEntryError("An entry needs at least two non-zero legs")
    if (total := sum(leg.amount for leg in legs)) != 0:
        raise UnbalancedEntryError(f"Legs sum to {total} paise, not zero")

    # An account can appear in several legs: whoever pays also has a share.
    changes: defaultdict[UUID, int] = defaultdict(int)
    for leg in legs:
        changes[leg.account_id] += leg.amount

    accounts = lock_accounts(session, changes.keys())
    for account_id, change in changes.items():
        account = accounts[account_id]
        if account.balance + change < 0 and not account.allow_negative:
            # The table has the same rule as a CHECK; this gives a clearer error.
            raise InsufficientFundsError("The wallet does not hold enough money for this.")
        account.balance += change

    entry = JournalEntry(
        kind=kind,
        group_id=group_id,
        description=description,
        created_by=created_by,
        reverses_entry_id=reverses_entry_id,
    )
    session.add(entry)
    session.flush()  # assigns entry.seq and entry.created_at
    session.add_all(
        Posting(entry_id=entry.id, account_id=leg.account_id, amount=leg.amount) for leg in legs
    )
    session.flush()
    return entry


def reverse_entry(session: Session, entry: JournalEntry, *, created_by: UUID) -> JournalEntry:
    """Undo an entry by posting its mirror image. The original stays in the history."""
    if entry.kind is EntryKind.REVERSAL:
        raise ConflictError("A reversal cannot itself be reversed. Record the entry again instead.")

    postings = session.scalars(select(Posting).where(Posting.entry_id == entry.id)).all()
    # Taking the locks first makes a second reversal wait here, so that the check
    # below sees the first one. The unique constraint is the backstop.
    lock_accounts(session, {posting.account_id for posting in postings})
    if session.scalar(select(JournalEntry.id).where(JournalEntry.reverses_entry_id == entry.id)):
        raise AlreadyReversedError("This entry has already been reversed.")

    return post_entry(
        session,
        kind=EntryKind.REVERSAL,
        legs=[Leg(posting.account_id, -posting.amount) for posting in postings],
        created_by=created_by,
        description=entry.description,
        group_id=entry.group_id,
        reverses_entry_id=entry.id,
    )


def get_wallet(session: Session, user_id: UUID) -> Account | None:
    return session.scalar(
        select(Account).where(Account.kind == AccountKind.WALLET, Account.user_id == user_id)
    )


def get_external_account(session: Session) -> Account:
    """The single outside-world account, created by migration 0002."""
    return session.scalars(select(Account).where(Account.kind == AccountKind.EXTERNAL)).one()
