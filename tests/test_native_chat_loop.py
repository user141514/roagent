from __future__ import annotations

import pytest


def text_message(text):
    return {"role": "assistant", "content": [{"type": "text", "text": text}], "stopReason": "stop"}


def call_message(name, arguments, identifier="tool-1"):
    return {"role": "assistant", "content": [
        {"type": "toolCall", "id": identifier, "name": name, "arguments": arguments},
    ], "stopReason": "toolUse"}


class ToolThenAnswer:
    contexts = []
    def __init__(self, cancel=None):
        self.cancel = cancel
        self.calls = 0
    def close(self):
        pass
    def generate(self, **kw):
        self.calls += 1
        self.contexts.append(kw["messages"][:])
        if self.calls == 1:
            return call_message("inspect_directory", {"path": kw["workspace"]})
        assert kw["messages"][-1]["role"] == "toolResult"
        assert '"logical_bytes": 4' in kw["messages"][-1]["content"][0]["text"]
        kw["on_delta"]("查到 ")
        kw["on_delta"]("4 字节。")
        return text_message("查到 4 字节。")


def run(tmp_path, factory, *, disk=False):
    from roagent.native_chat_loop import NativeChatEngine
    events, output = [], []
    engine = NativeChatEngine(
        model_factory=factory, on_event=lambda kind, data: events.append((kind, data)),
        disk_metadata=disk,
    )
    result = engine.generate(worktree=str(tmp_path), model="test/model", text="检查目录",
                             history=[], thread_id=None, on_thread=lambda _: None,
                             on_delta=output.append)
    return result, output, events


def test_chat_model_calls_real_tool_receives_result_then_streams_answer(tmp_path):
    (tmp_path / "a.txt").write_text("1234")
    result, output, events = run(tmp_path, ToolThenAnswer)
    assert result == "查到 4 字节。"
    assert output == ["查到 ", "4 字节。"]
    assert [k for k, _ in events].count("tool.started") == 1
    completed = next(d for k, d in events if k == "tool.completed")
    assert completed["result"]["logical_bytes"] == 4
    assert completed["result"]["evidence_id"].startswith("ev_")
    assert any(k == "agent.completed" for k, _ in events)


def test_unstructured_claims_never_generate_fake_tools_or_subagents(tmp_path):
    class Claims:
        def __init__(self, cancel=None): pass
        def close(self): pass
        def generate(self, **kw):
            kw["on_delta"]("I called two agents.")
            return text_message("I called two agents.")
    _, _, events = run(tmp_path, Claims)
    assert not any(k.startswith("tool.") for k, _ in events)
    assert len([1 for k, _ in events if k == "agent.started"]) == 1


def test_model_tool_call_cannot_execute_unknown_shell(tmp_path):
    class Bad:
        def __init__(self, cancel=None): self.calls = 0
        def close(self): pass
        def generate(self, **kw):
            self.calls += 1
            if self.calls == 1:
                return call_message("bash", {"command": "rm -rf anything"})
            assert "tool_not_allowed" in kw["messages"][-1]["content"][0]["text"]
            return text_message("操作被拒绝。")
    result, _, events = run(tmp_path, Bad)
    assert result == "操作被拒绝。"
    assert any(k == "tool.failed" for k, _ in events)


def test_delegation_uses_two_distinct_model_contexts_same_tool_policy(tmp_path):
    (tmp_path / "a.txt").write_text("1234")
    counter = []
    class Team:
        def __init__(self, cancel=None):
            self.index = len(counter)
            counter.append(self)
            self.calls = 0
        def close(self): pass
        def generate(self, **kw):
            self.calls += 1
            if self.index == 0 and self.calls == 1:
                return call_message("delegate", {"tasks": [
                    {"name": "核对A", "objective": "检查目录"},
                    {"name": "核对B", "objective": "独立检查目录"},
                ]})
            if self.index and self.calls == 1:
                assert all(t["name"] != "delegate" for t in kw["tools"])
                return call_message("inspect_directory", {"path": kw["workspace"]})
            return text_message("已核对。")
    result, _, events = run(tmp_path, Team)
    assert result == "已核对。"
    assert len(counter) == 3
    starts = [d for k, d in events if k == "agent.started"]
    assert len({d["agent_id"] for d in starts}) == 3
    assert len([d for d in starts if d["parent_agent_id"]]) == 2
    assert len([1 for k, _ in events if k == "tool.completed"]) == 3


def test_shared_budget_bounds_a_model_that_never_finishes(tmp_path):
    from roagent.chat_providers import ProviderError
    from roagent.native_chat_loop import NativeChatEngine
    class Endless:
        def __init__(self, cancel=None): self.calls = 0
        def close(self): pass
        def generate(self, **kw):
            self.calls += 1
            return call_message("inspect_directory", {"path": kw["workspace"]}, str(self.calls))
    engine = NativeChatEngine(model_factory=Endless, on_event=lambda *args: None, max_requests=2)
    with pytest.raises(ProviderError) as error:
        engine.generate(worktree=str(tmp_path), model="test/model", text="检查", history=[],
                        thread_id=None, on_thread=lambda _: None, on_delta=lambda _: None)
    assert error.value.code == "budget_exceeded"


def test_pre_cancel_starts_no_model(tmp_path):
    from roagent.chat_providers import ProviderCancelled
    from roagent.native_chat_loop import NativeChatEngine
    def forbidden(**_): raise AssertionError("must not start model")
    engine = NativeChatEngine(model_factory=forbidden, on_event=lambda *args: None)
    engine.cancel()
    with pytest.raises(ProviderCancelled):
        engine.generate(worktree=str(tmp_path), model="test/model", text="检查", history=[],
                        thread_id=None, on_thread=lambda _: None, on_delta=lambda _: None)
