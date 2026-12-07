"""Orca reaper local API never inherits Runtime Task mutation authority."""
import json
from datetime import UTC, datetime

from fastapi.testclient import TestClient

from roagent import api
from roagent.api import create_app


class FakeReaper:
    def __init__(self):
        self.scans = 0
        self.closed = False
        self.started = False

    def state(self):
        return {
            "enabled": self.started,
            "blocked_attempts": 2,
            "reachable": True,
            "reason": None,
            "observed_at": "2026-10-13T00:00:00Z",
            "counts": {
                "active": 2, "reclaimable": 1, "retained": 2,
            },
            "watching": [{
                "dispatch_id": "disp_test",
                "worker_state": "succeeded",
                "age_seconds": 250,
                "eligible_in_seconds": 50,
                "eligible": False,
            }],
            "last_release": None,
        }

    def tick(self):
        self.scans += 1
        return self.state()

    def start(self):
        self.started = True

    def close(self):
        self.closed = True


def test_orca_reaper_api_is_local_operator_only(tmp_path, monkeypatch):
    monkeypatch.setenv("ROAGENT_PRIVATE_STATE_DIR", str(tmp_path / "private"))
    monkeypatch.delenv("ROAGENT_ORCA_SAFE_REAPER", raising=False)
    fake = FakeReaper()
    monkeypatch.setattr(api, "OrcaWorkerReaper", lambda **kwargs: fake)
    app = create_app(tmp_path / "runtime.sqlite3")
    with TestClient(app, client=("127.0.0.1", 8333)) as client:
        path = "/studio/orca/worker-reaper"
        assert client.get(path).status_code == 403
        assert client.post(path + "/scan").status_code == 403
        token = client.get("/studio/terminal-access").json()["token"]
        headers = {"X-RoAgent-Terminal-Key": token}
        before = client.get("/events").json()
        assert client.get(path, headers=headers).status_code == 200
        response = client.post(path + "/scan", headers=headers)
        assert response.status_code == 200
        assert response.json()["counts"]["active"] == 2
        assert response.json()["blocked_attempts"] == 2
        assert response.json()["watching"][0]["eligible_in_seconds"] == 50
        assert fake.scans == 1
        rejected = client.post(path + "/scan", headers={
            **headers, "Origin": "https://evil.example",
        })
        assert rejected.status_code == 403
        assert fake.scans == 1
        assert client.get("/events").json() == before
    assert fake.closed
    assert not fake.started


def test_standalone_heartbeat_is_observed_but_not_claimed_as_live_process(
    tmp_path, monkeypatch,
):
    monkeypatch.setenv("ROAGENT_PRIVATE_STATE_DIR", str(tmp_path / "private"))
    monkeypatch.delenv("ROAGENT_ORCA_SAFE_REAPER", raising=False)
    fake = FakeReaper()
    monkeypatch.setattr(api, "OrcaWorkerReaper", lambda **kwargs: fake)
    heartbeat = tmp_path / "runtime-orca-reaper-heartbeat.json"
    heartbeat.write_text(json.dumps({
        "service": "RoAgentOrcaWorkerReaper",
        "observed_at": datetime.now(UTC).isoformat(),
        "pid": 900,
        "reachable": False,
    }), encoding="utf-8")
    with TestClient(
        create_app(tmp_path / "runtime.sqlite3"),
        client=("127.0.0.1", 8333),
    ) as client:
        ticket = client.get("/studio/terminal-access").json()["token"]
        headers = {"X-RoAgent-Terminal-Key": ticket}
        state = client.get("/studio/orca/worker-reaper", headers=headers)
        assert state.status_code == 200
        observed = state.json()["standalone_monitor"]
        assert observed["state"] == "recent"
        assert observed["age_seconds"] >= 0
        assert "running" not in observed


def test_reaper_native_worker_api_not_reachable_from_remote(tmp_path, monkeypatch):
    monkeypatch.setenv("ROAGENT_PRIVATE_STATE_DIR", str(tmp_path / "private"))
    monkeypatch.delenv("ROAGENT_ORCA_SAFE_REAPER", raising=False)
    fake = FakeReaper()
    monkeypatch.setattr(api, "OrcaWorkerReaper", lambda **kwargs: fake)
    app = create_app(tmp_path / "runtime.sqlite3")
    with TestClient(app, client=("198.51.100.37", 8333)) as client:
        assert client.get("/studio/orca/worker-reaper").status_code == 403
        assert client.post("/studio/orca/worker-reaper/scan").status_code == 403
    assert fake.scans == 0
