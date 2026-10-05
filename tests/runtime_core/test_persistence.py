from __future__ import annotations

import sqlite3

from roagent.runtime_core.models import AgentState
from roagent.runtime_core.runtime import RuntimeCore


def test_runtime_database_bootstraps_idempotently_and_uses_wal(tmp_path):
    db_path = tmp_path / "runtime.sqlite3"

    with RuntimeCore(db_path):
        pass
    with RuntimeCore(db_path):
        pass

    with sqlite3.connect(db_path) as connection:
        journal_mode = connection.execute("PRAGMA journal_mode").fetchone()[0]
        user_version = connection.execute("PRAGMA user_version").fetchone()[0]
        tables = {
            row[0]
            for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
            ).fetchall()
        }

    assert journal_mode.lower() == "wal"
    assert user_version == 2
    assert {
        "agents",
        "commands",
        "command_receipts",
        "events",
        "tasks",
        "resources",
        "resource_claims",
        "observations",
        "task_feedback",
    } <= tables


def test_v1_database_upgrades_to_v2_without_losing_agent(tmp_path):
    db_path = tmp_path / "runtime.sqlite3"
    with sqlite3.connect(db_path) as connection:
        connection.executescript(
            """
            CREATE TABLE agents (
                agent_id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                state TEXT NOT NULL,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );
            CREATE TABLE commands (
                command_id TEXT PRIMARY KEY,
                kind TEXT NOT NULL,
                target_id TEXT NOT NULL,
                payload_hash TEXT NOT NULL,
                issued_at TEXT NOT NULL
            );
            CREATE TABLE command_receipts (
                command_id TEXT PRIMARY KEY,
                status TEXT NOT NULL,
                result_json TEXT NOT NULL,
                completed_at TEXT NOT NULL
            );
            CREATE TABLE events (
                sequence INTEGER PRIMARY KEY AUTOINCREMENT,
                event_id TEXT NOT NULL UNIQUE,
                event_type TEXT NOT NULL,
                aggregate_type TEXT NOT NULL,
                aggregate_id TEXT NOT NULL,
                command_id TEXT NOT NULL,
                causation_id TEXT,
                correlation_id TEXT,
                occurred_at TEXT NOT NULL,
                payload_json TEXT NOT NULL
            );
            PRAGMA user_version = 1;
            """
        )
        connection.execute(
            "INSERT INTO agents(agent_id, name, state, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, ?)",
            (
                "agent_legacy",
                "legacy",
                "active",
                "2026-10-05T00:00:00+00:00",
                "2026-10-05T00:00:00+00:00",
            ),
        )

    with RuntimeCore(db_path) as runtime:
        assert runtime.get_agent("agent_legacy").state is AgentState.ACTIVE
        task = runtime.create_task(
            command_id="upgrade-task",
            agent_id="agent_legacy",
            title="prove additive migration",
        )
        assert task.result["state"] == "pending"
        assert runtime.store.connection.execute("PRAGMA user_version").fetchone()[0] == 2
