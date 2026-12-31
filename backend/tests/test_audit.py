"""Tests for the audit-log read service and endpoint."""

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.models import AuditEvent
from app.models.enums import AuditSource
from app.services.audit import list_audit_events


def _seed(session: Session) -> None:
    events = [
        AuditEvent(
            actor="importer",
            action="import.cases",
            entity_type="case",
            entity_id=None,
            before=None,
            after={"rows": 240},
            source=AuditSource.IMPORT,
        ),
        AuditEvent(
            actor="system",
            action="predictions.train",
            entity_type="case",
            entity_id=None,
            before=None,
            after={"updated": 240},
            source=AuditSource.SYSTEM,
        ),
        AuditEvent(
            actor="coordinator",
            action="proposal.accept",
            entity_type="proposal",
            entity_id=7,
            before={"status": "pending"},
            after={"status": "accepted"},
            source=AuditSource.OPTIMIZER,
        ),
    ]
    session.add_all(events)
    session.commit()


def test_list_returns_newest_first_with_total(session: Session) -> None:
    _seed(session)
    events, total = list_audit_events(session)

    assert total == 3
    assert len(events) == 3
    # Newest first: the proposal.accept was added last.
    assert events[0].action == "proposal.accept"
    assert events[-1].action == "import.cases"


def test_filter_by_entity_type(session: Session) -> None:
    _seed(session)
    events, total = list_audit_events(session, entity_type="proposal")

    assert total == 1
    assert len(events) == 1
    assert events[0].entity_type == "proposal"


def test_filter_by_action(session: Session) -> None:
    _seed(session)
    events, total = list_audit_events(session, action="predictions.train")

    assert total == 1
    assert events[0].action == "predictions.train"


def test_paging_limits_rows_but_not_total(session: Session) -> None:
    _seed(session)
    first, total = list_audit_events(session, limit=2, offset=0)
    second, _ = list_audit_events(session, limit=2, offset=2)

    assert total == 3
    assert len(first) == 2
    assert len(second) == 1
    # No overlap between the two pages.
    assert {e.id for e in first}.isdisjoint({e.id for e in second})


def test_endpoint_requires_a_role(client: TestClient) -> None:
    assert client.get("/audit").status_code == 422


def test_endpoint_forbids_non_privileged_roles(
    client: TestClient, session: Session
) -> None:
    _seed(session)
    assert client.get("/audit", headers={"X-Role": "nurse"}).status_code == 403
    assert client.get("/audit", headers={"X-Role": "surgeon"}).status_code == 403


def test_endpoint_returns_events_for_coordinator(
    client: TestClient, session: Session
) -> None:
    _seed(session)
    response = client.get(
        "/audit", headers={"X-Role": "coordinator", "X-Actor": "demo"}
    )
    assert response.status_code == 200
    body = response.json()
    assert body["total"] == 3
    assert body["events"][0]["action"] == "proposal.accept"
    assert body["events"][0]["before"] == {"status": "pending"}
    assert body["events"][0]["after"] == {"status": "accepted"}
    assert body["events"][0]["source"] == "optimizer"


def test_endpoint_filters_pass_through(client: TestClient, session: Session) -> None:
    _seed(session)
    response = client.get(
        "/audit?entity_type=proposal",
        headers={"X-Role": "admin"},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["total"] == 1
    assert body["events"][0]["entity_type"] == "proposal"
