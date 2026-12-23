from datetime import UTC, datetime, timedelta
from uuid import uuid4

import jwt
import pytest

from app.core.config import get_settings
from app.core.problems import UnauthorizedError
from app.core.security import (
    create_access_token,
    hash_password,
    read_access_token,
    verify_password,
)


def sign(claims: dict[str, object], secret: str | None = None) -> str:
    return jwt.encode(claims, secret or get_settings().jwt_secret.get_secret_value(), "HS256")


def test_password_round_trip() -> None:
    stored = hash_password("correct horse")

    assert "correct horse" not in stored
    assert verify_password("correct horse", stored)
    assert not verify_password("wrong horse", stored)
    assert not verify_password("nobody has this password", None)


def test_token_round_trip() -> None:
    user_id = uuid4()
    assert read_access_token(create_access_token(user_id)) == user_id


def test_bad_tokens_are_refused() -> None:
    soon = datetime.now(UTC) + timedelta(minutes=5)
    user = str(uuid4())
    bad = {
        "expired": sign({"sub": user, "exp": datetime.now(UTC) - timedelta(seconds=1)}),
        "no expiry": sign({"sub": user}),
        "other key": sign({"sub": user, "exp": soon}, "x" * 40),
        "unsigned": jwt.encode({"sub": user, "exp": soon}, "", algorithm="none"),
        "not a user": sign({"sub": "admin", "exp": soon}),
        "garbage": "abc",
    }
    for name, token in bad.items():
        with pytest.raises(UnauthorizedError):
            read_access_token(token)
            pytest.fail(f"accepted a token that is {name}")
