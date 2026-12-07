"""Provider-scoped Codex login and account metadata tests.

All OAuth flow tests use fake stdio RPC sessions; no real login is initiated
and no credentials/emails/tokens are copied from the user's Codex installation.
"""
from __future__ import annotations

import threading
import time

import pytest
from fastapi.testclient import TestClient

from roagent import api, codex_auth
from roagent.api import create_app


def _account(mode: str | None = "chatgpt") -> dict:
    account = None if mode is None else {
        "type": mode,
        "email": "must-not-leak@example.invalid",
        "planType": "private-plan",
        "accountId": "private-id",
    }
    return {"account": account, "workspaceRouting": "private-org"}


class FakeRpc:
    instances: list[FakeRpc] = []
    login_url = "https://auth.openai.com/authorize?state=opaque-local-test"
    event = threading.Event()

    def __init__(self):
        self.closed = False
        self.calls = []
        self.initialized = False
        FakeRpc.instances.append(self)

    def initialize(self):
        self.initialized = True

    def call(self, method, params=None, **kwargs):
        self.calls.append((method, params))
        if method == "account/read":
            return _account()
        if method == "model/list":
            return {"data": [
                {"id": "gpt-5.6-luna", "displayName": "GPT-5.6 Luna",
                 "isDefault": True, "hidden": False},
                {"id": "gpt-6-sol", "displayName": "GPT-6 Sol",
                 "isDefault": False, "hidden": False},
                {"id": "hidden-model", "hidden": True},
            ], "nextCursor": None}
        if method == "account/login/start":
            assert params["type"] == "chatgpt"
            assert params["useHostedLoginSuccessPage"] is True
            return {
                "type": "chatgpt",
                "loginId": "login-test",
                "authUrl": FakeRpc.login_url,
            }
        raise AssertionError(f"Unexpected authentication RPC {method}")

    def next(self, timeout):
        if not FakeRpc.event.wait(timeout=timeout):
            raise codex_auth.CodexAuthError("Codex 登录协议响应超时")
        FakeRpc.event.clear()
        return {
            "method": "account/login/completed",
            "params": {"loginId": "login-test", "success": True},
        }

    def close(self):
        self.closed = True


@pytest.fixture(autouse=True)
def clear_fake():
    FakeRpc.instances.clear()
    FakeRpc.event.clear()
    FakeRpc.login_url = "https://auth.openai.com/authorize?state=opaque-local-test"
    yield
    FakeRpc.event.set()


def test_omp_style_provider_status_never_exposes_codex_identity(monkeypatch):
    monkeypatch.setattr(codex_auth, "codex_installed", lambda: True)
    manager = codex_auth.CodexAuthManager(rpc_factory=FakeRpc)
    observed = manager.account()
    assert observed["installed"] is True
    assert observed["status"] == "logged_in"
    assert observed["auth_mode"] == "chatgpt"
    assert "email" not in str(observed)
    assert "private-id" not in str(observed)
    assert "planType" not in str(observed)
    assert manager.account() == observed
    assert len(FakeRpc.instances) == 1
    assert FakeRpc.instances[0].closed is True
    manager.close()




def test_codex_model_catalog_from_native_rpc_without_inference(monkeypatch):
    monkeypatch.setattr(codex_auth, "codex_installed", lambda: True)
    manager = codex_auth.CodexAuthManager(rpc_factory=FakeRpc)
    catalog = manager.models()
    assert [model["id"] for model in catalog["models"]] == ["gpt-5.6-luna", "gpt-6-sol"]
    assert catalog["models"][0]["is_default"] is True
    assert catalog["truncated"] is False
    assert len(FakeRpc.instances) == 1
    assert FakeRpc.instances[0].calls == [("model/list", {"limit": 100})]
    assert FakeRpc.instances[0].closed is True
    manager.close()

