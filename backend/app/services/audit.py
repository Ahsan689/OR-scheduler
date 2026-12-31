"""Read access to the append-only audit log.

The log is written by the services that change data (import, training, the
proposal accept/edit/reject flow). This module only reads it back, newest first,
with optional filters and paging for the audit view.
"""

from __future__ import annotations

from collections.abc import Sequence

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import AuditEvent


def list_audit_events(
    session: Session,
    *,
    entity_type: str | None = None,
    action: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> tuple[Sequence[AuditEvent], int]:
    """Return a page of audit events (newest first) and the total match count.

    ``entity_type`` and ``action`` are exact-match filters; the total counts all
    rows matching the filters, independent of ``limit``/``offset``.
    """
    count_stmt = select(func.count()).select_from(AuditEvent)
    page_stmt = select(AuditEvent).order_by(AuditEvent.id.desc())

    if entity_type is not None:
        count_stmt = count_stmt.where(AuditEvent.entity_type == entity_type)
        page_stmt = page_stmt.where(AuditEvent.entity_type == entity_type)
    if action is not None:
        count_stmt = count_stmt.where(AuditEvent.action == action)
        page_stmt = page_stmt.where(AuditEvent.action == action)

    total = session.scalar(count_stmt) or 0
    events = session.scalars(page_stmt.limit(limit).offset(offset)).all()
    return events, total
