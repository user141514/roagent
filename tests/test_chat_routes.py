"""API route and BYOK regression tests; all keys are synthetic, no paid calls."""
from __future__ import annotations

import json
import threading
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
from fastapi.testclient import TestClient

from roagent.api import create_app
from roagent.chat_credentials import (
    DEFAULT_API_BASE_URL,
    ChatCredentials,
    CredentialError,
    validate_api_base_url,
)
from roagent.chat_providers import (
    OpenAIChatProvider,
    ProviderError,
    ProviderOutcomeUnknown,
)


@pytest.mark.parametrize("url", [
    "http://example.com/v1",
    "ftp://api.openai.com/v1",
    "https://user:pass@api.example.com/v1",
    "https://api.example.com/v1?secret=bad",
    "https://api.example.com/v1#bad",
    "https://api.example.com/v1/../private",
    "https://api.example.com/v1/responses",
    "https://api.example.com/v1/chat/completions",
    "https://api.example.com/anthropic/v1/messages",
    "https://api.example.com:99999/v1",
    "https://api.example.com@evil.example/v1",
])
def test_bearer_route_rejects_unsafe_urls(url):
    with pytest.raises(CredentialError):
        validate_api_base_url(url)


def test_explicit_route_and_protocol_persist_without_exposing_key(tmp_path, monkeypatch):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    store = ChatCredentials(tmp_path / "secret")
    original = store.get_settings()
    assert original["base_url"] == DEFAULT_API_BASE_URL
    assert original["api_protocol"] == "responses"
    updated = store.update(
        base_url="https://custom.example.com/api/v1/",
        api_protocol="chat_completions",
        model="third-party-model-2026",
    )
    assert updated["base_url"] == "https://custom.example.com/api/v1"
    assert updated["api_protocol"] == "chat_completions"
    assert updated["model"] == "third-party-model-2026"
    assert ChatCredentials(store.root).get_settings()["base_url"] == updated["base_url"]
    with pytest.raises(CredentialError):
        store.update(base_url="http://remote.example/v1", model="would-not-be-written")
    assert store.get_settings()["model"] == "third-party-model-2026"
    with pytest.raises(CredentialError):
        store.update(api_protocol="other-protocol")
    with pytest.raises(CredentialError):
        store.update(clear_key=True, api_key="fake-key")
    assert validate_api_base_url("http://127.0.0.1:8899/v1") == "http://127.0.0.1:8899/v1"


def test_saved_key_is_bound_to_one_api_route(tmp_path, monkeypatch):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.delenv("OPENAI_BASE_URL", raising=False)
    store = ChatCredentials(tmp_path / "route-bound-secret")
    first = "https://vendor-a.example/v1"
    second = "https://vendor-b.example/v1"
    store.update(
        base_url=first, api_key="synthetic-key-bound-to-a-only",
        api_protocol="chat_completions",
    )
    assert store.get_settings()["api_key_source"] == "windows_dpapi"
    assert store.api_key() == "synthetic-key-bound-to-a-only"
    store.update(base_url=second)
    assert store.get_settings()["api_key_configured"] is False
    assert store.api_key() is None
    store.update(base_url=first)
    assert store.get_settings()["api_key_configured"] is True
    assert store.api_key() == "synthetic-key-bound-to-a-only"
    store.update(clear_key=True)


def test_ambient_official_key_is_not_forwarded_to_custom_router(tmp_path, monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "SYNTHETIC_ENV_OPENAI_KEY")
    monkeypatch.delenv("OPENAI_BASE_URL", raising=False)
    store = ChatCredentials(tmp_path / "settings")
    assert store.api_key() == "SYNTHETIC_ENV_OPENAI_KEY"
    store.update(base_url="https://third-party.example/v1")
    assert store.get_settings()["api_key_configured"] is False
    assert store.api_key() is None
    monkeypatch.setenv("OPENAI_BASE_URL", "https://third-party.example/v1")
    assert store.get_settings()["api_key_source"] == "environment"
    assert store.api_key() == "SYNTHETIC_ENV_OPENAI_KEY"


