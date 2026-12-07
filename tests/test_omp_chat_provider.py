"""Synthetic OMP RPC inference contract: no real credentials or paid model calls."""
from __future__ import annotations

from roagent import omp_rpc


def test_omp_chat_rpc_waits_for_ack_and_terminal_result(monkeypatch, tmp_path):
    class FakeChatRpc:
        calls = []

        def __init__(self, *, cwd=None):
            self.cwd = cwd
            self.events = iter([
                {"type": "message_update", "assistantMessageEvent":
                    {"type": "text_delta", "delta": "Hel"}},
                {"type": "response", "id": "rpc-turn", "command": "prompt",
                 "success": True},
                {"type": "message_update", "assistantMessageEvent":
                    {"type": "text_delta", "delta": "lo"}},
                {"type": "agent_end", "messages": [
                    {"role": "assistant", "stopReason": "stop"}]},
            ])

        def request(self, command, **kwargs):
            self.calls.append(command)
            if command == "get_state":
                return {"model": {"provider": "openai-codex", "id": "some-model"}}
            if command == "set_auto_retry":
                assert kwargs["enabled"] is False
                return {}
            if command == "get_last_assistant_text":
                return {"text": "Hello"}
            raise AssertionError(command)

        def send(self, command, **kwargs):
            self.calls.append(command)
            assert command == "prompt"
            return "rpc-turn"

        def next(self, timeout):
            return next(self.events)

        def close(self):
            self.calls.append("close")

    monkeypatch.setattr(omp_rpc, "OmpRpcSession", FakeChatRpc)
    deltas = []
    result = omp_rpc.OmpChatProvider().generate(
        worktree=str(tmp_path), model="", text="Hello?",
        history=[], thread_id=None, on_delta=deltas.append,
        on_thread=lambda _: None,
    )
    assert result == "Hello"
    assert deltas == ["Hel", "lo"]
    assert FakeChatRpc.calls == ["get_state", "set_auto_retry", "prompt", "get_last_assistant_text", "close"]
