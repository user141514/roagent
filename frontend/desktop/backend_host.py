"""RoAgent Electron-owned FastAPI process.

Owner is Electron main process. EOF/STOP on stdin requests graceful shutdown.
Closing only the browser window never destroys another unrelated Runtime.
"""
from __future__ import annotations

import argparse
import logging
import os
import sys
import threading
from contextlib import suppress
from pathlib import Path

import uvicorn

from roagent.api import create_app


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", required=True, type=int)
    parser.add_argument("--db", required=True, type=Path)
    options = parser.parse_args()
    if not 1024 <= options.port <= 65535:
        raise SystemExit("Local desktop port must be unprivileged")
    options.db.parent.mkdir(parents=True, exist_ok=True)
    # Only the owned desktop backend runs the low-frequency Orca reaper.
    # It uses Orca worker-release, never taskkill/process names.
    os.environ.setdefault("ROAGENT_ORCA_SAFE_REAPER", "1")
    config = uvicorn.Config(
        create_app(options.db), host="127.0.0.1", port=options.port,
        log_level="warning", access_log=False,
    )
    server = uvicorn.Server(config)

    def watch_owner() -> None:
        # STOP or parent pipe EOF means the owner is no longer attached.
        with suppress(OSError, ValueError):
            sys.stdin.buffer.readline()
        server.should_exit = True

    threading.Thread(
        target=watch_owner, daemon=True, name="RoAgentDesktopOwnerPipe",
    ).start()
    try:
        server.run()
    finally:
        logging.shutdown()


if __name__ == "__main__":
    main()
