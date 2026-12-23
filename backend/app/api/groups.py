from collections import defaultdict
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Query, Response, status
from sqlalchemy import func, select

from app.api.schemas import (
    AuditOut,
    AuditPage,
    EntryLine,
    EntryOut,
    EntryPage,
    ExpenseIn,
    GroupIn,
    GroupOut,
    GroupSummary,
    JoinIn,
    MemberOut,
    PaymentOut,
    SettlementIn,
)
from app.auth.dependencies import CurrentUserId
from app.db.session import SessionDep
from app.ledger.models import Account, EntryKind, JournalEntry, Posting
from app.ops.models import AuditRecord
from app.ops.money import EntryReceipt, MoneyDep
from app.sharing import service, splits
from app.sharing.models import Expense, Group, GroupMember, SplitType, User
from app.sharing.simplify import simplify_debts

router = APIRouter(prefix="/groups", tags=["groups"])

Cursor = Annotated[int | None, Query(description="next_cursor from the last page")]
Limit = Annotated[int, Query(ge=1, le=100)]


def _group_out(session: SessionDep, group: Group) -> GroupOut:
    # One statement, so the balances are a consistent snapshot that sums to zero.
    rows = session.execute(
        select(User.id, User.name, Account.balance)
        .join(Account, Account.user_id == User.id)
        .where(Account.group_id == group.id)
        .order_by(User.name, User.id)
    ).all()
    payments = simplify_debts({user_id: balance for user_id, _, balance in rows})
    return GroupOut(
        id=group.id,
        name=group.name,
        invite_code=group.invite_code,
        members=[
            MemberOut(user_id=user_id, name=name, balance_paise=balance)
            for user_id, name, balance in rows
        ],
        suggested_payments=[
            PaymentOut(from_user_id=p.from_user, to_user_id=p.to_user, amount_paise=p.amount)
            for p in payments
        ],
    )


@router.post("", status_code=status.HTTP_201_CREATED)
def create_group(body: GroupIn, user_id: CurrentUserId, session: SessionDep) -> GroupOut:
    group = service.create_group(session, body.name, user_id)
    session.commit()
    return _group_out(session, group)


@router.post("/join")
def join_group(body: JoinIn, user_id: CurrentUserId, session: SessionDep) -> GroupOut:
    group = service.join_group(session, body.invite_code, user_id)
    session.commit()
    return _group_out(session, group)


@router.get("")
def list_groups(user_id: CurrentUserId, session: SessionDep) -> list[GroupSummary]:
    member_count = (
        select(func.count())
        .where(GroupMember.group_id == Group.id)
        .correlate(Group)
        .scalar_subquery()
    )
    rows = session.execute(
        select(Group.id, Group.name, member_count, Account.balance)
        .join(Account, Account.group_id == Group.id)
        .where(Account.user_id == user_id)
        .order_by(Group.created_at.desc())
    )
    return [
        GroupSummary(id=id_, name=name, member_count=count, my_balance_paise=balance)
        for id_, name, count, balance in rows
    ]


@router.get("/{group_id}")
def read_group(group_id: UUID, user_id: CurrentUserId, session: SessionDep) -> GroupOut:
    service.require_membership(session, group_id, user_id)
    return _group_out(session, session.get_one(Group, group_id))


def _shares(body: ExpenseIn) -> dict[UUID, int]:
    if body.split_type is SplitType.EQUAL:
        return splits.split_equal(body.amount_paise, [share.user_id for share in body.shares])
    if body.split_type is SplitType.EXACT:
        return splits.split_exact(
            body.amount_paise, {share.user_id: share.amount_paise or 0 for share in body.shares}
        )
    return splits.split_percentage(
        body.amount_paise,
        {share.user_id: int((share.percentage or 0) * 100) for share in body.shares},
    )


@router.post(
    "/{group_id}/expenses", status_code=status.HTTP_201_CREATED, response_model=EntryReceipt
)
def add_expense(group_id: UUID, body: ExpenseIn, money: MoneyDep) -> Response:
    return money.run(
        "expense",
        body,
        lambda: service.add_expense(
            money.session,
            group_id=group_id,
            actor=money.user_id,
            paid_by=body.paid_by,
            description=body.description,
            total=body.amount_paise,
            split_type=body.split_type,
            shares=_shares(body),
        ),
    )


