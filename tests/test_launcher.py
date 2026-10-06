from __future__ import annotations

import os
from contextlib import contextmanager

import pytest

from roagent.launcher import (
    LauncherLock,
    RuntimeProbe,
    RuntimeProbeState,
    launch_runtime,
    probe_runtime,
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
