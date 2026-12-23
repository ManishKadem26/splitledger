"""Request and response bodies. All amounts are whole paise."""

from datetime import datetime
from decimal import Decimal
from typing import Annotated, Any, Literal, Self
from uuid import UUID

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    EmailStr,
    Field,
    StringConstraints,
    model_validator,
)

from app.ledger.models import EntryKind
from app.sharing.models import SplitType

MAX_PAISE = 1_000_000_000  # one crore rupees; far below what BIGINT and JavaScript can hold

# strict: refuse "100" and 100.0 instead of quietly converting them.
Paise = Annotated[int, Field(strict=True, gt=0, le=MAX_PAISE, examples=[10_000])]
Text80 = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]
Text200 = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
Email = Annotated[EmailStr, AfterValidator(str.lower)]


class In(BaseModel):
    """Request bodies refuse unknown fields, so a typo is an error and not ignored."""

    model_config = ConfigDict(extra="forbid")


# --- Users ---


class RegisterIn(In):
    email: Email
    name: Text80
    password: Annotated[str, Field(min_length=10, max_length=128)]


class LoginIn(In):
    email: Email
    password: Annotated[str, Field(max_length=128)]


class TokenOut(BaseModel):
    access_token: str
    token_type: Literal["bearer"] = "bearer"  # noqa: S105


class MeOut(BaseModel):
    id: UUID
    email: str
    name: str
    demo_wallet_enabled: bool


# --- Wallet ---


class TopUpIn(In):
    amount_paise: Paise


class TransferIn(In):
    to_user_id: UUID
    amount_paise: Paise
    description: Text200 = "Transfer"


class WalletOut(BaseModel):
    balance_paise: int


class WalletLine(BaseModel):
    id: int
    entry_id: UUID
    kind: EntryKind
    description: str
    amount_paise: int
    created_at: datetime


class WalletHistory(BaseModel):
    items: list[WalletLine]
    next_cursor: int | None


# --- Groups ---


class GroupIn(In):
    name: Text80


class JoinIn(In):
    invite_code: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=32)
    ]


class GroupSummary(BaseModel):
    id: UUID
    name: str
    member_count: int
    my_balance_paise: int


class MemberOut(BaseModel):
    user_id: UUID
    name: str
    balance_paise: int = Field(description="Positive: is owed money. Negative: owes money.")


class PaymentOut(BaseModel):
    from_user_id: UUID
    to_user_id: UUID
    amount_paise: int


class GroupOut(BaseModel):
    id: UUID
    name: str
    invite_code: str
    members: list[MemberOut]
    suggested_payments: list[PaymentOut]


# --- Expenses and settlements ---

Percentage = Annotated[Decimal, Field(gt=0, le=100, decimal_places=2, examples=["33.33"])]


class ShareIn(In):
    user_id: UUID
    amount_paise: Paise | None = None
    percentage: Percentage | None = None


class ExpenseIn(In):
    description: Text200
    amount_paise: Paise
    paid_by: UUID
    split_type: SplitType
    shares: Annotated[list[ShareIn], Field(min_length=1, max_length=100)]

    @model_validator(mode="after")
    def shares_match_split_type(self) -> Self:
        if len({share.user_id for share in self.shares}) != len(self.shares):
            raise ValueError("each person can appear only once in shares")
        for share in self.shares:
            if (share.amount_paise is not None) != (self.split_type is SplitType.EXACT):
                raise ValueError("amount_paise is required for exact splits, and only for them")
            if (share.percentage is not None) != (self.split_type is SplitType.PERCENTAGE):
                raise ValueError("percentage is required for percentage splits, and only for them")
        return self


class SettlementIn(In):
    from_user_id: UUID
    to_user_id: UUID
    amount_paise: Paise
    method: Literal["outside", "wallet"] = Field(
        default="outside",
        description="outside: record a UPI or cash payment already made. wallet: pay now.",
    )


class EntryLine(BaseModel):
    user_id: UUID
    amount_paise: int


class EntryOut(BaseModel):
    seq: int
    id: UUID
    kind: EntryKind
    description: str
    created_by: UUID
    created_at: datetime
    total_paise: int
    paid_by: UUID | None
    split_type: SplitType | None
    lines: list[EntryLine]
    reverses_entry_id: UUID | None
    reversed_by_entry_id: UUID | None
    can_reverse: bool = Field(description="Whether you may reverse this entry now.")


class EntryPage(BaseModel):
    items: list[EntryOut]
    next_cursor: int | None


class AuditOut(BaseModel):
    id: int
    at: datetime
    actor_id: UUID
    actor_name: str
    action: str
    entry_id: UUID
    request_id: str
    details: dict[str, Any]


class AuditPage(BaseModel):
    items: list[AuditOut]
    next_cursor: int | None
