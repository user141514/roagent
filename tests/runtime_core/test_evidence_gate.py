from __future__ import annotations

import pytest

from roagent.runtime_core.errors import EvidenceError
from roagent.runtime_core.models import ObservationClass, TaskState
from roagent.runtime_core.runtime import RuntimeCore


def test_reported_evidence_cannot_finalize_task(tmp_path):
    with RuntimeCore(tmp_path / "runtime.sqlite3") as runtime:
        created = runtime.create_agent(command_id="agent-create", name="worker")
        agent_id = created.result["agent_id"]
        runtime.configure_agent(command_id="agent-configure", agent_id=agent_id)
        runtime.activate_agent(command_id="agent-activate", agent_id=agent_id)
        task_id = runtime.create_task(
            command_id="task-create",
            agent_id=agent_id,
            title="verify evidence gate",
        ).result["task_id"]
        runtime.start_task(command_id="task-start", task_id=task_id)
        reported = runtime.record_observation(
            command_id="reported-result",
            classification=ObservationClass.REPORTED,
            source="agent-text",
            kind="adapter.result",
            subject_id=task_id,
            value={"summary": "reported completion"},
        )
        before = runtime.list_events()

        with pytest.raises(EvidenceError):
            runtime.succeed_task(
                command_id="invalid-success",
                task_id=task_id,
                result={"summary": "reported completion"},
                evidence_observation_id=reported.result["observation_id"],
            )

        assert runtime.get_task(task_id).state is TaskState.RUNNING
        assert runtime.list_events() == before
