"""Tests for OMP-owned provider auth and read-only Chat RPC contract.

No tests use a real paid model or write to the user's OMP vault.
"""
from __future__ import annotations

import threading
import time

import pytest

from roagent import omp_rpc


class FakeRpc:
    instances = []
    completed = threading.Event()
    authenticated = False
    flow = "url"

    def __init__(self, *, cwd=None):
        self.cwd = cwd
        self.closed = False
        self.calls = []
        self.codes = []
        self.__class__.instances.append(self)

    def request(self, command, *, on_event=None, **kwargs):
        self.calls.append(command)
        if command == "get_login_providers":
            return {"providers": [
                {"id": "openai-codex", "name": "OpenAI Codex",
                 "available": True, "authenticated": self.__class__.authenticated},
                {"id": "anthropic", "name": "Anthropic",
                 "available": True, "authenticated": False},
            ]}
        if command == "get_state":
            return {"model": {"provider": "openai-codex", "id": "gpt-5.6-terra"},
                    "systemPrompt": "never-expose-in-response"}
        if command == "get_available_models":
            return {"models": [
                {"provider": "openai-codex", "id": "gpt-5.6-terra"},
                {"provider": "deepseek", "id": "deepseek-flash"},
            ]}
        if command == "login":
            assert kwargs["providerId"] == "openai-codex"
            if self.flow == "url":
                on_event({"type": "extension_ui_request", "method": "open_url",
                          "url": "https://auth.openai.com/authorize?state=fake"})
            else:
                on_event({"type": "extension_ui_request", "method": "input",
                          "id": "req_123", "title": "Paste code"})
            assert self.__class__.completed.wait(timeout=4)
            if self.closed:
                raise omp_rpc.OmpRpcError("cancelled")
            self.__class__.authenticated = True
            return {"providerId": kwargs["providerId"]}
        raise AssertionError(command)

    def reply_ui(self, identifier, value):
        self.codes.append((identifier, value))
        self.__class__.completed.set()

    def close(self):
        self.closed = True
        if "login" in self.calls:
            self.__class__.completed.set()


@pytest.fixture(autouse=True)
def reset_fake(monkeypatch):
    FakeRpc.instances.clear()
    FakeRpc.completed.clear()
    FakeRpc.authenticated = False
    FakeRpc.flow = "url"
    monkeypatch.setattr(omp_rpc, "omp_installed", lambda: True)
    yield
    FakeRpc.completed.set()


def _wait_for(predicate, manager, timeout=3):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        value = manager.state()
        if predicate(value):
            return value
        time.sleep(.02)
    raise AssertionError("OMP login did not reach expected state")


def test_omp_login_persists_only_after_verified_provider_status():
    manager = omp_rpc.OmpAuthManager(rpc_factory=FakeRpc)
    providers = manager.providers()
    assert providers["reachable"] is True
    assert providers["providers"][0]["authenticated"] is False
    assert FakeRpc.instances[0].calls == ["get_login_providers"]
    assert manager.state()["status"] == "idle"
    manager.start("openai-codex")
    pending = _wait_for(lambda s: s["authorization_url"] is not None, manager)
    assert pending["authorization_url"].startswith("https://auth.openai.com/")
    assert pending["status"] == "pending"
    with pytest.raises(omp_rpc.OmpRpcError):
        manager.start("openai-codex")
    FakeRpc.completed.set()
    done = _wait_for(lambda s: s["status"] == "completed", manager)
    assert done["authorization_url"] is None
    assert FakeRpc.authenticated
    assert "login" in FakeRpc.instances[-1].calls
    assert FakeRpc.instances[-1].calls[-1] == "get_login_providers"
    manager.close()


def test_omp_manual_oauth_input_is_explicit_and_does_not_echo_code():
    FakeRpc.flow = "manual"
    manager = omp_rpc.OmpAuthManager(rpc_factory=FakeRpc)
    manager.start("openai-codex")
    _wait_for(lambda s: s["input_title"] == "Paste code", manager)
    pending = manager.submit_code("only-for-this-fake")
    assert "only-for-this-fake" not in str(pending)
    assert FakeRpc.instances[-1].codes == [("req_123", "only-for-this-fake")]
    assert _wait_for(lambda s: s["status"] == "completed", manager)
    manager.close()


def test_omp_login_cancel_does_not_become_completed():
    manager = omp_rpc.OmpAuthManager(rpc_factory=FakeRpc)
    manager.start("openai-codex")
    _wait_for(lambda s: s["authorization_url"], manager)
    assert manager.cancel()["status"] == "cancelled"
    time.sleep(.04)
    assert manager.state()["status"] == "cancelled"
    assert FakeRpc.instances[-1].closed is True


@pytest.mark.parametrize("url", [
    "http://auth.openai.com/authorize",
    "https://user:pass@auth.openai.com/authorize",
    "https://auth.openai.com/authorize#token",
    "javascript:alert(1)",
])
def test_omp_login_does_not_open_unsafe_url(url):
    with pytest.raises(omp_rpc.OmpRpcError):
        omp_rpc._auth_url(url)


def test_omp_login_rejects_untrusted_provider_and_preserves_auth():
    manager = omp_rpc.OmpAuthManager(rpc_factory=FakeRpc)
    with pytest.raises(omp_rpc.OmpRpcError):
        manager.start("x; rm -rf /")
    assert not FakeRpc.instances
    manager.close()


def test_omp_readonly_session_has_no_tool_or_extension_flags(monkeypatch, tmp_path):
    recorded = []
    class FakeProcess:
        stdin = None
        stdout = []
        def __init__(self, args, **kwargs):
            recorded.extend(args)
            self.alive = True
        def poll(self):
            return None if self.alive else 0
        def terminate(self):
            self.alive = False
        def wait(self, timeout=None):
            return 0
    monkeypatch.setattr(omp_rpc, "_omp_command", lambda: ["bun.exe", "omp-cli.js"])
    session = omp_rpc.OmpRpcSession(cwd=str(tmp_path), popen_factory=FakeProcess)
    try:
        assert ["bun.exe", "omp-cli.js"] == recorded[:2]
        assert "--no-tools" in recorded
        assert "--no-extensions" in recorded
        assert "--no-session" in recorded
        assert "--mode" in recorded
        assert "login" not in recorded
    finally:
        session.close()
