from __future__ import annotations

import sqlite3

from roagent.runtime_core.runtime import RuntimeCore


def test_runtime_database_bootstraps_idempotently_and_uses_wal(tmp_path):
    db_path = tmp_path / "runtime.sqlite3"

    with RuntimeCore(db_path) as runtime:
        assert runtime.schema_version == 3
    with RuntimeCore(db_path) as runtime:
        assert runtime.schema_version == 3

    with sqlite3.connect(db_path) as connection:
        journal_mode = connection.execute("PRAGMA journal_mode").fetchone()[0]
        user_version = connection.execute("PRAGMA user_version").fetchone()[0]
        tables = {
            row[0]
            for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
            ).fetchall()
        }
        task_columns = {
            row[1] for row in connection.execute("PRAGMA table_info(tasks)").fetchall()
        }
        observation_columns = {
            row[1]
            for row in connection.execute("PRAGMA table_info(observations)").fetchall()
        }

    assert journal_mode.lower() == "wal"
    assert user_version == 3
    assert {
        "agents",
        "goals",
        "artifacts",
        "commands",
        "command_receipts",
        "events",
        "tasks",
        "resources",
        "resource_claims",
        "observations",
        "task_feedback",
    } <= tables
    assert "incarnation_id" in task_columns
    assert "goal_id" in task_columns
    assert "incarnation_id" in observation_columns
