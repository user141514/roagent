"""OMP RPC-backed Chat auth API: local-only transport, explicit login, no leaked secrets."""
from __future__ import annotations

from fastapi.testclient import TestClient

from roagent import api
from roagent.api import create_app


class StubOmpAuth:
    def __init__(self):
        self.pending = False
        self.selected = None
        self.closed = False

    def providers(self):
        return {
            "installed": True, "reachable": True,
            "providers": [{"id": "openai-codex", "name": "Codex",
                           "available": True, "authenticated": True}],
            "observed_at": "2026-10-13T00:00:00+00:00", "reason": None,
        }

    def models(self):
        return {"current": {"provider": "openai-codex", "id": "gpt-5.6-terra"},
                "models": [{"provider": "openai-codex", "id": "gpt-5.6-terra"}],
                "truncated": False, "observed_at": "2026-10-13T00:00:00+00:00"}

    def state(self):
        return {
            "status": "pending" if self.pending else "idle",
            "provider_id": self.selected,
            "started_at": "2026-10-13T00:00:00+00:00" if self.pending else None,
            "reason": None,
            "authorization_url": (
                "https://auth.openai.com/authorize?state=mock-only" if self.pending else None
            ),
            "input_title": None,
        }

    def start(self, provider_id):
        self.selected = provider_id
        self.pending = True
        return self.state()

    def submit_code(self, value):
        assert value
        self.pending = False
        return self.state()

    def cancel(self):
        self.pending = False
        return self.state()

    def close(self):
        self.closed = True


def test_omp_rpc_auth_endpoints_enforce_same_origin_and_explicit_actions(tmp_path, monkeypatch):
    stub = StubOmpAuth()
    monkeypatch.setenv("ROAGENT_PRIVATE_STATE_DIR", str(tmp_path / "settings"))
    monkeypatch.setattr(api, "OmpAuthManager", lambda: stub)
    app = create_app(tmp_path / "runtime.sqlite3")
    with TestClient(app, client=("127.0.0.1", 8134)) as client:
        events_before = client.get("/events").json()
        assert client.get("/studio/chat/auth/omp").status_code == 403
        token = client.get("/studio/terminal-access").json()["token"]
        headers = {"X-RoAgent-Terminal-Key": token}
        status = client.get("/studio/chat/auth/omp", headers=headers)
        assert status.status_code == 200
        assert status.json()["providers"][0]["authenticated"] is True
        assert "authorization_url" not in status.text
        models = client.get("/studio/chat/auth/omp/models", headers=headers)
        assert models.status_code == 200
        assert models.json()["current"]["id"] == "gpt-5.6-terra"
        assert client.get("/studio/chat/auth/omp/models").status_code == 403
        assert stub.selected is None

        denied = client.post(
            "/studio/chat/auth/omp/login",
            json={"provider_id": "openai-codex"},
            headers={**headers, "Origin": "https://malicious.example"},
        )
        assert denied.status_code == 403
        assert stub.selected is None

        assert client.post("/studio/chat/auth/omp/login",
                           json={"provider_id": "openai-codex"},
                           headers=headers).status_code == 200
        assert stub.selected == "openai-codex"
        assert client.get("/studio/chat/auth/omp/login", headers=headers).json()["status"] == "pending"
        assert client.post("/studio/chat/auth/omp/cancel", headers=headers).status_code == 200
        assert not stub.pending
        assert client.get("/events").json() == events_before
    assert stub.closed is True


def test_omp_rpc_route_is_not_a_remote_auth_proxy(tmp_path, monkeypatch):
    monkeypatch.setenv("ROAGENT_PRIVATE_STATE_DIR", str(tmp_path / "settings"))
    monkeypatch.setattr(api, "OmpAuthManager", StubOmpAuth)
    app = create_app(tmp_path / "runtime.sqlite3")
    with TestClient(app, client=("198.51.100.10", 8134)) as client:
        assert client.get("/studio/terminal-access").status_code == 403
        assert client.get("/studio/chat/auth/omp").status_code == 403
