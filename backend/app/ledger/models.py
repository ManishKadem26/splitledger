"""Double-entry ledger tables.

Sign convention: money moving into an account is positive, out of it negative.
- wallet: a positive balance is money the user holds
- member: a positive balance means the group owes this member, negative means they owe
- external: the outside world, where wallet top-ups come from

Some rules live in triggers, which are defined in migration 0002:
- an entry's postings must sum to zero, checked at commit
- a committed entry cannot gain postings
- ledger rows cannot be updated, deleted or truncated
"""

import enum
from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    Enum,
    ForeignKey,
    Identity,
    Index,
    String,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class AccountKind(enum.StrEnum):
    WALLET = "wallet"
    MEMBER = "member"
    EXTERNAL = "external"


class EntryKind(enum.StrEnum):
    TOP_UP = "top_up"
    TRANSFER = "transfer"
    EXPENSE = "expense"
    SETTLEMENT = "settlement"
    REVERSAL = "reversal"


def _enum(cls: type[enum.StrEnum], name: str) -> Enum:
    """Store the value as text plus a CHECK: easier to extend than a Postgres enum."""
    return Enum(
        cls,
        name=name,
        native_enum=False,
        create_constraint=True,
        length=20,
        values_callable=lambda members: [member.value for member in members],
    )


class Account(Base):
    __tablename__ = "accounts"
    __table_args__ = (
        CheckConstraint("allow_negative OR balance >= 0", name="no_overdraft"),
        CheckConstraint(
            "(kind = 'wallet' AND user_id IS NOT NULL AND group_id IS NULL)"
            " OR (kind = 'member' AND user_id IS NOT NULL AND group_id IS NOT NULL)"
            " OR (kind = 'external' AND user_id IS NULL AND group_id IS NULL)",
            name="owner_matches_kind",
        ),
        UniqueConstraint("group_id", "user_id"),
        # NULLs are distinct in the constraint above, so wallets need their own.
        Index("uq_accounts_wallet", "user_id", unique=True, postgresql_where=text("kind='wallet'")),
        Index(
            "uq_accounts_external", "kind", unique=True, postgresql_where=text("kind='external'")
        ),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    kind: Mapped[AccountKind] = mapped_column(_enum(AccountKind, "kind"))
    user_id: Mapped[UUID | None] = mapped_column(ForeignKey("users.id"))
    group_id: Mapped[UUID | None] = mapped_column(ForeignKey("groups.id"))
    allow_negative: Mapped[bool]
    # Paise. A cached sum of this account's postings, kept in step by post_entry()
    # and verified by the reconciliation job.
    balance: Mapped[int] = mapped_column(BigInteger, default=0, server_default="0")
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())


class JournalEntry(Base):
    __tablename__ = "journal_entries"
    __table_args__ = (Index("ix_journal_entries_group_id_seq", "group_id", "seq"),)

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    # Gives history a stable order; two entries can share a timestamp.
    seq: Mapped[int] = mapped_column(BigInteger, Identity(always=True), unique=True)
    kind: Mapped[EntryKind] = mapped_column(_enum(EntryKind, "kind"))
    group_id: Mapped[UUID | None] = mapped_column(ForeignKey("groups.id"))
    description: Mapped[str] = mapped_column(String(200))
    created_by: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())
    # Unique, so an entry can be reversed at most once even under a race.
    reverses_entry_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("journal_entries.id"), unique=True
    )
    # The transaction that wrote the entry. A trigger only accepts postings from it.
    txid: Mapped[int] = mapped_column(BigInteger, server_default=text("txid_current()"))


class Posting(Base):
    __tablename__ = "postings"
    __table_args__ = (
        CheckConstraint("amount <> 0", name="amount_not_zero"),
        Index("ix_postings_account_id_id", "account_id", "id"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    entry_id: Mapped[UUID] = mapped_column(ForeignKey("journal_entries.id"), index=True)
    account_id: Mapped[UUID] = mapped_column(ForeignKey("accounts.id"))
    amount: Mapped[int] = mapped_column(BigInteger)  # paise
