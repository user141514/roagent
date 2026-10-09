from __future__ import annotations

import json
import os
import subprocess
from contextlib import contextmanager

import pytest

from roagent.launcher import (
    LauncherLock,
    RuntimeProbe,
    RuntimeProbeState,
    ServiceProbe,
    launch_runtime,
    prepare_local_services,
    probe_mission_control,
    probe_mission_control_compatibility,
    probe_relay,
    probe_runtime,
    start_watchdog_silently,
)


@contextmanager
def _lock(acquired: bool = True):
    yield acquired


class _Process:
    def __init__(self, returncode: int | None = None) -> None:
        self.returncode = returncode

    def poll(self) -> int | None:
        return self.returncode


def _built_ui(tmp_path):
    ui_dir = tmp_path / "frontend" / "dist"
    ui_dir.mkdir(parents=True)
    (ui_dir / "index.html").write_text("<h1>Mission Control</h1>", encoding="utf-8")
    return ui_dir


def test_probe_runtime_treats_loopback_timeout_as_unreachable():
    result = probe_runtime(
        "http://127.0.0.1:8000",
        port_reachable=lambda _host, _port: (_ for _ in ()).throw(TimeoutError("timed out")),
        fetch_health=lambda _url: (_ for _ in ()).throw(AssertionError("must not fetch health")),
    )

    assert result.state is RuntimeProbeState.UNREACHABLE


def test_probe_runtime_reports_unreachable_without_fetching_health():
    fetched = False

    def fetch_health(_url: str):
        nonlocal fetched
        fetched = True
        return {"ready": True, "schema_version": 3}

    result = probe_runtime(
        "http://127.0.0.1:8000",
        port_reachable=lambda _host, _port: False,
        fetch_health=fetch_health,
    )

    assert result.state is RuntimeProbeState.UNREACHABLE
    assert fetched is False


def test_probe_runtime_accepts_only_ready_schema_compatible_roagent():
    result = probe_runtime(
        "http://127.0.0.1:8000",
        port_reachable=lambda _host, _port: True,
        fetch_health=lambda _url: {"ready": True, "schema_version": 3},
    )

    assert result == RuntimeProbe(RuntimeProbeState.READY, None)


@pytest.mark.parametrize(
    "payload",
    [
        {"ready": False, "schema_version": 3},
        {"ready": True, "schema_version": 2},
        {"status": "ok"},
        "not-json-object",
    ],
)
def test_probe_runtime_fails_closed_for_reachable_foreign_or_unhealthy_listener(payload):
    result = probe_runtime(
        "http://127.0.0.1:8000",
        port_reachable=lambda _host, _port: True,
        fetch_health=lambda _url: payload,
    )

    assert result.state is RuntimeProbeState.OCCUPIED


@pytest.mark.skipif(os.name != "nt", reason="Windows launcher lock")
def test_launcher_lock_rejects_second_concurrent_owner(tmp_path):
    lock_path = tmp_path / "launcher.lock"

    with LauncherLock(lock_path) as first:
        assert first is True
        with LauncherLock(lock_path) as second:
            assert second is False

    with LauncherLock(lock_path) as after_release:
        assert after_release is True


def test_launch_reuses_healthy_runtime_without_spawning(tmp_path):
    events: list[str] = []

    result = launch_runtime(
        repo_root=tmp_path,
        db_path=tmp_path / "runtime.sqlite3",
        lock_factory=lambda: _lock(True),
        probe=lambda _url: RuntimeProbe(RuntimeProbeState.READY, None),
        spawn=lambda *_args: (_ for _ in ()).throw(AssertionError("must not spawn")),
        open_browser=lambda url: events.append(f"open:{url}"),
        show_error=lambda message: events.append(f"error:{message}"),
    )

    assert result.ok is True
    assert result.started_runtime is False
    assert result.busy is False
    assert events == ["open:http://127.0.0.1:8000/"]


