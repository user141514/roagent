"""A disposable Electron-only Codex Chat test host.

No production credentials, no live models and no external service calls.
This host is selected only by the test-mode Electron main process with a
temporary DB and an explicit qa flag; the production host is unchanged.
"""
from __future__ import annotations

import argparse
import sys
import threading
import time
from pathlib import Path

import uvicorn

from roagent import api
from roagent.api import create_app


class QaCodexAccount:
    def account(self, refresh: bool = False):
        del refresh
        return {
            "installed": True,
            "status": "logged_in",
            "auth_mode": "chatgpt",
            "observed_at": "2026-10-13T00:00:00+00:00",
            "reason": None,
        }

    def login_state(self):
        return {"status": "idle", "started_at": None, "reason": None}

    def models(self):
        return {
            "models": [{
                "id": "gpt-5.6-luna", "display_name": "QA Codex",
                "is_default": True,
            }],
            "observed_at": "2026-10-13T00:00:00+00:00",
            "truncated": False,
        }

    def close(self):
        pass


class QaCodexProvider:
    def generate(
        self, *, model, text, history, thread_id, on_delta, on_thread, worktree,
    ):
        del thread_id, on_thread, worktree
        if model != "codex/gpt-5.6-luna":
            raise ValueError("Unexpected QA model")
        if text == "ELECTRON_SEND_ONE":
            reply = "ELECTRON_QA_REPLY_ONE"
        elif text == "ELECTRON_SEND_TWO":
            if not any(
                x["role"] == "assistant" and x["content"] == "ELECTRON_QA_REPLY_ONE"
                for x in history
            ):
                raise ValueError("Second Turn was missing verified assistant history")
            reply = "ELECTRON_QA_REPLY_TWO"
        else:
            raise ValueError("Unexpected QA prompt")
        on_delta(reply[:10])
        time.sleep(1.1)
        on_delta(reply[10:])
        return reply


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, required=True)
    parser.add_argument("--db", type=Path, required=True)
    args = parser.parse_args()
    args.db.parent.mkdir(parents=True, exist_ok=True)
    api.CodexAuthManager = QaCodexAccount
    server = uvicorn.Server(uvicorn.Config(
        create_app(args.db, chat_provider_factory=lambda _: QaCodexProvider()),
        host="127.0.0.1", port=args.port, log_level="error", access_log=False,
    ))

    def watch_owner():
        sys.stdin.buffer.readline()
        server.should_exit = True

    threading.Thread(target=watch_owner, daemon=True).start()
    server.run()


if __name__ == "__main__":
    main()