def test_settings_api_routes_are_validated_and_only_return_key_presence(tmp_path, monkeypatch):
    monkeypatch.setenv("ROAGENT_PRIVATE_STATE_DIR", str(tmp_path / "account"))
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    with TestClient(
        create_app(tmp_path / "app.sqlite"), client=("127.0.0.1", 8010),
    ) as client:
        token = client.get("/studio/terminal-access").json()["token"]
        headers = {"X-RoAgent-Terminal-Key": token}
        invalid = client.patch(
            "/studio/chat/config", headers=headers,
            json={"base_url": "http://my-other-host/v1", "model": "example"},
        )
        assert invalid.status_code == 409
        response = client.patch(
            "/studio/chat/config", headers=headers,
            json={
                "base_url": "https://router.example.org/v1",
                "api_protocol": "chat_completions",
                "model": "best-model",
            },
        )
        assert response.status_code == 200, response.text
        body = response.json()
        assert body["base_url"] == "https://router.example.org/v1"
        assert body["api_protocol"] == "chat_completions"
        assert body["model"] == "best-model"
        anthropic = client.patch(
            "/studio/chat/config", headers=headers,
            json={
                "base_url": "https://api.deepseek.com/anthropic",
                "api_protocol": "anthropic_messages",
                "model": "deepseek-flash",
            },
        )
        assert anthropic.status_code == 200
        assert anthropic.json()["api_protocol"] == "anthropic_messages"
        assert anthropic.json()["base_url"] == "https://api.deepseek.com/anthropic"
        body = anthropic.json()
        assert "api_key" not in body
        assert "credentials" not in body
        assert client.get("/studio/chat/config", headers=headers).json() == body


@contextmanager
def _local_sse_response(protocol, variant=None):
    """Local HTTP mock: verifies actual endpoint and synthetic Bearer header."""
    calls = []

    class FakeSSE(BaseHTTPRequestHandler):
        def log_message(self, format, *args):
            del format, args

        def do_POST(self):
            size = int(self.headers["Content-Length"])
            body = json.loads(self.rfile.read(size))
            calls.append({
                "path": self.path,
                "body": body,
                "authorization": self.headers.get("Authorization", ""),
                "anthropic_key": self.headers.get("x-api-key", ""),
                "anthropic_version": self.headers.get("anthropic-version", ""),
            })
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.end_headers()
            if protocol == "chat_completions":
                events = [
                    {"choices": [{"delta": {"content": "本"}, "finish_reason": None}]},
                    {"choices": [{"delta": {"content": "地回复"}, "finish_reason": "stop"}]},
                ]
            elif protocol == "anthropic_messages":
                events = [
                    {"type": "message_start", "message": {"id": "fake"}},
                    {"type": "content_block_delta",
                     "delta": {"type": "thinking_delta", "thinking": "not displayed"}},
                    {"type": "content_block_delta",
                     "delta": {"type": "text_delta", "text": "本"}},
                    {"type": "content_block_delta",
                     "delta": {"type": "text_delta", "text": "地回复"}},
                    {"type": "message_stop"},
                ]
            elif variant == "final_reconcile":
                events = [
                    {"type": "response.output_text.delta", "delta": "本"},
                    {"type": "response.output_text.done", "text": "本地回复"},
                    {"type": "response.completed"},
                ]
            elif variant == "final_conflict":
                events = [
                    {"type": "response.output_text.delta", "delta": "错误片段"},
                    {"type": "response.output_text.done", "text": "本地回复"},
                    {"type": "response.completed"},
                ]
            else:
                events = [
                    {"type": "response.output_text.delta", "delta": "本"},
                    {"type": "response.output_text.delta", "delta": "地回复"},
                    {"type": "response.completed"},
                ]
            for event in events:
                line = "data: " + json.dumps(event, ensure_ascii=False) + "\n\n"
                self.wfile.write(line.encode("utf-8"))
            self.wfile.write(b"data: [DONE]\n\n")
            self.wfile.flush()

    http = ThreadingHTTPServer(("127.0.0.1", 0), FakeSSE)
    worker = threading.Thread(target=http.serve_forever, daemon=True)
    worker.start()
    try:
        yield http.server_address[1], calls
    finally:
        http.shutdown()
        http.server_close()
        worker.join(timeout=4)