def test_launch_busy_owner_exits_without_probe_spawn_or_browser(tmp_path):
    events: list[str] = []

    result = launch_runtime(
        repo_root=tmp_path,
        db_path=tmp_path / "runtime.sqlite3",
        lock_factory=lambda: _lock(False),
        probe=lambda _url: (_ for _ in ()).throw(AssertionError("must not probe")),
        spawn=lambda *_args: (_ for _ in ()).throw(AssertionError("must not spawn")),
        open_browser=lambda _url: events.append("open"),
        show_error=lambda _message: events.append("error"),
    )

    assert result.ok is True
    assert result.busy is True
    assert events == []


def test_launch_starts_once_then_rereads_readiness_before_browser(tmp_path):
    _built_ui(tmp_path)
    events: list[str] = []
    probes = iter(
        [
            RuntimeProbe(RuntimeProbeState.UNREACHABLE, None),
            RuntimeProbe(RuntimeProbeState.UNREACHABLE, None),
            RuntimeProbe(RuntimeProbeState.READY, None),
        ]
    )

    def spawn(repo_root, db_path, ui_dir):
        assert repo_root == tmp_path.resolve()
        assert db_path == (tmp_path / "runtime.sqlite3").resolve()
        assert ui_dir == (tmp_path / "frontend" / "dist").resolve()
        events.append("spawn")
        return _Process()

    def probe(_url: str):
        state = next(probes)
        events.append(f"probe:{state.state.value}")
        return state

    result = launch_runtime(
        repo_root=tmp_path,
        db_path=tmp_path / "runtime.sqlite3",
        lock_factory=lambda: _lock(True),
        probe=probe,
        spawn=spawn,
        open_browser=lambda _url: events.append("open"),
        show_error=lambda message: events.append(f"error:{message}"),
        sleep=lambda _seconds: None,
        clock=lambda: 0.0,
    )

    assert result.ok is True
    assert result.started_runtime is True
    assert events == [
        "probe:unreachable",
        "spawn",
        "probe:unreachable",
        "probe:ready",
        "open",
    ]


def test_launch_fails_closed_for_foreign_listener_without_spawn_or_browser(tmp_path):
    events: list[str] = []

    result = launch_runtime(
        repo_root=tmp_path,
        db_path=tmp_path / "runtime.sqlite3",
        lock_factory=lambda: _lock(True),
        probe=lambda _url: RuntimeProbe(RuntimeProbeState.OCCUPIED, "unexpected health"),
        spawn=lambda *_args: events.append("spawn"),
        open_browser=lambda _url: events.append("open"),
        show_error=lambda message: events.append(f"error:{message}"),
    )

    assert result.ok is False
    assert result.started_runtime is False
    assert events == [
        "error:Port 8000 is occupied by a non-ready RoAgent Runtime: unexpected health"
    ]


def test_launch_reports_background_runtime_exit_before_readiness(tmp_path):
    _built_ui(tmp_path)
    errors: list[str] = []

    result = launch_runtime(
        repo_root=tmp_path,
        db_path=tmp_path / "runtime.sqlite3",
        lock_factory=lambda: _lock(True),
        probe=lambda _url: RuntimeProbe(RuntimeProbeState.UNREACHABLE, None),
        spawn=lambda *_args: _Process(returncode=7),
        open_browser=lambda _url: (_ for _ in ()).throw(AssertionError("must not open")),
        show_error=errors.append,
        sleep=lambda _seconds: None,
        clock=lambda: 0.0,
    )

    assert result.ok is False
    assert result.started_runtime is True
    assert errors == ["RoAgent Runtime exited before becoming ready (exit code 7)."]


def test_prepare_local_services_reuses_healthy_watchdog_without_start():
    starts: list[str] = []

    warnings = prepare_local_services(
        watchdog_probe=lambda: ServiceProbe(True),
        sidecar_probe=lambda: ServiceProbe(True),
        relay_probe=lambda: ServiceProbe(True),
        start_watchdog=lambda: starts.append("start"),
    )

    assert warnings == ()
    assert starts == []


