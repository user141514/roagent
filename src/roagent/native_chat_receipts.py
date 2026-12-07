"""Native tool receipts through the existing ChatRuntime transaction owner."""
from __future__ import annotations

import hashlib
import json
from typing import Any

from .chat_providers import ProviderCancelled, ProviderOutcomeUnknown

SCHEMA = """
CREATE TABLE IF NOT EXISTS chat_tool_receipts (
  turn_id TEXT NOT NULL REFERENCES chat_turns(id),
  agent_id TEXT NOT NULL,
  call_id TEXT NOT NULL,
  fingerprint TEXT NOT NULL,
  tool_name TEXT NOT NULL,
  state TEXT NOT NULL,
  result_json TEXT,
  PRIMARY KEY (turn_id, agent_id, call_id)
);
"""


class NativeReceipts:
    def __init__(self, owner: Any, conversation: str, turn: str):
        self.owner, self.conversation, self.turn = owner, conversation, turn

    def event(self, kind: str, data: dict) -> None:
        # Only the runtime's structured event producer enters this path.
        if len(json.dumps(data, ensure_ascii=False)) > 120000:
            raise ValueError("native_event_too_large")
        with self.owner._tx() as db:
            row = db.execute("SELECT status FROM chat_turns WHERE id=?", (self.turn,)).fetchone()
            if row and row["status"] in ("running", "cancelling"):
                self.owner._event(db, self.conversation, self.turn, kind, data=data)

    def perform(self, agent: str, call: str, name: str, args: dict, execute: Any) -> dict:
        fingerprint = hashlib.sha256(json.dumps([name, args], sort_keys=True,
                                               ensure_ascii=False).encode("utf8")).hexdigest()
        identity = (self.turn, agent, call)
        with self.owner._tx() as db:
            row = db.execute(
                "SELECT * FROM chat_tool_receipts "
                "WHERE turn_id=? AND agent_id=? AND call_id=?", identity,
            ).fetchone()
            if row:
                if row["fingerprint"] != fingerprint or row["state"] != "completed":
                    raise ProviderOutcomeUnknown()
                return json.loads(row["result_json"])
            state = db.execute("SELECT status FROM chat_turns WHERE id=?", (self.turn,)).fetchone()
            if not state or state["status"] != "running":
                raise ProviderCancelled()
            db.execute(
                "INSERT INTO chat_tool_receipts "
                "(turn_id,agent_id,call_id,fingerprint,tool_name,state) "
                "VALUES(?,?,?,?,?,'started')", (*identity, fingerprint, name),
            )
        try:
            result = execute()
            encoded = json.dumps(result, ensure_ascii=False)
            if len(encoded) > 100000:
                raise ValueError("native_result_too_large")
            with self.owner._tx() as db:
                state = db.execute(
                    "SELECT status FROM chat_turns WHERE id=?", (self.turn,),
                ).fetchone()
                if not state or state["status"] != "running":
                    raise ProviderCancelled()
                db.execute("UPDATE chat_tool_receipts SET state='completed',result_json=? "
                           "WHERE turn_id=? AND agent_id=? AND call_id=? AND state='started'",
                           (encoded, *identity))
            return result
        except BaseException:
            with self.owner._tx() as db:
                db.execute(
                    "UPDATE chat_tool_receipts SET state='unknown' "
                    "WHERE turn_id=? AND agent_id=? AND call_id=? AND state='started'", identity,
                )
            raise
