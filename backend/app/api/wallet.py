"""Demo wallet. The money in it is pretend; see "Demo wallet" in the README."""

from typing import Annotated

from fastapi import APIRouter, Query, Response, status
from sqlalchemy import select

from app.api.schemas import TopUpIn, TransferIn, WalletHistory, WalletLine, WalletOut
from app.auth.dependencies import CurrentUserId
from app.core.config import get_settings
from app.core.problems import ForbiddenError, NotFoundError, ProblemError
from app.db.session import SessionDep
from app.ledger.models import Account, EntryKind, JournalEntry, Posting
from app.ledger.service import Leg, get_external_account, get_wallet, post_entry
from app.ops.money import EntryReceipt, MoneyDep

router = APIRouter(tags=["wallet"])


def _wallet_or_404(session: SessionDep, user_id: CurrentUserId) -> Account:
    wallet = get_wallet(session, user_id)
    if wallet is None:
        raise NotFoundError("This user does not exist.")
    return wallet


@router.get("/wallet")
def read_wallet(user_id: CurrentUserId, session: SessionDep) -> WalletOut:
    return WalletOut(balance_paise=_wallet_or_404(session, user_id).balance)


@router.get("/wallet/history")
def read_wallet_history(
    user_id: CurrentUserId,
    session: SessionDep,
    cursor: Annotated[int | None, Query(description="next_cursor from the last page")] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
) -> WalletHistory:
    wallet = _wallet_or_404(session, user_id)
    query = (
        select(Posting, JournalEntry)
        .join(JournalEntry, JournalEntry.id == Posting.entry_id)
        .where(Posting.account_id == wallet.id)
        .order_by(Posting.id.desc())
        .limit(limit + 1)  # one extra row tells us whether there is another page
    )
    if cursor is not None:
        query = query.where(Posting.id < cursor)
    rows = session.execute(query).all()
    items = [
        WalletLine(
            id=posting.id,
            entry_id=entry.id,
            kind=entry.kind,
            description=entry.description,
            amount_paise=posting.amount,
            created_at=entry.created_at,
        )
        for posting, entry in rows[:limit]
    ]
    return WalletHistory(items=items, next_cursor=items[-1].id if len(rows) > limit else None)


@router.post("/wallet/top-ups", status_code=status.HTTP_201_CREATED, response_model=EntryReceipt)
def top_up(body: TopUpIn, money: MoneyDep) -> Response:
    """Add pretend money. Refused unless DEMO_WALLET_ENABLED is on."""
    if not get_settings().demo_wallet_enabled:
        raise ForbiddenError("The demo wallet is switched off on this server.")

    def action() -> JournalEntry:
        return post_entry(
            money.session,
            kind=EntryKind.TOP_UP,
            legs=[
                Leg(get_external_account(money.session).id, -body.amount_paise),
                Leg(_wallet_or_404(money.session, money.user_id).id, body.amount_paise),
            ],
            created_by=money.user_id,
            description="Demo top-up",
        )

    return money.run("top_up", body, action)


@router.post("/transfers", status_code=status.HTTP_201_CREATED, response_model=EntryReceipt)
def transfer(body: TransferIn, money: MoneyDep) -> Response:
    """Move money from your wallet to someone else's."""

    def action() -> JournalEntry:
        if body.to_user_id == money.user_id:
            raise ProblemError("You cannot transfer money to yourself.")
        return post_entry(
            money.session,
            kind=EntryKind.TRANSFER,
            legs=[
                Leg(_wallet_or_404(money.session, money.user_id).id, -body.amount_paise),
                Leg(_wallet_or_404(money.session, body.to_user_id).id, body.amount_paise),
            ],
            created_by=money.user_id,
            description=body.description,
        )

    return money.run("transfer", body, action)
