"""OMP Chat completion semantics: no hidden retries, safe failure codes, uncertain transport.

All tests use synthetic RPC; no provider requests or credentials are involved.
"""
from __future__ import annotations

import time

import pytest

from roagent import omp_rpc
from roagent.chat_credentials import ChatCredentials
from roagent.chat_providers import ProviderError, ProviderOutcomeUnknown
from roagent.chat_store import ChatRuntime


class FailedRpc:
    instances = []

    def __init__(self, *, cwd=None):
        self.calls = []
        self.closed = False
        self.events = iter([
            {"type": "response", "id": "prompt-1", "success": True, "command": "prompt"},
            {"type": "agent_end", "messages": [{
                "role": "assistant", "stopReason": "error",
                "errorMessage": "Unable to connect. Is the computer able to access the url?",
            }]},
        ])
        self.instances.append(self)

    def request(self, method, **kwargs):
        self.calls.append((method, kwargs))
        if method == "get_state":
            return {"model": {"provider": "deepseek", "id": "deepseek-flash"}}
        if method == "set_model":
            assert kwargs["provider"] == "deepseek"
            assert kwargs["modelId"] == "deepseek-flash"
            return {"provider": "deepseek", "id": "deepseek-flash"}
        if method == "set_auto_retry":
            assert kwargs["enabled"] is False
            return {}
        raise AssertionError(method)

    def send(self, method, **kwargs):
        self.calls.append((method, kwargs))
        assert method == "prompt"
        return "prompt-1"

    def next(self, timeout):
        return next(self.events)

    def close(self):
        self.closed = True


def test_omp_model_error_fails_once_with_safe_network_code(monkeypatch, tmp_path):
    FailedRpc.instances.clear()
    monkeypatch.setattr(omp_rpc, "OmpRpcSession", FailedRpc)
    with pytest.raises(ProviderError) as caught:
        omp_rpc.OmpChatProvider().generate(
            worktree=str(tmp_path), model="deepseek/deepseek-flash",
            text="a", history=[], thread_id=None,
            on_delta=lambda _: None, on_thread=lambda _: None,
        )
    assert caught.value.code == "network_unavailable"
    calls = [method for method, _ in FailedRpc.instances[0].calls]
    assert calls == ["set_model", "get_state", "set_auto_retry", "prompt"]
    assert FailedRpc.instances[0].closed


def test_omp_transport_loss_after_dispatch_is_unknown(monkeypatch, tmp_path):
    class LostRpc(FailedRpc):
        def next(self, timeout):
            raise omp_rpc.OmpRpcError("Connection lost after dispatch")
    monkeypatch.setattr(omp_rpc, "OmpRpcSession", LostRpc)
    with pytest.raises(ProviderOutcomeUnknown):
        omp_rpc.OmpChatProvider().generate(
            worktree=str(tmp_path), model="deepseek/deepseek-flash",
            text="a", history=[], thread_id=None,
            on_delta=lambda _: None, on_thread=lambda _: None,
        )


class FailingProvider:
    def __init__(self, error):
        self.error = error

    def generate(self, **kwargs):
        raise self.error


def _wait(runtime, conversation):
    for _ in range(150):
        turn = runtime.get(conversation)["turns"][-1]
        if turn["status"] in {"failed", "unknown", "completed"}:
            return turn
        time.sleep(.01)
    raise AssertionError("Turn never became terminal")


@pytest.mark.parametrize("upstream_error,expected_status,expected_code", [
    (ProviderError("Bearer sk-DO-NOT-LEAK", code="network_unavailable"),
     "failed", "network_unavailable"),
    (ProviderOutcomeUnknown(), "unknown", "outcome_unknown"),
])
def test_safe_failure_receipts_are_persisted_without_raw_provider_error(
    tmp_path, upstream_error, expected_status, expected_code,
):
    runtime = ChatRuntime(
        tmp_path / "chat.sqlite3", ChatCredentials(tmp_path / "secrets"),
        provider_factory=lambda _: FailingProvider(upstream_error),
    )
    conv = runtime.create_conversation(provider="omp_cli", worktree=str(tmp_path),
                                       model_provider="deepseek", model_id="deepseek-flash")
    runtime.send(conv["id"], request_id="safe-error-0001", text="test")
    outcome = _wait(runtime, conv["id"])
    assert outcome["status"] == expected_status
    assert outcome["error_code"] == expected_code
    event_receipts = runtime.events(conv["id"], 0)
    assert "sk-DO-NOT-LEAK" not in str(event_receipts)
    assert "sk-DO-NOT-LEAK" not in str(runtime.get(conv["id"]))
    reopened = ChatRuntime(tmp_path / "chat.sqlite3", ChatCredentials(tmp_path / "secrets"))
    assert reopened.get(conv["id"])["turns"][0]["error_code"] == expected_code
    runtime.close()
    reopened.close()
