"""Durable, cross-process fencing for Orca worker-terminal release effects.

Committing the attempt BEFORE the external RPC means even a crash or transport
timeout cannot silently replay a possibly completed terminal close. Orca owns
the authoritative process result; this database is only RoAgent's retry fence.

Never store credentials, terminal output, command text, or system PIDs.
"""
from __future__ import annotations

import sqlite3
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path


class ReaperJournalError(RuntimeError):
    pass


class OrcaReleaseJournal:
    def __init__(self, path: Path):
        self.path = str(path)
        Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        with closing(self._connect()) as db:
            db.execute(
                """CREATE TABLE IF NOT EXISTS orca_worker_release_attempts(
                    dispatch_id TEXT PRIMARY KEY,
                    resource_id TEXT NOT NULL,
                    terminal_handle TEXT NOT NULL,
                    outcome TEXT NOT NULL,
                    attempted_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )"""
            )

    def _connect(self) -> sqlite3.Connection:
        db = sqlite3.connect(self.path, timeout=6, isolation_level=None)
        db.execute("PRAGMA busy_timeout=6000")
        return db

    def blocked(self) -> set[str]:
        try:
            with closing(self._connect()) as db:
                return {row[0] for row in db.execute(
                    "SELECT dispatch_id FROM orca_worker_release_attempts"
                )}
        except sqlite3.Error as exc:
            raise ReaperJournalError("reaper_journal_read_failed") from exc

    def claim(self, dispatch_id: str, resource_id: str, terminal_handle: str) -> bool:
        """Atomic claim shared by multiple API processes. A claim is never retried."""
        try:
            with closing(self._connect()) as db:
                db.execute("BEGIN IMMEDIATE")
                try:
                    existing = db.execute(
                        "SELECT 1 FROM orca_worker_release_attempts WHERE dispatch_id=?",
                        (dispatch_id,),
                    ).fetchone()
                    if existing is not None:
                        db.execute("COMMIT")
                        return False
                    now = datetime.now(UTC).isoformat()
                    db.execute(
                        """INSERT INTO orca_worker_release_attempts
                           (dispatch_id,resource_id,terminal_handle,
                            outcome,attempted_at,updated_at)
                           VALUES(?,?,?,'outcome_unknown',?,?)""",
                        (dispatch_id, resource_id, terminal_handle, now, now),
                    )
                    db.execute("COMMIT")
                    return True
                except BaseException:
                    db.execute("ROLLBACK")
                    raise
        except sqlite3.Error as exc:
            raise ReaperJournalError("reaper_journal_claim_failed") from exc

    def settle(self, dispatch_id: str, state: str) -> None:
        """Failure to record a result is uncertain, never grounds for another RPC."""
        valid = {
            "released", "already_released", "retained",
            "release_pending", "release_unknown", "unknown",
        }
        outcome = state if state in valid else "unknown"
        try:
            with closing(self._connect()) as db:
                db.execute(
                    """UPDATE orca_worker_release_attempts
                       SET outcome=?,updated_at=? WHERE dispatch_id=?""",
                    (outcome, datetime.now(UTC).isoformat(), dispatch_id),
                )
        except sqlite3.Error as exc:
            raise ReaperJournalError("reaper_journal_settle_failed") from exc

    def attention_count(self) -> int:
        """A released resource is fenced but does not need user attention."""
        try:
            with closing(self._connect()) as db:
                row = db.execute(
                    """SELECT COUNT(*) FROM orca_worker_release_attempts
                       WHERE outcome NOT IN ('released','already_released')"""
                ).fetchone()
                return int(row[0])
        except sqlite3.Error as exc:
            raise ReaperJournalError("reaper_journal_read_failed") from exc

    def latest(self) -> dict[str, str] | None:
        try:
            with closing(self._connect()) as db:
                row = db.execute(
                    """SELECT dispatch_id,outcome,updated_at
                       FROM orca_worker_release_attempts
                       ORDER BY attempted_at DESC LIMIT 1"""
                ).fetchone()
                return (
                    {
                        "dispatch_id": row[0],
                        "state": row[1],
                        "observed_at": row[2],
                    }
                    if row else None
                )
        except sqlite3.Error as exc:
            raise ReaperJournalError("reaper_journal_read_failed") from exc
