"""Durable Chat -> Work proposals, separate from Runtime Task authority.

A Handoff is a locally created operator proposal. It neither starts an agent
nor becomes a Runtime ActionTask. "reviewed" is a human-attested observation,
not evidence of automated task success.
"""
from __future__ import annotations

import sqlite3
from contextlib import closing, contextmanager
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4


class HandoffError(ValueError):
    pass


def _now() -> str:
    return datetime.now(UTC).isoformat()


class WorkHandoffs:
    def __init__(self, path: Path):
        self.path = str(path)
        Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        with closing(self._db()) as db:
            db.executescript(
                """CREATE TABLE IF NOT EXISTS studio_work_handoffs (
                    id TEXT PRIMARY KEY,
                    request_id TEXT NOT NULL,
                    worktree TEXT NOT NULL,
                    source_conversation_id TEXT,
                    source_turn_id TEXT,
                    task_text TEXT NOT NULL,
                    status TEXT NOT NULL CHECK (
                        status IN ('prepared','attached','reviewed','abandoned')
                    ),
                    terminal_id TEXT,
                    previous_terminal_id TEXT,
                    terminal_lost_at TEXT,
                    review_note TEXT,
                    output_sha256 TEXT,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    UNIQUE(worktree,request_id)
                );
                CREATE INDEX IF NOT EXISTS idx_studio_handoff_worktree
                ON studio_work_handoffs(worktree,updated_at);"""
            )
            columns = {
                row["name"] for row in db.execute(
                    "PRAGMA table_info(studio_work_handoffs)"
                )
            }
            for field in ("previous_terminal_id", "terminal_lost_at", "source_turn_id"):
                if field not in columns:
                    db.execute(
                        f"ALTER TABLE studio_work_handoffs ADD COLUMN {field} TEXT"
                    )
        # This owner begins with zero live PTYs. Never present an attachment
        # from a dead API process as if it were an existing terminal.
        self.reconcile_live_terminals(set())

    def _db(self):
        db = sqlite3.connect(self.path, timeout=8, isolation_level=None)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA busy_timeout=8000")
        return db

    @contextmanager
    def _tx(self):
        with closing(self._db()) as db:
            db.execute("BEGIN IMMEDIATE")
            try:
                yield db
                db.execute("COMMIT")
            except BaseException:
                db.execute("ROLLBACK")
                raise

    @staticmethod
    def _view(row):
        return dict(row)

    def create(
        self, *, worktree: str, task_text: str, request_id: str,
        source_conversation_id: str | None = None,
        source_turn_id: str | None = None,
    ) -> dict:
        if not 1 <= len(task_text.strip()) <= 4000:
            raise HandoffError("工作交接目标必须为 1–4000 字符")
        if not 8 <= len(request_id) <= 128:
            raise HandoffError("交接请求标识无效")
        if len(worktree) > 2048 or not worktree.strip():
            raise HandoffError("工作树路径无效")
        if source_conversation_id is not None and (
            len(source_conversation_id) > 90 or not source_conversation_id
        ):
            raise HandoffError("来源对话 ID 无效")
        if source_turn_id is not None and (
            source_conversation_id is None or not 1 <= len(source_turn_id) <= 90
        ):
            raise HandoffError("交接来源回合必须绑定来源对话")
        with self._tx() as db:
            row = db.execute(
                "SELECT * FROM studio_work_handoffs WHERE worktree=? AND request_id=?",
                (worktree, request_id),
            ).fetchone()
            if row is not None:
                if (
                    row["task_text"] != task_text.strip()
                    or row["source_conversation_id"] != source_conversation_id
                    or row["source_turn_id"] != source_turn_id
                ):
                    raise HandoffError("相同交接请求 ID 不能映射到不同任务")
                return self._view(row)
            handoff_id = "handoff_" + uuid4().hex
            timestamp = _now()
            db.execute(
                """INSERT INTO studio_work_handoffs
                (id,request_id,worktree,source_conversation_id,source_turn_id,task_text,
                 status,created_at,updated_at)
                 VALUES(?,?,?,?,?,?,'prepared',?,?)""",
                (handoff_id, request_id, worktree, source_conversation_id,
                 source_turn_id, task_text.strip(), timestamp, timestamp),
            )
            return self._view(
                db.execute("SELECT * FROM studio_work_handoffs WHERE id=?", (handoff_id,))
                .fetchone()
            )

    def get(self, handoff_id: str) -> dict:
        with closing(self._db()) as db:
            row = db.execute(
                "SELECT * FROM studio_work_handoffs WHERE id=?", (handoff_id,),
            ).fetchone()
            if row is None:
                raise HandoffError("交接单不存在")
            return self._view(row)

    def list(self, worktree: str) -> list[dict]:
        with closing(self._db()) as db:
            rows = db.execute(
                """SELECT * FROM studio_work_handoffs WHERE worktree=?
                ORDER BY updated_at DESC,id DESC LIMIT 30""", (worktree,),
            ).fetchall()
            return [self._view(row) for row in rows]

    def list_recent(self, *, limit: int = 40) -> list[dict]:
        """Read only. Observers must not reconcile PTY ownership or alter status."""
        with closing(self._db()) as db:
            rows = db.execute(
                """SELECT * FROM studio_work_handoffs
                   ORDER BY updated_at DESC,id DESC LIMIT ?""", (min(max(limit, 1), 80),),
            ).fetchall()
            return [self._view(row) for row in rows]

    def reconcile_live_terminals(self, owned_ids: set[str]) -> int:
        """Requeue only handoffs whose referenced PTY is no longer owned.

        Keep the previous terminal identity as provenance. This is NOT a
        claim that a detached terminal was successfully stopped or restored.
        """
        changed = 0
        with self._tx() as db:
            attached = db.execute(
                """SELECT id,terminal_id FROM studio_work_handoffs
                   WHERE status='attached'"""
            ).fetchall()
            for row in attached:
                if row["terminal_id"] in owned_ids:
                    continue
                stamp = _now()
                db.execute(
                    """UPDATE studio_work_handoffs
                       SET status='prepared',
                           previous_terminal_id=terminal_id,
                           terminal_id=NULL,
                           terminal_lost_at=?,
                           updated_at=?
                       WHERE id=? AND status='attached'""",
                    (stamp, stamp, row["id"]),
                )
                changed += 1
        return changed

    def attach(self, handoff_id: str, *, terminal_id: str, worktree: str) -> dict:
        with self._tx() as db:
            row = db.execute(
                "SELECT * FROM studio_work_handoffs WHERE id=?", (handoff_id,),
            ).fetchone()
            if row is None:
                raise HandoffError("交接单不存在")
            if row["worktree"] != worktree:
                raise HandoffError("终端与交接工作树不一致")
            if row["status"] == "attached" and row["terminal_id"] == terminal_id:
                return self._view(row)
            if row["status"] != "prepared":
                raise HandoffError("交接单已绑定终端或已经审查")
            if not terminal_id.startswith("term_") or len(terminal_id) > 80:
                raise HandoffError("终端标识无效")
            db.execute(
                """UPDATE studio_work_handoffs
                SET status='attached',terminal_id=?,updated_at=? WHERE id=?""",
                (terminal_id, _now(), handoff_id),
            )
            return self._view(
                db.execute("SELECT * FROM studio_work_handoffs WHERE id=?", (handoff_id,))
                .fetchone()
            )

    def review(
        self, handoff_id: str, *, terminal_id: str, note: str,
        output_sha256: str,
    ) -> dict:
        if not 15 <= len(note.strip()) <= 1000:
            raise HandoffError("验收说明必须为 15–1000 字符")
        if len(output_sha256) != 64 or any(c not in "0123456789abcdef" for c in output_sha256):
            raise HandoffError("终端输出校验值无效")
        with self._tx() as db:
            row = db.execute(
                "SELECT * FROM studio_work_handoffs WHERE id=?", (handoff_id,),
            ).fetchone()
            if row is None:
                raise HandoffError("交接单不存在")
            if row["status"] == "reviewed":
                if row["terminal_id"] == terminal_id and row["review_note"] == note.strip():
                    return self._view(row)
                raise HandoffError("已审查记录不可覆盖")
            if row["status"] != "attached" or row["terminal_id"] != terminal_id:
                raise HandoffError("交接必须先附着指定终端")
            db.execute(
                """UPDATE studio_work_handoffs
                SET status='reviewed',review_note=?,output_sha256=?,updated_at=? WHERE id=?""",
                (note.strip(), output_sha256, _now(), handoff_id),
            )
            return self._view(
                db.execute("SELECT * FROM studio_work_handoffs WHERE id=?", (handoff_id,))
                .fetchone()
            )
