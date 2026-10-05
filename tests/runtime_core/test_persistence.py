from __future__ import annotations

import sqlite3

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
    assert user_version == 1
    assert {"agents", "commands", "command_receipts", "events"} <= tables
