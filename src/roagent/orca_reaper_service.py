"""Single-instance, low-frequency Orca worker cleanup service for Windows.

Runs outside Electron so finished orca-sub workers can be released after the
window is closed. It NEVER kills processes itself: only Orca's exact owned
worker-release operation may close an eligible supervised terminal.

The Windows lock is held until process exit. A separate SQLite claim is
committed before any external release, protecting against crashes and
multiple different owners such as Electron plus this service.
"""
from __future__ import annotations

import argparse
import json
import os
import signal
import sys
import tempfile
import threading
from datetime import UTC, datetime
from pathlib import Path
from typing import BinaryIO

from .orca_worker_reaper import (
    OFFLINE_POLL_SECONDS,
    POLL_SECONDS,
    OrcaWorkerReaper,
)


class SingleInstanceFileLock:
    """Kernel-backed nonblocking byte-range lock; crashes release ownership."""

    def __init__(self, path: Path):
        self.path = path
        self._file: BinaryIO | None = None

    def acquire(self) -> bool:
        if self._file is not None:
            return True
        self.path.parent.mkdir(parents=True, exist_ok=True)
        handle = self.path.open("a+b")
        try:
            if handle.tell() == 0:
                handle.write(b"\0")
                handle.flush()
            handle.seek(0)
            if os.name == "nt":
                import msvcrt

                try:
                    msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
                except OSError:
                    handle.close()
                    return False
            else:
                import fcntl

                try:
                    fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                except OSError:
                    handle.close()
                    return False
            self._file = handle
            return True
        except BaseException:
            handle.close()
            raise

    def close(self) -> None:
        handle = self._file
        self._file = None
        if handle is None:
            return
        try:
            handle.seek(0)
            if os.name == "nt":
                import msvcrt

                msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                import fcntl

                fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
        finally:
            handle.close()


def _write_status(path: Path, state: dict) -> None:
    """Atomic, bounded receipt; no provider details or secrets."""
    content = json.dumps(
        {
            "schema_version": 1,
            "service": "RoAgentOrcaWorkerReaper",
            "pid": os.getpid(),
            "enabled": state["enabled"],
            "reachable": state["reachable"],
            "reason": state["reason"],
            "observed_at": state["observed_at"],
            "counts": state["counts"],
            "blocked_attempts": state.get("blocked_attempts", 0),
            "needs_review": state.get("needs_review", 0),
            "last_release": state["last_release"],
        },
        ensure_ascii=False,
        separators=(",", ":"),
    )
    if len(content) > 6000:
        raise ValueError("Worker status exceeded safe size")
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", dir=path.parent,
            prefix="orca-reaper-", suffix=".tmp", delete=False,
        ) as handle:
            temporary_path = Path(handle.name)
            handle.write(content)
        os.replace(temporary_path, path)
    finally:
        if temporary_path and temporary_path.exists():
            temporary_path.unlink()


def observe_standalone_heartbeat(path: Path) -> dict:
    """A heartbeat is a recent observation, NOT proof a PID is still alive."""
    missing = {"state": "missing", "observed_at": None, "age_seconds": None}
    try:
        if not path.is_file() or path.stat().st_size > 8192:
            return missing
        value = json.loads(path.read_text("utf-8"))
        if not isinstance(value, dict) or value.get("service") != "RoAgentOrcaWorkerReaper":
            return missing
        stamp = value.get("observed_at")
        if not isinstance(stamp, str):
            return missing
        observed = datetime.fromisoformat(stamp)
        if observed.tzinfo is None:
            return missing
        delta = (datetime.now(UTC) - observed).total_seconds()
        if delta < -30:
            return missing
        age = max(0, round(delta))
        return {
            "state": "recent" if age < OFFLINE_POLL_SECONDS * 2 + 60 else "stale",
            "observed_at": stamp,
            "age_seconds": age,
        }
    except (OSError, ValueError, TypeError, UnicodeError):
        return missing


def service_loop(
    *, journal: Path, lock: Path, heartbeat: Path,
    once: bool = False, stop: threading.Event | None = None,
) -> dict:
    shutdown = stop or threading.Event()
    singleton = SingleInstanceFileLock(lock)
    if not singleton.acquire():
        return {
            "enabled": False,
            "reachable": False,
            "reason": "already_running",
        }
    try:
        reaper = OrcaWorkerReaper(journal_path=journal)
        while True:
            state = reaper.tick()
            _write_status(heartbeat, state)
            if once:
                return state
            seconds = POLL_SECONDS if state["reachable"] else OFFLINE_POLL_SECONDS
            if shutdown.wait(seconds):
                return state
    finally:
        singleton.close()


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--journal", required=True, type=Path)
    parser.add_argument("--lock", required=True, type=Path)
    parser.add_argument("--heartbeat", required=True, type=Path)
    parser.add_argument("--once", action="store_true")
    options = parser.parse_args()
    if not (options.journal.is_absolute() and options.lock.is_absolute()
            and options.heartbeat.is_absolute()):
        parser.error("All service paths must be absolute")
    stop = threading.Event()
    if threading.current_thread() is threading.main_thread():
        signal.signal(signal.SIGTERM, lambda *_: stop.set())
        if hasattr(signal, "SIGBREAK"):
            signal.signal(signal.SIGBREAK, lambda *_: stop.set())
    result = service_loop(
        journal=options.journal,
        lock=options.lock,
        heartbeat=options.heartbeat,
        once=options.once,
        stop=stop,
    )
    if options.once:
        print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        sys.exit(0)
