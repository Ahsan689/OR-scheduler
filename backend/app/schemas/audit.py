"""Schemas for the audit log."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict


class AuditEventOut(BaseModel):
    """One append-only audit record, as returned to clients."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    actor: str
    action: str
    entity_type: str
    entity_id: int | None
    before: dict[str, Any] | None
    after: dict[str, Any] | None
    source: str
    created_at: datetime


class AuditListResponse(BaseModel):
    """A page of audit events, newest first, with the total for paging."""

    events: list[AuditEventOut]
    total: int
    limit: int
    offset: int
