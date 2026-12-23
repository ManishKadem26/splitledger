"""Works out who is calling."""

from typing import Annotated
from uuid import UUID

from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.core.problems import UnauthorizedError
from app.core.security import read_access_token

_bearer = HTTPBearer(auto_error=False, description="The access_token from /auth/login")


async def current_user_id(
    request: Request,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
) -> UUID:
    """Trust the signed token without a database lookup (see get_session for why)."""
    if credentials is None:
        raise UnauthorizedError("Send an access token in the Authorization header.")
    user_id = read_access_token(credentials.credentials)
    request.state.user_id = user_id  # for the access log
    return user_id


CurrentUserId = Annotated[UUID, Depends(current_user_id)]
