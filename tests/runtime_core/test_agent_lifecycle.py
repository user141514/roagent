from __future__ import annotations

import pytest

from roagent.runtime_core.errors import CommandConflictError, InvalidTransitionError
from roagent.runtime_core.models import AgentState
from roagent.runtime_core.runtime import RuntimeCore


def test_agent_lifecycle_is_authoritative_and_survives_restart(tmp_path):
    db_path = tmp_path / "runtime.sqlite3"

    with RuntimeCore(db_path) as runtime:
        created = runtime.create_agent(command_id="cmd-create", name="alpha")
        agent_id = created.result["agent_id"]
        assert created.replayed is False

        runtime.configure_agent(command_id="cmd-configure", agent_id=agent_id)
        activated = runtime.activate_agent(command_id="cmd-activate", agent_id=agent_id)

        assert activated.replayed is False
        assert runtime.get_agent(agent_id).state is AgentState.ACTIVE
        assert [event.event_type for event in runtime.list_events(aggregate_id=agent_id)] == [
            "agent.created",
            "agent.configured",
            "agent.activated",
        ]

    with RuntimeCore(db_path) as reopened:
        assert reopened.get_agent(agent_id).state is AgentState.ACTIVE
        before = reopened.list_events(aggregate_id=agent_id)

        replay = reopened.activate_agent(command_id="cmd-activate", agent_id=agent_id)

        assert replay.replayed is True
        assert replay.result == activated.result
        assert reopened.list_events(aggregate_id=agent_id) == before


def test_same_command_id_with_different_payload_is_rejected(tmp_path):
    db_path = tmp_path / "runtime.sqlite3"

    with RuntimeCore(db_path) as runtime:
        runtime.create_agent(command_id="cmd-create", name="alpha")
        before = runtime.list_events()

        with pytest.raises(CommandConflictError):
            runtime.create_agent(command_id="cmd-create", name="beta")

        assert runtime.list_events() == before


def test_invalid_agent_transition_has_no_effect(tmp_path):
    db_path = tmp_path / "runtime.sqlite3"

    with RuntimeCore(db_path) as runtime:
        created = runtime.create_agent(command_id="cmd-create", name="alpha")
        agent_id = created.result["agent_id"]
        before = runtime.list_events(aggregate_id=agent_id)

        with pytest.raises(InvalidTransitionError):
            runtime.activate_agent(command_id="cmd-invalid-activate", agent_id=agent_id)

        assert runtime.get_agent(agent_id).state is AgentState.CREATED
        assert runtime.list_events(aggregate_id=agent_id) == before
