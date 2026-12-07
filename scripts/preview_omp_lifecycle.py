"""Disposable RoAgent UI acceptance host for Chat Stop.

No OMP credentials, real model network requests or production databases.
UI exercises the actual FastAPI/SQLite/React lifecycle with an owned,
synthetic provider which acknowledges explicit cancellation.
"""
from __future__ import annotations

import os
import tempfile
import threading
from pathlib import Path

import uvicorn

from roagent import api
from roagent.api import create_app
from roagent.chat_providers import ProviderCancelled, ProviderOutcomeUnknown


class SyntheticProvider:
    def __init__(self):
        self._cancel = threading.Event()

    def generate(self, *, on_delta, **kwargs):
        # No completion until explicitly stopped; provides a deterministic
        # long-running turn for UI stop and reload acceptance.
        if not self._cancel.wait(timeout=60):
            raise ProviderOutcomeUnknown()
        raise ProviderCancelled()

    def cancel(self):
        self._cancel.set()

    def close(self):
        self._cancel.set()


class SyntheticOmpAuth:
    def providers(self):
        return {
            "installed": True,
            "reachable": True,
            "providers": [{"id": "synthetic", "name": "Synthetic Provider",
                           "available": True, "authenticated": True}],
            "observed_at": "2026-10-13T00:00:00+00:00",
            "reason": None,
        }

    def models(self):
        return {
            "current": {"provider": "synthetic", "id": "no-network"},
            "models": [{"provider": "synthetic", "id": "no-network"}],
            "truncated": False,
            "observed_at": "2026-10-13T00:00:00+00:00",
        }

    def state(self):
        return {
            "status": "idle", "provider_id": None,
            "started_at": None, "reason": None,
            "authorization_url": None, "input_title": None,
        }

    def close(self):
        pass


def main():
    with tempfile.TemporaryDirectory(prefix="roagent-omp-stop-ui-") as path:
        folder = Path(path)
        os.environ["ROAGENT_PRIVATE_STATE_DIR"] = str(folder / "private")
        api.OmpAuthManager = SyntheticOmpAuth
        app = create_app(folder / "runtime.sqlite3",
                         chat_provider_factory=lambda name: SyntheticProvider())
        uvicorn.run(app, host="127.0.0.1", port=8000,
                    log_level="error", access_log=False)


if __name__ == "__main__":
    main()
