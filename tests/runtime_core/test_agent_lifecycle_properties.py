from __future__ import annotations

from pathlib import Path
from tempfile import TemporaryDirectory

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from roagent.runtime_core.errors import InvalidTransitionError
from roagent.runtime_core.models import AgentState
from roagent.runtime_core.runtime import RuntimeCore

OPERATIONS = ("configure", "activate", "deactivate", "finalize")
TRANSITIONS = {
    AgentState.CREATED: {
        "configure": AgentState.CONFIGURED,
        "finalize": AgentState.FINALIZED,
    },
    AgentState.CONFIGURED: {
        "activate": AgentState.ACTIVE,
        "finalize": AgentState.FINALIZED,
    },
    AgentState.ACTIVE: {
        "deactivate": AgentState.CONFIGURED,
    },
    AgentState.FINALIZED: {},
}


@settings(deadline=None)
@given(st.lists(st.sampled_from(OPERATIONS), min_size=1, max_size=20))
def test_agent_lifecycle_matches_reference_state_machine(operations):
    with (
        TemporaryDirectory() as directory,
        RuntimeCore(Path(directory) / "runtime.sqlite3") as runtime,
    ):
        created = runtime.create_agent(command_id="create", name="worker")
        agent_id = created.result["agent_id"]
        model_state = AgentState.CREATED

        for index, operation in enumerate(operations):
            command_id = f"step-{index}-{operation}"
            call = getattr(runtime, f"{operation}_agent")
            next_state = TRANSITIONS[model_state].get(operation)

            if next_state is None:
                with pytest.raises(InvalidTransitionError):
                    call(command_id=command_id, agent_id=agent_id)
            else:
                call(command_id=command_id, agent_id=agent_id)
                model_state = next_state

            assert runtime.get_agent(agent_id).state is model_state
