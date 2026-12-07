"""Read-only Work observation route; no terminal reconciliation on GET."""
from __future__ import annotations

from fastapi.testclient import TestClient

from roagent.api import create_app


def test_observation_handoffs_require_owner_key_and_never_reconcile(tmp_path, monkeypatch):
    with TestClient(
        create_app(tmp_path / "runtime.sqlite3"),
        client=("127.0.0.1", 8010),
    ) as client:
        assert client.get("/studio/observations/handoffs").status_code == 403
        token = client.get("/studio/terminal-access").json()["token"]
        headers = {"X-RoAgent-Terminal-Key": token}
        handoffs = client.app.state.work_handoffs
        before = client.get("/events").json()
        item = handoffs.create(
            worktree="E:/test-repo", task_text="Test user-controlled observation",
            request_id="request-first-1234",
        )

        def forbidden(*_args, **_kwargs):
            raise AssertionError("Read-only observation must not reconcile ownership")

        monkeypatch.setattr(handoffs, "reconcile_live_terminals", forbidden)
        first = client.get("/studio/observations/handoffs", headers=headers)
        second = client.get("/studio/observations/handoffs", headers=headers)
        assert first.status_code == 200
        assert second.status_code == 200
        assert first.json() == second.json()
        assert first.json()[0]["id"] == item["id"]
        assert first.json()[0]["status"] == "prepared"
        assert client.get("/events").json() == before
        assert client.get(
            "/studio/observations/handoffs",
            headers={**headers, "Origin": "http://evil.example"},
        ).status_code == 403


def test_observation_stays_separate_from_runtime_task_event_ledger(tmp_path):
    with TestClient(
        create_app(tmp_path / "runtime.sqlite3"),
        client=("127.0.0.1", 8010),
    ) as client:
        token = client.get("/studio/terminal-access").json()["token"]
        headers = {"X-RoAgent-Terminal-Key": token}
        created = client.post(
            "/goals", json={"title": "Test only", "acceptance_criteria": "Evidence is recorded"},
        )
        assert created.status_code == 200
        events = client.get("/events").json()
        assert len(events) == 1
        assert events[0]["event_type"] == "goal.created"
        assert client.get("/studio/observations/handoffs", headers=headers).json() == []
        assert client.get("/events").json() == events