def test_explicit_browser_login_and_completion(monkeypatch):
    monkeypatch.setattr(codex_auth, "codex_installed", lambda: True)
    manager = codex_auth.CodexAuthManager(rpc_factory=FakeRpc)
    assert manager.login_state()["status"] == "idle"
    assert not FakeRpc.instances  # no implicit login side effect
    initiated = manager.begin_login()
    assert initiated["status"] == "pending"
    assert initiated["authorization_url"].startswith("https://auth.openai.com/")
    assert initiated["started_at"]
    with pytest.raises(codex_auth.CodexAuthError):
        manager.begin_login()  # no duplicate OAuth attempts
    FakeRpc.event.set()
    deadline = time.monotonic() + 3
    while time.monotonic() < deadline and manager.login_state()["status"] == "pending":
        time.sleep(.02)
    assert manager.login_state()["status"] == "completed"
    assert all(item.closed for item in FakeRpc.instances)
    manager.close()


def test_cancel_is_not_codex_logout(monkeypatch):
    monkeypatch.setattr(codex_auth, "codex_installed", lambda: True)
    manager = codex_auth.CodexAuthManager(rpc_factory=FakeRpc)
    manager.begin_login()
    cancelled = manager.cancel_login()
    assert cancelled["status"] == "cancelled"
    assert manager.login_state()["status"] == "cancelled"
    assert all(item.closed for item in FakeRpc.instances)
    assert not any(method == "account/logout" for item in FakeRpc.instances
                   for method, _ in item.calls)
    manager.close()


@pytest.mark.parametrize("bad_url", [
    "http://auth.openai.com/authorize",
    "https://auth.openai.com.attacker.example/authorize",
    "https://attacker.example/authorize",
    "https://user:pass@chatgpt.com/authorize",
    "https://chatgpt.com:9999/authorize",
    "https://auth.openai.com/authorize#fragment",
])
def test_untrusted_codex_redirect_is_never_forwarded(monkeypatch, bad_url):
    monkeypatch.setattr(codex_auth, "codex_installed", lambda: True)
    FakeRpc.login_url = bad_url
    manager = codex_auth.CodexAuthManager(rpc_factory=FakeRpc)
    with pytest.raises(codex_auth.CodexAuthError):
        manager.begin_login()
    assert all(item.closed for item in FakeRpc.instances)
    manager.close()


def test_api_login_explicit_action_separate_from_api_key(tmp_path, monkeypatch):
    monkeypatch.setenv("ROAGENT_PRIVATE_STATE_DIR", str(tmp_path / "credentials"))
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.setattr(codex_auth, "codex_installed", lambda: True)
    mock = codex_auth.CodexAuthManager(rpc_factory=FakeRpc)
    monkeypatch.setattr(api, "CodexAuthManager", lambda: mock)
    app = create_app(tmp_path / "runtime.sqlite3", chat_provider_factory=lambda name: None)
    with TestClient(app, client=("127.0.0.1", 8134)) as client:
        events_before = client.get("/events").json()
        assert client.get("/studio/chat/auth").status_code == 403
        token = client.get("/studio/terminal-access").json()["token"]
        headers = {"X-RoAgent-Terminal-Key": token}
        status = client.get("/studio/chat/auth", headers=headers)
        assert status.status_code == 200
        assert status.json()["codex"]["status"] == "logged_in"
        assert status.json()["login"]["status"] == "idle"
        catalog = client.get("/studio/chat/auth/codex/models", headers=headers)
        assert catalog.status_code == 200
        assert [item["id"] for item in catalog.json()["models"]] == [
            "gpt-5.6-luna", "gpt-6-sol"
        ]
        assert client.get("/studio/chat/auth/codex/models").status_code == 403
        assert "must-not-leak" not in status.text
        assert "opaque-local-test" not in status.text
        assert len(FakeRpc.instances) == 2  # account/read and model/list, no login

        denied = client.post(
            "/studio/chat/auth/codex/login",
            headers={**headers, "Origin": "http://attacker.invalid"},
        )
        assert denied.status_code == 403
        initiated = client.post("/studio/chat/auth/codex/login", headers=headers)
        assert initiated.status_code == 200
        assert initiated.json()["authorization_url"].startswith("https://auth.openai.com/")
        assert client.get("/studio/chat/auth/codex/login", headers=headers).status_code == 200
        cancelled = client.post("/studio/chat/auth/codex/cancel", headers=headers)
        assert cancelled.json()["status"] == "cancelled"
        assert client.get("/events").json() == events_before
