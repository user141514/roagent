from __future__ import annotations

import pytest

from roagent.runtime_core.errors import ResourceConflictError
from roagent.runtime_core.runtime import RuntimeCore


def _active_agent(runtime: RuntimeCore) -> str:
    created = runtime.create_agent(command_id="cmd-agent-create", name="worker")
    agent_id = created.result["agent_id"]
    runtime.configure_agent(command_id="cmd-agent-configure", agent_id=agent_id)
    runtime.activate_agent(command_id="cmd-agent-activate", agent_id=agent_id)
    return agent_id


def test_exclusive_resource_claim_rejects_second_owner_without_side_effect(tmp_path):
    with RuntimeCore(tmp_path / "runtime.sqlite3") as runtime:
        agent_id = _active_agent(runtime)
        task_a = runtime.create_task(
            command_id="cmd-task-a",
            agent_id=agent_id,
            title="task a",
        ).result["task_id"]
        task_b = runtime.create_task(
            command_id="cmd-task-b",
            agent_id=agent_id,
            title="task b",
        ).result["task_id"]
        resource_id = runtime.create_resource(
            command_id="cmd-resource",
            kind="worktree",
            locator="E:/roagent",
        ).result["resource_id"]

        runtime.claim_resource(
            command_id="cmd-claim-a",
            resource_id=resource_id,
            owner_task_id=task_a,
        )
        before = runtime.list_events()

        with pytest.raises(ResourceConflictError):
            runtime.claim_resource(
                command_id="cmd-claim-b",
                resource_id=resource_id,
                owner_task_id=task_b,
            )

        assert runtime.list_events() == before
        active = runtime.list_active_resource_claims(resource_id)
        assert len(active) == 1
        assert active[0].owner_task_id == task_a
