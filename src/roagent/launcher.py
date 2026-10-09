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
DEFAULT_OPTIONAL_SERVICE_TIMEOUT_SECONDS = 5.0
WATCHDOG_HEALTH_URL = "http://127.0.0.1:9235/health"
SIDECAR_HEALTH_URL = "http://127.0.0.1:7337/healthz"
RELAY_VERSION_URL = "http://127.0.0.1:9224/json/version"


class RuntimeProbeState(StrEnum):
    READY = "ready"
    UNREACHABLE = "unreachable"
    OCCUPIED = "occupied"


@dataclass(frozen=True)
class RuntimeProbe:
    state: RuntimeProbeState
    detail: str | None = None


@dataclass(frozen=True)
class ServiceProbe:
    ready: bool
    detail: str | None = None


@dataclass(frozen=True)
class LaunchResult:
    ok: bool
    started_runtime: bool = False
    busy: bool = False
    error: str | None = None
    warnings: tuple[str, ...] = ()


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
    except (ConnectionRefusedError, TimeoutError):
        return False
    except OSError as error:
        if getattr(error, "winerror", None) == 10061 or error.errno in {61, 111}:
            return False
        raise


def _fetch_health(url: str, timeout: float = 1.0) -> object:
    with urlopen(url, timeout=timeout) as response:  # noqa: S310 - loopback URL is fixed by caller.
        return json.loads(response.read().decode("utf-8"))


def _fetch_text(url: str, timeout: float = 1.0) -> str:
    with urlopen(url, timeout=timeout) as response:  # noqa: S310 - loopback URL is fixed by caller.
        return response.read().decode("utf-8")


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
    except TimeoutError:
        return RuntimeProbe(RuntimeProbeState.UNREACHABLE)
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


def probe_mission_control(
    runtime_url: str = DEFAULT_RUNTIME_URL,
    *,
    fetch_text: Callable[[str], str] = _fetch_text,
) -> ServiceProbe:
    root_url = runtime_url.rstrip("/") + "/"
    try:
        body = fetch_text(root_url)
    except Exception as error:
        return ServiceProbe(False, str(error))

    if (
        "<title>RoAgent 任务控制台 · Mission Control</title>" in body
        and 'id="root"' in body
    ):
        return ServiceProbe(True)
    return ServiceProbe(False, "Mission Control root is not the built RoAgent UI")


def probe_mission_control_compatibility(
    runtime_url: str,
    *,
    repo_root: str | Path,
    ui_probe: Callable[[str], ServiceProbe] = probe_mission_control,
    fetch_json: Callable[[str], object] = _fetch_health,
) -> ServiceProbe:
    """Require the live API to match the contract compiled into Mission Control."""
    ui = ui_probe(runtime_url)
    if not ui.ready:
        return ui

    try:
        local_schema = json.loads(
            (Path(repo_root) / "frontend" / "openapi.json").read_text(encoding="utf-8")
        )
        live_schema = fetch_json(runtime_url.rstrip("/") + "/openapi.json")
    except Exception as error:
        return ServiceProbe(False, f"Mission Control API contract check failed: {error}")

    if (
        not isinstance(local_schema, dict)
        or not isinstance(live_schema, dict)
        or local_schema != live_schema
    ):
        # A schema-v3 daemon launched before an API update is not a compatible UI host.
        return ServiceProbe(
            False,
            "OpenAPI contract mismatch: restart the existing RoAgent Runtime safely.",
        )
    return ServiceProbe(True)


def probe_watchdog(
    *,
    fetch_json: Callable[[str], object] = _fetch_health,
) -> ServiceProbe:
    try:
        payload = fetch_json(WATCHDOG_HEALTH_URL)
    except Exception as error:
        return ServiceProbe(False, str(error))
    if isinstance(payload, dict) and payload.get("ready") is True:
        return ServiceProbe(True)
    return ServiceProbe(False, f"unexpected health payload: {payload!r}")


def probe_sidecar(
    *,
    fetch_json: Callable[[str], object] = _fetch_health,
) -> ServiceProbe:
    try:
        payload = fetch_json(SIDECAR_HEALTH_URL)
    except Exception as error:
        return ServiceProbe(False, str(error))
    if isinstance(payload, dict) and payload.get("ok") is True:
        return ServiceProbe(True)
    return ServiceProbe(False, f"unexpected health payload: {payload!r}")


def probe_relay(
    *,
    fetch_json: Callable[[str], object] = _fetch_health,
) -> ServiceProbe:
    try:
        payload = fetch_json(RELAY_VERSION_URL)
    except Exception as error:
        return ServiceProbe(False, str(error))
    if not isinstance(payload, dict) or not isinstance(payload.get("Browser"), str):
        return ServiceProbe(False, f"unexpected version payload: {payload!r}")

    relay_protocol = payload.get("ompRelayDiscardedTabsProtocol")
    extension_protocol = payload.get("ompExtensionDiscardedTabsProtocol")
    if (
        relay_protocol is not None
        and extension_protocol is not None
        and str(relay_protocol) != str(extension_protocol)
    ):
        return ServiceProbe(
            False,
            f"relay/extension protocol mismatch ({relay_protocol} != {extension_protocol})",
        )
    return ServiceProbe(True)


