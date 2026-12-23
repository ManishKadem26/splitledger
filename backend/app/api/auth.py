from fastapi import APIRouter, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.api.schemas import LoginIn, MeOut, RegisterIn, TokenOut
from app.auth.dependencies import CurrentUserId
from app.core.config import get_settings
from app.core.problems import ConflictError, UnauthorizedError
from app.core.security import create_access_token, hash_password, verify_password
from app.db.session import SessionDep
from app.ledger.models import Account, AccountKind
from app.sharing.models import User

router = APIRouter(tags=["users"])


@router.post("/auth/register", status_code=status.HTTP_201_CREATED)
def register(body: RegisterIn, session: SessionDep) -> TokenOut:
    user = User(email=body.email, name=body.name, password_hash=hash_password(body.password))
    session.add(user)
    try:
        session.flush()
    except IntegrityError as exc:
        raise ConflictError("An account with this email already exists.") from exc
    session.add(Account(kind=AccountKind.WALLET, user_id=user.id, allow_negative=False))
    session.commit()
    return TokenOut(access_token=create_access_token(user.id))


@router.post("/auth/login")
def login(body: LoginIn, session: SessionDep) -> TokenOut:
    user = session.scalar(select(User).where(User.email == body.email))
    session.close()  # hashing is slow: give the connection back first
    if not verify_password(body.password, user.password_hash if user else None) or user is None:
        raise UnauthorizedError("Email or password is incorrect.")
    return TokenOut(access_token=create_access_token(user.id))


@router.get("/me")
def me(user_id: CurrentUserId, session: SessionDep) -> MeOut:
    user = session.get(User, user_id)
    if user is None:
        raise UnauthorizedError("This user no longer exists.")
    return MeOut(
        id=user.id,
        email=user.email,
        name=user.name,
        demo_wallet_enabled=get_settings().demo_wallet_enabled,
    )