def test_prepare_local_services_starts_watchdog_once_then_only_polls_health():
    starts: list[str] = []
    states = iter([
        ServiceProbe(False, "down"),
        ServiceProbe(False, "starting"),
        ServiceProbe(True),
    ])

    warnings = prepare_local_services(
        watchdog_probe=lambda: next(states),
        sidecar_probe=lambda: ServiceProbe(True),
        relay_probe=lambda: ServiceProbe(True),
        start_watchdog=lambda: starts.append("start"),
        sleep=lambda _seconds: None,
        clock=lambda: 0.0,
    )

    assert warnings == ()
    assert starts == ["start"]


def test_prepare_local_services_warns_when_optional_services_are_degraded():
    warnings = prepare_local_services(
        watchdog_probe=lambda: ServiceProbe(False, "watchdog down"),
        sidecar_probe=lambda: ServiceProbe(False, "sidecar down"),
        relay_probe=lambda: ServiceProbe(False, "relay mismatch"),
        start_watchdog=lambda: (_ for _ in ()).throw(OSError("cannot start")),
    )

    assert warnings == (
        "Watchdog unavailable: cannot start",
        "Sidecar degraded: sidecar down",
        "Browser Relay degraded: relay mismatch",
    )


def test_probe_mission_control_requires_built_roagent_page():
    ready = probe_mission_control(
        "http://127.0.0.1:8000/",
        fetch_text=lambda _url: (
            '<html><head><title>RoAgent 任务控制台 · Mission Control</title></head>'
            '<body><div id="root"></div></body></html>'
        ),
    )
    missing = probe_mission_control(
        "http://127.0.0.1:8000/",
        fetch_text=lambda _url: '{"detail":"Not Found"}',
    )

    assert ready == ServiceProbe(True)
    assert missing.ready is False


def test_mission_control_contract_gate_accepts_semantically_identical_openapi(tmp_path):
    schema = {"openapi": "3.1.0", "paths": {"/worktrees": {}, "/tasks": {}}}
    frontend = tmp_path / "frontend"
    frontend.mkdir()
    (frontend / "openapi.json").write_text(
        json.dumps(schema, indent=2), encoding="utf-8"
    )

    def fetch_live_openapi(url: str) -> object:
        assert url == "http://127.0.0.1:8000/openapi.json"
        return {"paths": {"/tasks": {}, "/worktrees": {}}, "openapi": "3.1.0"}

    result = probe_mission_control_compatibility(
        "http://127.0.0.1:8000/",
        repo_root=tmp_path,
        ui_probe=lambda _url: ServiceProbe(True),
        fetch_json=fetch_live_openapi,
    )

    assert result == ServiceProbe(True)


def test_mission_control_contract_gate_rejects_stale_runtime_without_opening_browser(tmp_path):
    frontend = tmp_path / "frontend"
    frontend.mkdir()
    (frontend / "openapi.json").write_text(
        json.dumps({"openapi": "3.1.0", "paths": {"/worktrees": {}}}),
        encoding="utf-8",
    )
    events: list[str] = []

    result = launch_runtime(
        repo_root=tmp_path,
        db_path=tmp_path / "runtime.sqlite3",
        lock_factory=lambda: _lock(True),
        probe=lambda _url: RuntimeProbe(RuntimeProbeState.READY),
        ui_probe=lambda url: probe_mission_control_compatibility(
            url,
            repo_root=tmp_path,
            ui_probe=lambda _url: ServiceProbe(True),
            fetch_json=lambda _url: {"openapi": "3.1.0", "paths": {}},
        ),
        spawn=lambda *_args: (_ for _ in ()).throw(AssertionError("must not spawn")),
        before_open=lambda: (_ for _ in ()).throw(AssertionError("no optional probes")),
        open_browser=lambda _url: events.append("open"),
        show_error=events.append,
    )

    assert result.ok is False
    assert result.started_runtime is False
    assert "OpenAPI contract mismatch" in events[0]
    assert "open" not in events


def test_mission_control_contract_gate_fails_closed_on_missing_local_schema(tmp_path):
    result = probe_mission_control_compatibility(
        "http://127.0.0.1:8000/",
        repo_root=tmp_path,
        ui_probe=lambda _url: ServiceProbe(True),
        fetch_json=lambda _url: (_ for _ in ()).throw(AssertionError("must not fetch")),
    )
    assert result.ready is False
    assert "contract" in (result.detail or "").lower()


