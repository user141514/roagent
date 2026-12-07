"""Disposable, synthetic Codex Chat lifecycle UI server.

No real login, account mutation, model calls, or production DB.
"""
from __future__ import annotations
import os
import tempfile
from pathlib import Path
import uvicorn
from roagent import api
from roagent.api import create_app
from roagent.chat_providers import ProviderCancelled, ProviderOutcomeUnknown
import threading
import time


class StubCodexAuth:
    def account(self, refresh=False):
        return {
            "installed": True, "status": "logged_in", "auth_mode": "chatgpt",
            "observed_at": "2026-10-13T00:00:00Z", "reason": None,
        }

    def models(self):
        return {"models": [
            {"id": "gpt-5.6-luna", "display_name": "GPT-5.6 Luna", "is_default": True},
            {"id": "gpt-6-sol", "display_name": "GPT-6 Sol", "is_default": False},
        ], "observed_at": "2026-10-13T00:00:00Z", "truncated": False}

    def login_state(self):
        return {"status": "idle", "started_at": None, "reason": None}

    def close(self):
        pass


class BoundedFakeCodex:
    def __init__(self):
        self.stop_signal = threading.Event()

    def generate(self, *, model, text, history, on_delta, **kwargs):
        assert model == "codex/gpt-5.6-luna", model
        if os.environ.get("ROAGENT_QA_SYNTHETIC_CODEX_SEND") == "1":
            if text == "SEND_ONE":
                reply = "LOCAL_CODEX_SEND_REPLY_ONE"
            elif text == "SEND_TWO":
                if not any(
                    item.get("role") == "assistant"
                    and item.get("content") == "LOCAL_CODEX_SEND_REPLY_ONE"
                    for item in history
                ):
                    raise ValueError("Second model message was missing the first reply")
                reply = "LOCAL_CODEX_SEND_REPLY_TWO"
            else:
                raise ValueError("Unexpected synthetic QA Chat message")
            split = 13
            on_delta(reply[:split])
            time.sleep(1.1)
            on_delta(reply[split:])
            return reply
        if not self.stop_signal.wait(50):
            raise ProviderOutcomeUnknown()
        raise ProviderCancelled()

    def cancel(self):
        self.stop_signal.set()

    def close(self):
        self.stop_signal.set()


def main():
    with tempfile.TemporaryDirectory(prefix="roagent-synthetic-codex-ui-") as directory:
        os.environ["ROAGENT_PRIVATE_STATE_DIR"] = str(Path(directory) / "private")
        api.CodexAuthManager = StubCodexAuth
        app = create_app(Path(directory) / "runtime.sqlite3",
                         chat_provider_factory=lambda provider: BoundedFakeCodex())
        uvicorn.run(app, host="127.0.0.1", port=8000,
                    log_level="error", access_log=False)


if __name__ == "__main__":
    main()
