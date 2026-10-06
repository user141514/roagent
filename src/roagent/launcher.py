from __future__ import annotations

import json
import os
import socket
import subprocess
import sys
import time
import webbrowser
from collections.abc import Callable
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit
from urllib.request import urlopen

from .runtime_core.store import SCHEMA_VERSION

DEFAULT_RUNTIME_URL = "http://127.0.0.1:8000/"
DEFAULT_READY_TIMEOUT_SECONDS = 20.0


class RuntimeProbeState(StrEnum):
    READY = "ready"
    UNREACHABLE = "unreachable"
    OCCUPIED = "occupied"


@dataclass(frozen=True)
class RuntimeProbe:
    state: RuntimeProbeState
    detail: str | None = None


@dataclass(frozen=True)
class LaunchResult:
    ok: bool
    started_runtime: bool = False
    busy: bool = False
    error: str | None = None


class LauncherLock:
    """Per-user startup-transaction lock.

    The lock serializes only launcher startup. Runtime process identity remains
    live-observed through /health and is never persisted here.
    """

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self._handle: Any = None
        self._acquired = False

    def __enter__(self) -> bool:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._handle = self.path.open("a+b")
        self._handle.seek(0, 2)
        if self._handle.tell() == 0:
            self._handle.write(b"\0")
            self._handle.flush()
        self._handle.seek(0)
        try:
            if os.name == "nt":
                import msvcrt

                msvcrt.locking(self._handle.fileno(), msvcrt.LK_NBLCK, 1)
            else:  # pragma: no cover - Windows is the product target.
                import fcntl

                fcntl.flock(self._handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            self._handle.close()
            self._handle = None
            return False
        self._acquired = True
        return True

    def __exit__(self, exc_type: object, exc: object, traceback: object) -> None:
        del exc_type, exc, traceback
        if self._handle is None:
            return
        try:
            if self._acquired:
                self._handle.seek(0)
                if os.name == "nt":
                    import msvcrt

                    msvcrt.locking(self._handle.fileno(), msvcrt.LK_UNLCK, 1)
                else:  # pragma: no cover - Windows is the product target.
                    import fcntl

                    fcntl.flock(self._handle.fileno(), fcntl.LOCK_UN)
        finally:
            self._handle.close()
            self._handle = None
            self._acquired = False


def _local_appdata() -> Path:
    configured = os.environ.get("LOCALAPPDATA")
    if configured:
        return Path(configured)
    return Path.home() / "AppData" / "Local"


def _port_reachable(host: str, port: int, timeout: float = 0.5) -> bool:
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except ConnectionRefusedError:
        return False
    except OSError as error:
        if getattr(error, "winerror", None) == 10061 or error.errno in {61, 111}:
            return False
        raise


def _fetch_health(url: str, timeout: float = 1.0) -> object:
    with urlopen(url, timeout=timeout) as response:  # noqa: S310 - loopback URL is fixed by caller.
        return json.loads(response.read().decode("utf-8"))


def probe_runtime(
    runtime_url: str = DEFAULT_RUNTIME_URL,
    *,
    port_reachable: Callable[[str, int], bool] = _port_reachable,
    fetch_health: Callable[[str], object] = _fetch_health,
) -> RuntimeProbe:
    parsed = urlsplit(runtime_url)
    host = parsed.hostname
    port = parsed.port
    if parsed.scheme != "http" or host not in {"127.0.0.1", "localhost"} or port is None:
        return RuntimeProbe(RuntimeProbeState.OCCUPIED, "invalid loopback Runtime URL")

    try:
        reachable = port_reachable(host, port)
    except Exception as error:  # Fail closed when port ownership cannot be classified.
        return RuntimeProbe(RuntimeProbeState.OCCUPIED, f"port probe failed: {error}")
    if not reachable:
        return RuntimeProbe(RuntimeProbeState.UNREACHABLE)

    health_url = runtime_url.rstrip("/") + "/health"
    try:
        payload = fetch_health(health_url)
    except Exception as error:
        return RuntimeProbe(RuntimeProbeState.OCCUPIED, f"health probe failed: {error}")

    if (
        isinstance(payload, dict)
        and payload.get("ready") is True
        and payload.get("schema_version") == SCHEMA_VERSION
    ):
        return RuntimeProbe(RuntimeProbeState.READY)
    return RuntimeProbe(
        RuntimeProbeState.OCCUPIED,
        f"unexpected health payload: {payload!r}",
    )


def _launcher_dir() -> Path:
    return _local_appdata() / "RoAgent" / "launcher"


def _default_lock() -> LauncherLock:
    return LauncherLock(_launcher_dir() / "launcher.lock")


def _python_for_background_runtime() -> Path:
    current = Path(sys.executable)
    if os.name == "nt":
        pythonw = current.with_name("pythonw.exe")
        if pythonw.is_file():
            return pythonw
    return current


def spawn_runtime(repo_root: Path, db_path: Path, ui_dir: Path) -> subprocess.Popen[bytes]:
    launcher_dir = _launcher_dir()
    launcher_dir.mkdir(parents=True, exist_ok=True)
    log_path = launcher_dir / "runtime.log"
    command = [
        str(_python_for_background_runtime()),
        "-m",
        "roagent.cli",
        "--db",
        str(db_path),
        "serve",
        "--host",
        "127.0.0.1",
        "--port",
        "8000",
        "--ui-dir",
        str(ui_dir),
    ]
    creationflags = 0
    if os.name == "nt":
        creationflags = (
            getattr(subprocess, "CREATE_NO_WINDOW", 0)
            | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
        )
    with log_path.open("ab") as log:
        return subprocess.Popen(
            command,
            cwd=repo_root,
            stdin=subprocess.DEVNULL,
            stdout=log,
            stderr=subprocess.STDOUT,
            creationflags=creationflags,
            close_fds=True,
        )


def _open_browser(url: str) -> bool:
    return webbrowser.open(url, new=2)


def _show_error(message: str) -> None:
    if os.name == "nt":
        import ctypes

        ctypes.windll.user32.MessageBoxW(  # type: ignore[attr-defined]
            None,
            message,
            "RoAgent Launcher",
            0x10,
        )
        return
    print(f"RoAgent Launcher: {message}", file=sys.stderr)


def launch_runtime(
    *,
    repo_root: str | Path,
    db_path: str | Path,
    runtime_url: str = DEFAULT_RUNTIME_URL,
    ready_timeout_seconds: float = DEFAULT_READY_TIMEOUT_SECONDS,
    lock_factory: Callable[[], Any] | None = None,
    probe: Callable[[str], RuntimeProbe] | None = None,
    spawn: Callable[[Path, Path, Path], Any] | None = None,
    open_browser: Callable[[str], object] | None = None,
    show_error: Callable[[str], None] | None = None,
    sleep: Callable[[float], None] = time.sleep,
    clock: Callable[[], float] = time.monotonic,
) -> LaunchResult:
    root = Path(repo_root).resolve()
    database = Path(db_path)
    if not database.is_absolute():
        database = root / database
    database = database.resolve()
    ui_dir = (root / "frontend" / "dist").resolve()

    make_lock = lock_factory or _default_lock
    runtime_probe = probe or probe_runtime
    start_runtime = spawn or spawn_runtime
    browser_open = open_browser or _open_browser
    display_error = show_error or _show_error
    port = urlsplit(runtime_url).port or 8000

    def fail(message: str, *, started: bool = False) -> LaunchResult:
        display_error(message)
        return LaunchResult(ok=False, started_runtime=started, error=message)

    with make_lock() as acquired:
        if not acquired:
            return LaunchResult(ok=True, busy=True)

        initial = runtime_probe(runtime_url)
        if initial.state is RuntimeProbeState.READY:
            if browser_open(runtime_url) is False:
                return fail("RoAgent Runtime is ready, but Mission Control could not be opened.")
            return LaunchResult(ok=True)

        if initial.state is RuntimeProbeState.OCCUPIED:
            detail = initial.detail or "health check failed"
            return fail(
                f"Port {port} is occupied by a non-ready RoAgent Runtime: {detail}"
            )

        if not (ui_dir / "index.html").is_file():
            return fail(
                f"Built Mission Control is missing: {ui_dir / 'index.html'}"
            )

        process = start_runtime(root, database, ui_dir)
        deadline = clock() + ready_timeout_seconds
        while True:
            returncode = process.poll()
            if returncode is not None:
                return fail(
                    f"RoAgent Runtime exited before becoming ready (exit code {returncode}).",
                    started=True,
                )

            current = runtime_probe(runtime_url)
            if current.state is RuntimeProbeState.READY:
                if browser_open(runtime_url) is False:
                    return fail(
                        "RoAgent Runtime is ready, but Mission Control could not be opened.",
                        started=True,
                    )
                return LaunchResult(ok=True, started_runtime=True)

            if current.state is RuntimeProbeState.OCCUPIED:
                detail = current.detail or "health check failed"
                return fail(
                    f"Port {port} became occupied before RoAgent Runtime was ready: {detail}",
                    started=True,
                )

            if clock() >= deadline:
                return fail(
                    "RoAgent Runtime did not become ready before the launcher timeout.",
                    started=True,
                )
            sleep(0.2)
