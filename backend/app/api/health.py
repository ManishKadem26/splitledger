"""Health probes for Docker, load balancers and humans."""

import logging
from typing import Literal

from fastapi import APIRouter, Response, status
from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from app.db.session import SessionDep

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/health", tags=["health"])


class Health(BaseModel):
    status: Literal["ok", "unavailable"]


@router.get("/live")
def live() -> Health:
    """Is the process running? Deliberately does not touch the database."""
    return Health(status="ok")


@router.get("/ready", responses={503: {"model": Health}})
def ready(session: SessionDep, response: Response) -> Health:
    """Can this instance serve traffic? Requires a working database."""
    try:
        session.execute(text("SELECT 1"))
    except SQLAlchemyError:
        # Details go to the log, not to the caller: they include host names.
        logger.exception("Readiness check failed")
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
        return Health(status="unavailable")
    return Health(status="ok")