@pytest.mark.parametrize("protocol", ["responses", "chat_completions", "anthropic_messages"])
def test_real_local_gateway_routes_synthetic_stream_without_external_network(
    tmp_path, monkeypatch, protocol,
):
    store = ChatCredentials(tmp_path / "vault")
    monkeypatch.setattr(store, "api_key", lambda: "SYNTHETIC_FAKE_KEY_DO_NOT_USE")
    with _local_sse_response(protocol) as (port, calls):
        suffix = "/anthropic" if protocol == "anthropic_messages" else "/v1"
        store.update(
            base_url=f"http://127.0.0.1:{port}{suffix}",
            api_protocol=protocol,
            model="mock-inference",
        )
        deltas = []
        result = OpenAIChatProvider(store).generate(
            worktree=str(tmp_path), model="mock-inference", text="hello",
            history=[], thread_id=None,
            on_delta=deltas.append, on_thread=lambda _: None,
        )
    assert result == "本地回复"
    assert deltas == ["本", "地回复"]
    assert len(calls) == 1
    expected_path = {
        "responses": "/v1/responses",
        "chat_completions": "/v1/chat/completions",
        "anthropic_messages": "/anthropic/v1/messages",
    }
    assert calls[0]["path"] == expected_path[protocol]
    if protocol == "anthropic_messages":
        assert calls[0]["authorization"] == ""
        assert calls[0]["anthropic_key"] == "SYNTHETIC_FAKE_KEY_DO_NOT_USE"
        assert calls[0]["anthropic_version"] == "2023-06-01"
    else:
        assert calls[0]["authorization"] == "Bearer SYNTHETIC_FAKE_KEY_DO_NOT_USE"
        assert calls[0]["anthropic_key"] == ""
    assert calls[0]["body"]["model"] == "mock-inference"
    if protocol == "responses":
        assert calls[0]["body"]["store"] is False
        assert calls[0]["body"]["stream"] is True
    else:
        assert calls[0]["body"]["messages"][-1]["content"] == "hello"
        assert "store" not in calls[0]["body"]
    if protocol == "anthropic_messages":
        assert calls[0]["body"]["max_tokens"] == 512
        assert calls[0]["body"]["stream"] is True
        assert isinstance(calls[0]["body"]["system"], str)


@pytest.mark.parametrize("variant,expect_failure", [
    ("final_reconcile", False), ("final_conflict", True),
])
def test_responses_final_text_reconciles_partial_sse_output(
    tmp_path, monkeypatch, variant, expect_failure,
):
    store = ChatCredentials(tmp_path / "vault")
    monkeypatch.setattr(store, "api_key", lambda: "LOCAL_TEST_KEY_ONLY")
    with _local_sse_response("responses", variant=variant) as (port, _):
        store.update(
            base_url=f"http://127.0.0.1:{port}/v1",
            api_protocol="responses", model="mock-model",
        )
        deltas = []
        if expect_failure:
            with pytest.raises(ProviderOutcomeUnknown):
                OpenAIChatProvider(store).generate(
                    worktree=str(tmp_path), model="mock-model", text="hello",
                    history=[], thread_id=None,
                    on_delta=deltas.append, on_thread=lambda _: None,
                )
        else:
            full = OpenAIChatProvider(store).generate(
                worktree=str(tmp_path), model="mock-model", text="hello",
                history=[], thread_id=None,
                on_delta=deltas.append, on_thread=lambda _: None,
            )
            assert full == "本地回复"
            assert deltas == ["本", "地回复"]


