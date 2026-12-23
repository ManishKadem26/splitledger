"""Group expenses and settlements, expressed as ledger entries.

Like the ledger service, nothing here commits.
"""

import secrets
from collections.abc import Collection
from typing import Literal
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.core.problems import (
    ForbiddenError,
    NotFoundError,
    ProblemError,
    SettlementExceedsDebtError,
)
from app.ledger.models import Account, AccountKind, EntryKind, JournalEntry, Posting
from app.ledger.service import Leg, lock_accounts, post_entry, reverse_entry
from app.sharing.models import Expense, Group, GroupMember, SplitType


def create_group(session: Session, name: str, creator: UUID) -> Group:
    group = Group(name=name, created_by=creator, invite_code=secrets.token_urlsafe(9))
    session.add(group)
    session.flush()
    _add_member(session, group.id, creator)
    return group


def join_group(session: Session, invite_code: str, user_id: UUID) -> Group:
    group = session.scalar(select(Group).where(Group.invite_code == invite_code))
    if group is None:
        raise NotFoundError("No group has this invite code.")
    _add_member(session, group.id, user_id)
    return group


def _add_member(session: Session, group_id: UUID, user_id: UUID) -> None:
    """Joining twice is harmless, even at the same moment."""
    added = session.scalar(
        insert(GroupMember)
        .values(group_id=group_id, user_id=user_id)
        .on_conflict_do_nothing()
        .returning(GroupMember.user_id)
    )
    if added is not None:
        # Owing money is a negative balance, so member accounts must allow it.
        session.add(
            Account(
                kind=AccountKind.MEMBER, group_id=group_id, user_id=user_id, allow_negative=True
            )
        )
        session.flush()


def require_membership(session: Session, group_id: UUID, user_id: UUID) -> None:
    """Outsiders get the same answer as for a group that does not exist."""
    if session.get(GroupMember, (group_id, user_id)) is None:
        raise NotFoundError("No such group.")


def _member_accounts(
    session: Session, group_id: UUID, user_ids: Collection[UUID]
) -> dict[UUID, UUID]:
    """Map user ID to account ID, checking that everyone is in the group."""
    rows = session.execute(
        select(Account.user_id, Account.id).where(
            Account.group_id == group_id, Account.user_id.in_(user_ids)
        )
    )
    accounts = {user_id: account_id for user_id, account_id in rows if user_id is not None}
    if accounts.keys() != set(user_ids):
        raise ProblemError("Everyone involved must be a member of the group.")
    return accounts


def add_expense(
    session: Session,
    *,
    group_id: UUID,
    actor: UUID,
    paid_by: UUID,
    description: str,
    total: int,
    split_type: SplitType,
    shares: dict[UUID, int],
) -> JournalEntry:
    """Credit the payer with the full amount and debit everyone their share."""
    require_membership(session, group_id, actor)
    accounts = _member_accounts(session, group_id, {paid_by, *shares})
    # Splitting 1 paisa between 3 people leaves two with nothing to post.
    legs = [Leg(accounts[user], -share) for user, share in shares.items() if share != 0]
    entry = post_entry(
        session,
        kind=EntryKind.EXPENSE,
        legs=[Leg(accounts[paid_by], total), *legs],
        created_by=actor,
        description=description,
        group_id=group_id,
    )
    session.add(Expense(entry_id=entry.id, paid_by=paid_by, total=total, split_type=split_type))
    session.flush()
    return entry


def settle_up(
    session: Session,
    *,
    group_id: UUID,
    actor: UUID,
    from_user: UUID,
    to_user: UUID,
    amount: int,
    method: Literal["outside", "wallet"],
) -> JournalEntry:
    """Record that one member paid another, optionally moving wallet money too."""
    require_membership(session, group_id, actor)
    if from_user == to_user:
        raise ProblemError("A settlement needs two different people.")
    if actor not in (from_user, to_user):
        raise ForbiddenError("Only the payer or the receiver can record this payment.")
    if method == "wallet" and actor != from_user:
        raise ForbiddenError("You can only pay from your own wallet.")

    members = _member_accounts(session, group_id, {from_user, to_user})
    legs = [Leg(members[from_user], amount), Leg(members[to_user], -amount)]
    if method == "wallet":
        rows = session.execute(
            select(Account.user_id, Account.id).where(
                Account.kind == AccountKind.WALLET, Account.user_id.in_([from_user, to_user])
            )
        )
        wallets = {user_id: account_id for user_id, account_id in rows}
        legs += [Leg(wallets[from_user], -amount), Leg(wallets[to_user], amount)]

    # Check the debt only once everything is locked. Otherwise two phones settling
    # the same debt at once would both see it as unpaid.
    locked = lock_accounts(session, [leg.account_id for leg in legs])
    payable = min(-locked[members[from_user]].balance, locked[members[to_user]].balance)
    if amount > payable:
        raise SettlementExceedsDebtError(
            "This is more than the payer owes or the receiver is owed. Refresh the balances."
        )

    return post_entry(
        session,
        kind=EntryKind.SETTLEMENT,
        legs=legs,
        created_by=actor,
        description="Paid from wallet" if method == "wallet" else "Paid outside the app",
        group_id=group_id,
    )


def who_can_reverse(session: Session, entries: Collection[JournalEntry]) -> dict[UUID, UUID]:
    """Map entry ID to the user who may reverse it.

    Normally that is whoever recorded it. For a wallet payment it is the receiver:
    otherwise a payer could take the money back out of someone else's wallet.
    """
    receivers = session.execute(
        select(Posting.entry_id, Account.user_id)
        .join(Account, Account.id == Posting.account_id)
        .where(
            Posting.entry_id.in_([entry.id for entry in entries]),
            Account.kind == AccountKind.WALLET,
            Posting.amount > 0,
        )
    )
    allowed = {entry.id: entry.created_by for entry in entries}
    allowed.update({entry_id: user_id for entry_id, user_id in receivers if user_id is not None})
    return allowed


def reverse_group_entry(
    session: Session, *, group_id: UUID, entry_id: UUID, actor: UUID
) -> JournalEntry:
    require_membership(session, group_id, actor)
    entry = session.get(JournalEntry, entry_id)
    if entry is None or entry.group_id != group_id:
        raise NotFoundError("No such entry in this group.")
    if who_can_reverse(session, [entry])[entry.id] != actor:
        raise ForbiddenError(
            "Only the person who recorded an entry can reverse it. "
            "A wallet payment can only be returned by whoever received it."
        )
    return reverse_entry(session, entry, created_by=actor)
