"""Authoritative command and lifecycle boundary for RoAgent."""

from __future__ import annotations

import hashlib
import json
import sqlite3
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import uuid4

from .errors import (
    AgentNotFoundError,
    CommandConflictError,
    InvalidTransitionError,
    RuntimeInvariantError,
)
from .models import AgentState, CommandReceipt, Event, ManagedAgent
from .store import SQLiteStore

CommandEffect = Callable[[sqlite3.Connection], dict[str, Any]]


def _utc_now() -> str:
    return datetime.now(UTC).isoformat(timespec="microseconds")


def _canonical_json(value: dict[str, Any]) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def _payload_hash(payload: dict[str, Any]) -> str:
    return hashlib.sha256(_canonical_json(payload).encode("utf-8")).hexdigest()


class RuntimeCore:
    """The sole acceptance authority for durable runtime transitions."""

    def __init__(self, db_path: str | Path) -> None:
        self.store = SQLiteStore(db_path)

    def __enter__(self) -> RuntimeCore:
        return self

    def __exit__(self, exc_type: object, exc: object, traceback: object) -> None:
        self.close()

    def close(self) -> None:
        self.store.close()

    def create_agent(self, *, command_id: str, name: str) -> CommandReceipt:
        payload = {"name": name}

        def effect(connection: sqlite3.Connection) -> dict[str, Any]:
            agent_id = f"agent_{uuid4().hex}"
            now = _utc_now()
            connection.execute(
                "INSERT INTO agents(agent_id, name, state, created_at, updated_at) "
                "VALUES (?, ?, ?, ?, ?)",
                (agent_id, name, AgentState.CREATED.value, now, now),
            )
            self._append_event(
                connection,
                command_id=command_id,
                event_type="agent.created",
                aggregate_id=agent_id,
                payload={"name": name, "state": AgentState.CREATED.value},
            )
            return {"agent_id": agent_id, "state": AgentState.CREATED.value}

        return self._execute_command(
            command_id=command_id,
            kind="agent.create",
            target_id="agent:new",
            payload=payload,
            effect=effect,
        )

    def configure_agent(self, *, command_id: str, agent_id: str) -> CommandReceipt:
        return self._transition_agent(
            command_id=command_id,
            agent_id=agent_id,
            kind="agent.configure",
            allowed_from={AgentState.CREATED},
            next_state=AgentState.CONFIGURED,
            event_type="agent.configured",
        )

    def activate_agent(self, *, command_id: str, agent_id: str) -> CommandReceipt:
        return self._transition_agent(
            command_id=command_id,
            agent_id=agent_id,
            kind="agent.activate",
            allowed_from={AgentState.CONFIGURED},
            next_state=AgentState.ACTIVE,
            event_type="agent.activated",
        )

    def deactivate_agent(self, *, command_id: str, agent_id: str) -> CommandReceipt:
        return self._transition_agent(
            command_id=command_id,
            agent_id=agent_id,
            kind="agent.deactivate",
            allowed_from={AgentState.ACTIVE},
            next_state=AgentState.CONFIGURED,
            event_type="agent.deactivated",
        )

    def finalize_agent(self, *, command_id: str, agent_id: str) -> CommandReceipt:
        return self._transition_agent(
            command_id=command_id,
            agent_id=agent_id,
            kind="agent.finalize",
            allowed_from={AgentState.CREATED, AgentState.CONFIGURED},
            next_state=AgentState.FINALIZED,
            event_type="agent.finalized",
        )

    def get_agent(self, agent_id: str) -> ManagedAgent:
        row = self.store.connection.execute(
            "SELECT agent_id, name, state, created_at, updated_at FROM agents WHERE agent_id = ?",
            (agent_id,),
        ).fetchone()
        if row is None:
            raise AgentNotFoundError(agent_id)
        try:
            state = AgentState(row["state"])
        except ValueError as error:
            raise RuntimeInvariantError(
                f"agent {agent_id} has unknown state {row['state']!r}"
            ) from error
        return ManagedAgent(
            agent_id=row["agent_id"],
            name=row["name"],
            state=state,
            created_at=row["created_at"],
            updated_at=row["updated_at"],
        )

    def list_events(self, *, aggregate_id: str | None = None) -> list[Event]:
        if aggregate_id is None:
            rows = self.store.connection.execute(
                "SELECT event_id, event_type, aggregate_type, aggregate_id, command_id, "
                "causation_id, correlation_id, occurred_at, payload_json "
                "FROM events ORDER BY sequence"
            ).fetchall()
        else:
            rows = self.store.connection.execute(
                "SELECT event_id, event_type, aggregate_type, aggregate_id, command_id, "
                "causation_id, correlation_id, occurred_at, payload_json "
                "FROM events WHERE aggregate_id = ? ORDER BY sequence",
                (aggregate_id,),
            ).fetchall()
        return [
            Event(
                event_id=row["event_id"],
                event_type=row["event_type"],
                aggregate_type=row["aggregate_type"],
                aggregate_id=row["aggregate_id"],
                command_id=row["command_id"],
                causation_id=row["causation_id"],
                correlation_id=row["correlation_id"],
                occurred_at=row["occurred_at"],
                payload=json.loads(row["payload_json"]),
            )
            for row in rows
        ]

    def _transition_agent(
        self,
        *,
        command_id: str,
        agent_id: str,
        kind: str,
        allowed_from: set[AgentState],
        next_state: AgentState,
        event_type: str,
    ) -> CommandReceipt:
        def effect(connection: sqlite3.Connection) -> dict[str, Any]:
            row = connection.execute(
                "SELECT state FROM agents WHERE agent_id = ?", (agent_id,)
            ).fetchone()
            if row is None:
                raise AgentNotFoundError(agent_id)
            current = AgentState(row["state"])
            if current not in allowed_from:
                allowed = ", ".join(sorted(state.value for state in allowed_from))
                raise InvalidTransitionError(
                    f"cannot apply {kind} to {agent_id}: state={current.value}; allowed={allowed}"
                )
            now = _utc_now()
            connection.execute(
                "UPDATE agents SET state = ?, updated_at = ? WHERE agent_id = ?",
                (next_state.value, now, agent_id),
            )
            self._append_event(
                connection,
                command_id=command_id,
                event_type=event_type,
                aggregate_id=agent_id,
                payload={"from": current.value, "to": next_state.value},
            )
            return {"agent_id": agent_id, "state": next_state.value}

        return self._execute_command(
            command_id=command_id,
            kind=kind,
            target_id=agent_id,
            payload={},
            effect=effect,
        )

    def _execute_command(
        self,
        *,
        command_id: str,
        kind: str,
        target_id: str,
        payload: dict[str, Any],
        effect: CommandEffect,
    ) -> CommandReceipt:
        fingerprint = _payload_hash(payload)
        with self.store.transaction() as connection:
            existing = connection.execute(
                "SELECT kind, target_id, payload_hash FROM commands WHERE command_id = ?",
                (command_id,),
            ).fetchone()
            if existing is not None:
                if (
                    existing["kind"] != kind
                    or existing["target_id"] != target_id
                    or existing["payload_hash"] != fingerprint
                ):
                    raise CommandConflictError(
                        f"command_id {command_id!r} was reused with different semantics"
                    )
                receipt = connection.execute(
                    "SELECT status, result_json FROM command_receipts WHERE command_id = ?",
                    (command_id,),
                ).fetchone()
                if receipt is None:
                    raise RuntimeInvariantError(
                        f"accepted command {command_id!r} has no durable receipt"
                    )
                return CommandReceipt(
                    command_id=command_id,
                    status=receipt["status"],
                    replayed=True,
                    result=json.loads(receipt["result_json"]),
                )

            issued_at = _utc_now()
            connection.execute(
                "INSERT INTO commands(command_id, kind, target_id, payload_hash, issued_at) "
                "VALUES (?, ?, ?, ?, ?)",
                (command_id, kind, target_id, fingerprint, issued_at),
            )
            result = effect(connection)
            result_json = _canonical_json(result)
            connection.execute(
                "INSERT INTO command_receipts(command_id, status, result_json, completed_at) "
                "VALUES (?, ?, ?, ?)",
                (command_id, "succeeded", result_json, _utc_now()),
            )
            return CommandReceipt(
                command_id=command_id,
                status="succeeded",
                replayed=False,
                result=result,
            )

    def _append_event(
        self,
        connection: sqlite3.Connection,
        *,
        command_id: str,
        event_type: str,
        aggregate_id: str,
        payload: dict[str, Any],
    ) -> None:
        connection.execute(
            "INSERT INTO events(event_id, event_type, aggregate_type, aggregate_id, command_id, "
            "causation_id, correlation_id, occurred_at, payload_json) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                f"evt_{uuid4().hex}",
                event_type,
                "agent",
                aggregate_id,
                command_id,
                None,
                command_id,
                _utc_now(),
                _canonical_json(payload),
            ),
        )
