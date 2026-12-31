"""Audit log endpoint.

Read-only view of the append-only audit trail. Because records can carry the
before/after of case data, reading is limited to coordinators and admins.
"""

from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.security import Principal, Role, require_roles
from app.schemas.audit import AuditEventOut, AuditListResponse
from app.services.audit import list_audit_events

router = APIRouter(prefix="/audit", tags=["audit"])


@router.get("", response_model=AuditListResponse)
def list_audit(
    db: Annotated[Session, Depends(get_db)],
    principal: Annotated[Principal, Depends(require_roles(Role.COORDINATOR, Role.ADMIN))],
    entity_type: Annotated[str | None, Query()] = None,
    action: Annotated[str | None, Query()] = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> AuditListResponse:
    """Return a page of audit events, newest first, optionally filtered."""
    events, total = list_audit_events(
        db, entity_type=entity_type, action=action, limit=limit, offset=offset
    )
    return AuditListResponse(
        events=[AuditEventOut.model_validate(event) for event in events],
        total=total,
        limit=limit,
        offset=offset,
    )