@pytest.mark.parametrize("protocol", ["responses", "anthropic_messages"])
def test_redirect_to_any_host_does_not_forward_api_key(tmp_path, monkeypatch, protocol):
    store = ChatCredentials(tmp_path / "vault")
    monkeypatch.setattr(store, "api_key", lambda: "SYNTHETIC_DO_NOT_FORWARD")
    counter = []

    class Redirector(BaseHTTPRequestHandler):
        def log_message(self, format, *args):
            del format, args

        def do_POST(self):
            counter.append((
                "origin", self.headers.get("Authorization"), self.headers.get("x-api-key"),
            ))
            self.send_response(307)
            self.send_header("Location", f"http://127.0.0.1:{self.server.server_port}/stolen")
            self.end_headers()

        def do_GET(self):
            counter.append((
                "redirected", self.headers.get("Authorization"), self.headers.get("x-api-key"),
            ))
            self.send_response(200)
            self.end_headers()

    server = ThreadingHTTPServer(("127.0.0.1", 0), Redirector)
    th = threading.Thread(target=server.serve_forever, daemon=True)
    th.start()
    try:
        suffix = "/anthropic" if protocol == "anthropic_messages" else "/v1"
        store.update(
            base_url=f"http://127.0.0.1:{server.server_port}{suffix}",
            api_protocol=protocol,
        )
        with pytest.raises(ProviderError):
            OpenAIChatProvider(store).generate(
                worktree=str(tmp_path), model="mock", text="hello", history=[],
                thread_id=None, on_delta=lambda _: None, on_thread=lambda _: None,
            )
    finally:
        server.shutdown()
        server.server_close()
        th.join(timeout=4)
    assert len(counter) == 1
    assert counter[0][0] == "origin"
    if protocol == "anthropic_messages":
        assert counter[0][1] is None
        assert counter[0][2] == "SYNTHETIC_DO_NOT_FORWARD"
    else:
        assert counter[0][1] == "Bearer SYNTHETIC_DO_NOT_FORWARD"
        assert counter[0][2] is None


def test_native_agent_api_contract_exposes_explicit_read_only_scope(tmp_path):
    from pydantic import ValidationError
    from roagent.api import ChatConversationCreate, ChatTurnRequest

    conversation = ChatConversationCreate(
        provider="native_agent", worktree=str(tmp_path),
        model_provider="openai-codex", model_id="gpt-5.6",
    )
    assert conversation.provider == "native_agent"

    turn = ChatTurnRequest(
        request_id="native-scope-contract-0001", text="List local drive capacity",
        execution_scope="local_storage",
    )
    assert turn.execution_scope == "local_storage"
    with pytest.raises(ValidationError):
        ChatTurnRequest(
            request_id="native-scope-contract-0002", text="List local drive capacity",
            execution_scope="unrestricted",
        )


def test_chat_send_forwards_explicit_read_only_scope(tmp_path, monkeypatch):
    with TestClient(
        create_app(tmp_path / "app.sqlite"), client=("127.0.0.1", 8010),
    ) as client:
        token = client.get("/studio/terminal-access").json()["token"]
        headers = {"X-RoAgent-Terminal-Key": token}
        runtime = client.app.state.chat_runtime
        conversation = runtime.create_conversation(
            provider="native_agent", worktree=str(tmp_path),
            model_provider="openai-codex", model_id="gpt-5.6",
        )
        received = {}

        def fake_send(identifier, *, request_id, text, execution_scope="workspace",
                      allow_delegation=False):
            received.update(
                conversation_id=identifier, request_id=request_id, text=text,
                execution_scope=execution_scope, allow_delegation=allow_delegation,
            )
            return {
                "id": "turn_contract_test", "conversation_id": identifier,
                "request_id": request_id, "text": text, "reply": "",
                "status": "queued", "error_code": None,
                "created_at": "2026-10-17T00:00:00+00:00",
                "updated_at": "2026-10-17T00:00:00+00:00",
            }

        monkeypatch.setattr(runtime, "send", fake_send)
        response = client.post(
            f"/studio/chat/conversations/{conversation['id']}/turns",
            headers=headers,
            json={
                "request_id": "native-scope-route-0001",
                "text": "List local drive capacity",
                "execution_scope": "local_storage",
            },
        )
        assert response.status_code == 200, response.text
        assert received == {
            "conversation_id": conversation["id"],
            "request_id": "native-scope-route-0001",
            "text": "List local drive capacity",
            "execution_scope": "local_storage",
            "allow_delegation": False,
        }