def start_watchdog_silently(
    *,
    runtime_root: str | Path | None = None,
    popen: Callable[..., Any] = subprocess.Popen,
) -> Any:
    root = Path(runtime_root) if runtime_root is not None else _local_appdata() / "chat-watchdog"
    launcher = root / "start-current-watchdog.cmd"
    if not launcher.is_file():
        raise FileNotFoundError(f"Watchdog silent launcher not found: {launcher}")

    command = [
        os.environ.get("COMSPEC", "cmd.exe"),
        "/d",
        "/c",
        str(launcher),
    ]
    creationflags = 0
    if os.name == "nt":
        creationflags = (
            getattr(subprocess, "CREATE_NO_WINDOW", 0)
            | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
        )
    return popen(
        command,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        creationflags=creationflags,
        close_fds=True,
    )


def prepare_local_services(
    *,
    watchdog_probe: Callable[[], ServiceProbe] = probe_watchdog,
    sidecar_probe: Callable[[], ServiceProbe] = probe_sidecar,
    relay_probe: Callable[[], ServiceProbe] = probe_relay,
    start_watchdog: Callable[[], Any] = start_watchdog_silently,
    wait_timeout_seconds: float = DEFAULT_OPTIONAL_SERVICE_TIMEOUT_SECONDS,
    sleep: Callable[[float], None] = time.sleep,
    clock: Callable[[], float] = time.monotonic,
) -> tuple[str, ...]:
    warnings: list[str] = []

    watchdog = watchdog_probe()
    if not watchdog.ready:
        try:
            start_watchdog()
        except Exception as error:
            warnings.append(f"Watchdog unavailable: {error}")
        else:
            deadline = clock() + wait_timeout_seconds
            while True:
                watchdog = watchdog_probe()
                if watchdog.ready:
                    break
                if clock() >= deadline:
                    detail = watchdog.detail or "health check did not become ready"
                    warnings.append(f"Watchdog unavailable: {detail}")
                    break
                sleep(0.25)

    sidecar = sidecar_probe()
    if not sidecar.ready:
        warnings.append(f"Sidecar degraded: {sidecar.detail or 'health check failed'}")

    relay = relay_probe()
    if not relay.ready:
        warnings.append(f"Browser Relay degraded: {relay.detail or 'health check failed'}")

    return tuple(warnings)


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


def _show_warning(message: str) -> None:
    if os.name == "nt":
        import ctypes

        ctypes.windll.user32.MessageBoxW(  # type: ignore[attr-defined]
            None,
            message,
            "RoAgent Launcher",
            0x30,
        )
        return
    print(f"RoAgent Launcher warning: {message}", file=sys.stderr)


def launch_runtime(
    *,
    repo_root: str | Path,
    db_path: str | Path,
    runtime_url: str = DEFAULT_RUNTIME_URL,
    ready_timeout_seconds: float = DEFAULT_READY_TIMEOUT_SECONDS,
    lock_factory: Callable[[], Any] | None = None,
    probe: Callable[[str], RuntimeProbe] | None = None,
    spawn: Callable[[Path, Path, Path], Any] | None = None,
    ui_probe: Callable[[str], ServiceProbe] | None = None,
    before_open: Callable[[], tuple[str, ...]] | None = None,
    open_browser: Callable[[str], object] | None = None,
    show_error: Callable[[str], None] | None = None,
    show_warning: Callable[[str], None] | None = None,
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
    display_warning = show_warning or _show_warning
    port = urlsplit(runtime_url).port or 8000

    def fail(message: str, *, started: bool = False) -> LaunchResult:
        display_error(message)
        return LaunchResult(ok=False, started_runtime=started, error=message)

    def open_ready_runtime(*, started: bool) -> LaunchResult:
        if ui_probe is not None:
            try:
                ui = ui_probe(runtime_url)
            except Exception as error:
                return fail(
                    f"RoAgent Runtime is ready, but Mission Control UI check failed: {error}",
                    started=started,
                )
            if not ui.ready:
                return fail(
                    "RoAgent Runtime is ready, but Mission Control is unavailable: "
                    f"{ui.detail or 'UI readiness check failed'}",
                    started=started,
                )

        warnings: tuple[str, ...] = ()
        if before_open is not None:
            try:
                warnings = tuple(before_open())
            except Exception as error:
                warnings = (f"Local service check failed: {error}",)

        if browser_open(runtime_url) is False:
            return fail(
                "RoAgent Runtime is ready, but Mission Control could not be opened.",
                started=started,
            )
        if warnings:
            display_warning("\n".join(warnings))
        return LaunchResult(
            ok=True,
            started_runtime=started,
            warnings=warnings,
        )

    with make_lock() as acquired:
        if not acquired:
            return LaunchResult(ok=True, busy=True)

        initial = runtime_probe(runtime_url)
        if initial.state is RuntimeProbeState.READY:
            return open_ready_runtime(started=False)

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
                return open_ready_runtime(started=True)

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
