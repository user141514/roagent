"""Chat provider transport tests without using model credits or real API keys."""
from __future__ import annotations

import json
import queue

from roagent import chat_providers
from roagent.chat_credentials import ChatCredentials


class FakeReadStream:
    def __init__(self, inbox):
        self.inbox = inbox

    def __iter__(self):
        while True:
            payload = self.inbox.get(timeout=3)
            if payload is None:
                return
            yield json.dumps(payload) + "\n"


class FakeWriteStream:
    def __init__(self, inbox):
        self.inbox = inbox

    def write(self, value):
        if not value.strip():
            return
        request = json.loads(value)
        method = request.get("method")
        if method == "initialized":
            return
        identifier = request.get("id")
        if method == "initialize":
            self.inbox.put({"id": identifier, "result": {}})
        elif method == "thread/start":
            self.inbox.put({
                "id": identifier,
                "result": {
                    "thread": {"id": "fake-thread-1"},
                    "sandbox": {"type": "readOnly", "networkAccess": False},
                    "approvalPolicy": "never",
                },
            })
        elif method == "turn/start":
            # This is the exact race: all streaming events arrive BEFORE
            # the turn/start RPC acknowledgement.
            self.inbox.put({
                "method": "item/agentMessage/delta",
                "params": {"delta": "快"},
            })
            self.inbox.put({
                "method": "item/agentMessage/delta",
                "params": {"delta": "速回复"},
            })
            self.inbox.put({
                "method": "turn/completed",
                "params": {"turn": {"id": "turn-1", "status": "completed"}},
            })
            self.inbox.put({
                "id": identifier, "result": {"turn": {"id": "turn-1"}},
            })
        else:
            raise AssertionError("Unexpected method: " + str(method))

    def flush(self):
        pass

    def close(self):
        pass


class FakeProcess:
    def __init__(self, *args, **kwargs):
        self.inbox = queue.Queue()
        self.stdin = FakeWriteStream(self.inbox)
        self.stdout = FakeReadStream(self.inbox)
        self.stderr = None
        self.closed = False
        self.command = args[0]
        assert "app-server" in self.command
        assert "--listen" in self.command

    def poll(self):
        return 0 if self.closed else None

    def terminate(self):
        self.closed = True
        self.inbox.put(None)

    def wait(self, timeout=None):
        return 0

    def kill(self):
        self.terminate()


def test_codex_preserves_delta_notifications_received_before_rpc_ack(monkeypatch, tmp_path):
    instances = []

    def create(*args, **kwargs):
        proc = FakeProcess(*args, **kwargs)
        instances.append(proc)
        return proc

    monkeypatch.setattr(chat_providers, "_codex_executable", lambda: str(tmp_path / "codex.exe"))
    monkeypatch.setattr(chat_providers.subprocess, "Popen", create)
    deltas = []
    thread_ids = []
    reply = chat_providers.CodexChatProvider().generate(
        worktree=str(tmp_path), model="auto", text="你好", history=[], thread_id=None,
        on_delta=deltas.append, on_thread=thread_ids.append,
    )
    assert reply == "快速回复"
    assert deltas == ["快", "速回复"]
    assert thread_ids == []  # ephemeral provider sessions are not resumable
    assert len(instances) == 1
    assert instances[0].closed is True


def test_openai_response_sse_and_secret_not_sent_in_payload(monkeypatch, tmp_path):
    vault = ChatCredentials(tmp_path / "secrets")
    monkeypatch.setattr(vault, "api_key", lambda: "TEST_NONREAL_KEY_123456")
    captured = []

    class Stream:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def __iter__(self):
            for data in [
                {"type": "response.output_text.delta", "delta": "回"},
                {"type": "response.output_text.delta", "delta": "答"},
                {"type": "response.completed", "response": {"id": "mock"}},
            ]:
                yield ("data: " + json.dumps(data) + "\n").encode("utf-8")

    def open_request(request, timeout):
        captured.append(request)
        return Stream()

    monkeypatch.setattr(chat_providers, "_open_api_stream", open_request)
    collected = []
    reply = chat_providers.OpenAIChatProvider(vault).generate(
        worktree=str(tmp_path), model="gpt-5.6", text="test", history=[],
        thread_id=None, on_delta=collected.append, on_thread=lambda _: None,
    )
    assert reply == "回答"
    assert collected == ["回", "答"]
    payload = captured[0].data.decode("utf-8")
    assert "TEST_NONREAL_KEY_123456" not in payload
    assert json.loads(payload)["store"] is False
    assert json.loads(payload)["stream"] is True
    assert captured[0].full_url == "https://api.openai.com/v1/responses"