def test_mission_control_contract_gate_fails_closed_when_live_schema_is_unavailable(tmp_path):
    frontend = tmp_path / "frontend"
    frontend.mkdir()
    (frontend / "openapi.json").write_text(
        json.dumps({"openapi": "3.1.0", "paths": {"/worktrees": {}}}),
        encoding="utf-8",
    )

    def unavailable(_url: str) -> object:
        raise ConnectionRefusedError("live OpenAPI unavailable")

    result = probe_mission_control_compatibility(
        "http://127.0.0.1:8000/",
        repo_root=tmp_path,
        ui_probe=lambda _url: ServiceProbe(True),
        fetch_json=unavailable,
    )

    assert result.ready is False
    assert "live OpenAPI unavailable" in (result.detail or "")


def test_launch_rejects_ready_runtime_without_mission_control_ui(tmp_path):
    events: list[str] = []

    result = launch_runtime(
        repo_root=tmp_path,
        db_path=tmp_path / "runtime.sqlite3",
        lock_factory=lambda: _lock(True),
        probe=lambda _url: RuntimeProbe(RuntimeProbeState.READY, None),
        ui_probe=lambda _url: ServiceProbe(False, "Mission Control root returned 404"),
        spawn=lambda *_args: (_ for _ in ()).throw(AssertionError("must not spawn")),
        before_open=lambda: (_ for _ in ()).throw(AssertionError("must not prepare services")),
        open_browser=lambda _url: events.append("open"),
        show_error=lambda message: events.append(f"error:{message}"),
    )

    assert result.ok is False
    assert result.started_runtime is False
    assert events == [
        "error:RoAgent Runtime is ready, but Mission Control is unavailable: "
        "Mission Control root returned 404"
    ]


def test_probe_relay_rejects_extension_protocol_mismatch():
    result = probe_relay(
        fetch_json=lambda _url: {
            "Browser": "Chrome/154",
            "ompRelayDiscardedTabsProtocol": "1",
            "ompExtensionDiscardedTabsProtocol": "0",
        }
    )

    assert result.ready is False
    assert result.detail == "relay/extension protocol mismatch (1 != 0)"


def test_launch_opens_mission_control_before_showing_optional_service_warning(tmp_path):
    events: list[str] = []

    result = launch_runtime(
        repo_root=tmp_path,
        db_path=tmp_path / "runtime.sqlite3",
        lock_factory=lambda: _lock(True),
        probe=lambda _url: RuntimeProbe(RuntimeProbeState.READY, None),
        spawn=lambda *_args: (_ for _ in ()).throw(AssertionError("must not spawn")),
        before_open=lambda: ("Watchdog unavailable",),
        open_browser=lambda _url: events.append("open"),
        show_error=lambda message: events.append(f"error:{message}"),
        show_warning=lambda message: events.append(f"warning:{message}"),
    )

    assert result.ok is True
    assert result.warnings == ("Watchdog unavailable",)
    assert events == ["open", "warning:Watchdog unavailable"]


@pytest.mark.skipif(os.name != "nt", reason="Windows hidden Watchdog launcher")
def test_start_watchdog_silently_uses_create_no_window(tmp_path, monkeypatch):
    runtime_root = tmp_path / "chat-watchdog"
    runtime_root.mkdir()
    launcher = runtime_root / "start-current-watchdog.cmd"
    launcher.write_text("@echo off\n", encoding="utf-8")
    calls = []

    def fake_popen(argv, **kwargs):
        calls.append((argv, kwargs))
        return _Process()

    monkeypatch.setenv("COMSPEC", r"C:\Windows\System32\cmd.exe")

    start_watchdog_silently(runtime_root=runtime_root, popen=fake_popen)

    assert len(calls) == 1
    argv, kwargs = calls[0]
    assert argv == [
        r"C:\Windows\System32\cmd.exe",
        "/d",
        "/c",
        str(launcher),
    ]
    assert kwargs["creationflags"] & subprocess.CREATE_NO_WINDOW