@router.post(
    "/{group_id}/settlements", status_code=status.HTTP_201_CREATED, response_model=EntryReceipt
)
def settle_up(group_id: UUID, body: SettlementIn, money: MoneyDep) -> Response:
    return money.run(
        "settlement",
        body,
        lambda: service.settle_up(
            money.session,
            group_id=group_id,
            actor=money.user_id,
            from_user=body.from_user_id,
            to_user=body.to_user_id,
            amount=body.amount_paise,
            method=body.method,
        ),
    )


@router.post(
    "/{group_id}/entries/{entry_id}/reversal",
    status_code=status.HTTP_201_CREATED,
    response_model=EntryReceipt,
)
def reverse_entry(group_id: UUID, entry_id: UUID, money: MoneyDep) -> Response:
    """Undo an expense or settlement you recorded, by posting its mirror image."""
    return money.run(
        "reversal",
        None,
        lambda: service.reverse_group_entry(
            money.session, group_id=group_id, entry_id=entry_id, actor=money.user_id
        ),
    )


@router.get("/{group_id}/entries")
def list_entries(
    group_id: UUID,
    user_id: CurrentUserId,
    session: SessionDep,
    cursor: Cursor = None,
    limit: Limit = 20,
) -> EntryPage:
    """Newest first. Pages use a cursor, so new entries never shift or repeat rows."""
    service.require_membership(session, group_id, user_id)
    reversal = select(JournalEntry).subquery()
    query = (
        select(JournalEntry, Expense, reversal.c.id)
        .outerjoin(Expense, Expense.entry_id == JournalEntry.id)
        .outerjoin(reversal, reversal.c.reverses_entry_id == JournalEntry.id)
        .where(JournalEntry.group_id == group_id)
        .order_by(JournalEntry.seq.desc())
        .limit(limit + 1)
    )
    if cursor is not None:
        query = query.where(JournalEntry.seq < cursor)
    rows = session.execute(query).all()
    page = rows[:limit]

    lines: defaultdict[UUID, list[EntryLine]] = defaultdict(list)
    for entry_id, member_id, amount in session.execute(
        select(Posting.entry_id, Account.user_id, Posting.amount)
        .join(Account, Account.id == Posting.account_id)
        # A wallet settlement also touches wallets, which are not the group's business.
        .where(
            Posting.entry_id.in_([entry.id for entry, _, _ in page]), Account.group_id.is_not(None)
        )
        .order_by(Posting.id)
    ):
        if member_id is not None:
            lines[entry_id].append(EntryLine(user_id=member_id, amount_paise=amount))

    reversible_by = service.who_can_reverse(session, [entry for entry, _, _ in page])
    items = [
        EntryOut(
            seq=entry.seq,
            id=entry.id,
            kind=entry.kind,
            description=entry.description,
            created_by=entry.created_by,
            created_at=entry.created_at,
            total_paise=sum(max(line.amount_paise, 0) for line in lines[entry.id]),
            paid_by=expense.paid_by if expense else None,
            split_type=expense.split_type if expense else None,
            lines=lines[entry.id],
            reverses_entry_id=entry.reverses_entry_id,
            reversed_by_entry_id=reversed_by,
            can_reverse=(
                entry.kind is not EntryKind.REVERSAL
                and reversed_by is None
                and reversible_by[entry.id] == user_id
            ),
        )
        for entry, expense, reversed_by in page
    ]
    return EntryPage(items=items, next_cursor=items[-1].seq if len(rows) > limit else None)


@router.get("/{group_id}/audit")
def read_audit(
    group_id: UUID,
    user_id: CurrentUserId,
    session: SessionDep,
    cursor: Cursor = None,
    limit: Limit = 20,
) -> AuditPage:
    """Who did what, and when, in this group."""
    service.require_membership(session, group_id, user_id)
    query = (
        select(AuditRecord, User.name)
        .join(User, User.id == AuditRecord.actor_id)
        .where(AuditRecord.group_id == group_id)
        .order_by(AuditRecord.id.desc())
        .limit(limit + 1)
    )
    if cursor is not None:
        query = query.where(AuditRecord.id < cursor)
    rows = session.execute(query).all()
    items = [
        AuditOut(
            id=record.id,
            at=record.at,
            actor_id=record.actor_id,
            actor_name=name,
            action=record.action,
            entry_id=record.entry_id,
            request_id=record.request_id,
            details=record.details,
        )
        for record, name in rows[:limit]
    ]
    return AuditPage(items=items, next_cursor=items[-1].id if len(rows) > limit else None)
