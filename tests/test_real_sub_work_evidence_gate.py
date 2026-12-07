"""Reject false-positive multi-agent acceptance when only the main agent worked."""
from __future__ import annotations

import importlib.util
from pathlib import Path

source = Path(__file__).resolve().parents[1] / "scripts" / "qa_real_roagent_chat_work.py"
spec = importlib.util.spec_from_file_location("real_sub_acceptance_gate", source)
assert spec and spec.loader
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
evaluate_real_sub_evidence = module.evaluate_real_sub_evidence


def event(kind: str, **data: object) -> dict:
    return {"kind": kind, "data": data}


def test_started_but_failed_children_are_not_considered_successful():
    events = [
        event("agent.started", agent_id="child_a", parent_agent_id="main"),
        event("agent.started", agent_id="child_b", parent_agent_id="main"),
        event("model.started", agent_id="child_a"),
        event("model.started", agent_id="child_b"),
        event("agent.failed", agent_id="child_a", error_code="budget_exceeded"),
        event("agent.failed", agent_id="child_b", error_code="budget_exceeded"),
        event("tool.completed", agent_id="main", name="read_workspace_file",
              result={"ok": True, "evidence_id": "main_only"}),
        event("agent.completed", agent_id="main", partial=True),
    ]
    proof = evaluate_real_sub_evidence(events)
    assert proof["started"] == 2
    assert proof["successful"] == 0
    assert proof["failed"] == 2
    assert not proof["passed"]


def test_one_successful_child_plus_one_failed_is_partial_not_full():
    events = [
        event("agent.started", agent_id="child_a", parent_agent_id="main"),
        event("agent.started", agent_id="child_b", parent_agent_id="main"),
        event("agent.completed", agent_id="child_a", parent_agent_id="main",
              partial=False, evidence_ids=["ev_a"]),
        event("tool.completed", agent_id="child_a", name="read_workspace_file",
              result={"ok": True, "evidence_id": "ev_a"}),
        event("agent.failed", agent_id="child_b", error_code="budget_exceeded"),
    ]
    assert not evaluate_real_sub_evidence(events)["passed"]


def test_only_two_completed_evidence_bearing_subtasks_with_successful_delegate_pass():
    events = [
        event("agent.started", agent_id="child_a", parent_agent_id="main"),
        event("agent.started", agent_id="child_b", parent_agent_id="main"),
        event("model.started", agent_id="child_a"),
        event("model.started", agent_id="child_b"),
        event("tool.completed", agent_id="child_a", name="read_workspace_file",
              result={"ok": True, "evidence_id": "ev_a"}),
        event("tool.completed", agent_id="child_b", name="read_workspace_file",
              result={"ok": True, "evidence_id": "ev_b"}),
        event("agent.completed", agent_id="child_a", parent_agent_id="main",
              evidence_ids=["ev_a"], partial=False),
        event("agent.completed", agent_id="child_b", parent_agent_id="main",
              evidence_ids=["ev_b"], partial=False),
        event("tool.completed", agent_id="main", name="delegate", result={
            "ok": True, "partial": False, "children": [
                {"agent_id": "child_a", "ok": True, "partial": False},
                {"agent_id": "child_b", "ok": True, "partial": False},
            ],
        }),
    ]
    proof = evaluate_real_sub_evidence(events)
    assert proof["passed"]
    assert proof["started"] == 2
    assert proof["successful"] == 2
    assert proof["failed"] == 0
    assert proof["evidence_count"] == 2
