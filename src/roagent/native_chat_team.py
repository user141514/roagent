"""Bounded native delegation. No external scheduler and no recursive fan-out."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from typing import Any
from uuid import uuid4

from .chat_providers import ProviderCancelled, ProviderError, ProviderOutcomeUnknown


def delegate(engine: Any, parent: str, grandparent: str | None,
             workspace: str, model: str, args: dict) -> dict:
    if grandparent is not None or not engine.allow_delegation:
        return {"ok": False, "error": "delegation_not_allowed"}
    tasks = args.get("tasks")
    if args.keys() != {"tasks"} or not isinstance(tasks, list) or not 1 <= len(tasks) <= 2:
        return {"ok": False, "error": "invalid_delegation"}
    for task in tasks:
        if (not isinstance(task, dict) or task.keys() != {"name", "objective"} or
                not isinstance(task["name"], str) or not 1 <= len(task["name"]) <= 80 or
                not isinstance(task["objective"], str) or not 1 <= len(task["objective"]) <= 3000):
            return {"ok": False, "error": "invalid_delegation"}
    with engine._lock:
        engine._check()
        if engine._children + len(tasks) > 2:
            return {"ok": False, "error": "child_budget_exceeded"}
        engine._children += len(tasks)

    def child(task: dict) -> dict:
        identifier = "child_" + uuid4().hex
        try:
            return {"ok": True, **engine._agent(
                identifier, parent, task["name"], workspace, model, task["objective"], [],
                lambda text: engine.on_event("agent.delta", {"agent_id": identifier, "text": text}),
            )}
        except ProviderCancelled:
            raise
        except (ProviderError, ProviderOutcomeUnknown) as error:
            return {"ok": False, "agent_id": identifier, "partial": True,
                    "error": getattr(error, "code", "outcome_unknown")}

    with ThreadPoolExecutor(max_workers=2, thread_name_prefix="RoAgentChild") as pool:
        results = list(pool.map(child, tasks))
    engine._check()
    return {"ok": all(r["ok"] for r in results), "children": results,
            "partial": any(r.get("partial") or not r["ok"] for r in results),
            "evidence_ids": [e for r in results for e in r.get("evidence_ids", [])]}
