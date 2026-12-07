from __future__ import annotations

import json
import threading

import pytest

from roagent.chat_providers import ProviderCancelled, ProviderError
from roagent.native_chat_loop import NativeChatEngine


def run(engine, workspace):
    return engine.generate(
        worktree=str(workspace), model="test/model", text="inspect", history=[],
        thread_id=None, on_thread=lambda _: None, on_delta=lambda _: None,
    )


def test_model_initialization_failure_has_authoritative_agent_failure(tmp_path):
    events = []

    def factory(**_):
        raise ProviderError("SDK missing", code="provider_unavailable")

    engine = NativeChatEngine(model_factory=factory, on_event=lambda k, d: events.append((k, d)))
    with pytest.raises(ProviderError):
        run(engine, tmp_path)
    assert [k for k, _ in events] == ["agent.started", "agent.failed"]


def test_child_failure_returns_partial_evidence_and_finishes_other_child(tmp_path):
    events = []
    created = []

    class Model:
        def __init__(self, **_):
            self.index = len(created)
            created.append(self)
            self.calls = 0

        def close(self):
            pass

        def generate(self, **kw):
            self.calls += 1
            if self.index == 0 and self.calls == 1:
                return {
                    "role": "assistant", "stopReason": "toolUse", "content": [{
                        "type": "toolCall", "id": "d", "name": "delegate", "arguments": {
                            "tasks": [{"name": "a", "objective": "a"},
                                      {"name": "b", "objective": "b"}],
                        },
                    }],
                }
            if self.index == 1:
                raise ProviderError("no network", code="network_unavailable")
            if self.index == 0:
                result = json.loads(kw["messages"][-1]["content"][0]["text"])
                assert result["partial"] is True
                assert len(result["children"]) == 2
                assert any(c["ok"] for c in result["children"])
            return {"role": "assistant", "stopReason": "stop",
                    "content": [{"type": "text", "text": "partial result"}]}

    engine = NativeChatEngine(model_factory=Model, on_event=lambda k, d: events.append((k, d)))
    assert run(engine, tmp_path) == "partial result"
    assert any(k == "agent.failed" and d["parent_agent_id"] == "main" for k, d in events)
    final = [d for k, d in events if k == "agent.completed" and d["agent_id"] == "main"][0]
    assert final["partial"] is True


def test_cancel_stops_owned_models_without_issuing_followup_request(tmp_path):
    entered = threading.Event()
    done = threading.Event()
    events = []
    models = []
    out = []

    class Model:
        def __init__(self, cancel):
            self.cancel = cancel
            self.closed = False
            models.append(self)

        def close(self):
            self.closed = True

        def generate(self, **kw):
            entered.set()
            assert self.cancel.wait(3)
            raise ProviderCancelled()

    engine = NativeChatEngine(model_factory=Model, on_event=lambda k, d: events.append((k, d)))

    def task():
        try:
            run(engine, tmp_path)
        except ProviderCancelled:
            out.append("cancelled")
        finally:
            done.set()

    thread = threading.Thread(target=task)
    thread.start()
    assert entered.wait(2)
    engine.cancel()
    assert done.wait(2)
    thread.join()
    assert out == ["cancelled"] and len(models) == 1 and models[0].closed
    assert events[-1][0] == "agent.cancelled"
