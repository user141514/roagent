"""Daemon owner uniqueness, status durability and no-offline-mutation tests."""
import json
import threading
from datetime import UTC, datetime, timedelta

from roagent import orca_reaper_service
from roagent.orca_reaper_service import (
    SingleInstanceFileLock,
    observe_standalone_heartbeat,
    service_loop,
)


def test_only_one_reaper_service_can_own_lock(tmp_path):
    path = tmp_path / "worker-reaper.lock"
    first = SingleInstanceFileLock(path)
    second = SingleInstanceFileLock(path)
    assert first.acquire() is True
    try:
        assert second.acquire() is False
    finally:
        first.close()
        second.close()
    assert second.acquire() is True
    second.close()


def test_one_shot_service_reports_orca_offline_without_mutation(tmp_path, monkeypatch):
    events = []

    class Unavailable:
        def __init__(self, *, journal_path):
            assert journal_path == tmp_path / "journal.sqlite3"

        def tick(self):
            events.append("observe_only")
            return {
                "enabled": True,
                "reachable": False,
                "reason": "orca_runtime_not_running",
                "observed_at": "2026-10-13T00:00:00+00:00",
                "counts": {},
                "watching": [],
                "blocked_attempts": 0,
                "last_release": None,
            }

    monkeypatch.setattr(orca_reaper_service, "OrcaWorkerReaper", Unavailable)
    result = service_loop(
        journal=tmp_path / "journal.sqlite3",
        lock=tmp_path / "monitor.lock",
        heartbeat=tmp_path / "health.json",
        once=True,
    )
    assert result["reachable"] is False
    assert events == ["observe_only"]
    saved = json.loads((tmp_path / "health.json").read_text("utf-8"))
    assert saved["reason"] == "orca_runtime_not_running"
    assert saved["service"] == "RoAgentOrcaWorkerReaper"
    assert "token" not in saved and "command" not in saved


def test_service_refuses_duplicate_without_observing_orca(tmp_path, monkeypatch):
    class NeverStart:
        def __init__(self, **kwargs):
            raise AssertionError("Duplicate service must not even inspect Orca")

    monkeypatch.setattr(orca_reaper_service, "OrcaWorkerReaper", NeverStart)
    lock = SingleInstanceFileLock(tmp_path / "one-instance.lock")
    assert lock.acquire()
    try:
        result = service_loop(
            journal=tmp_path / "journal.sqlite3",
            lock=tmp_path / "one-instance.lock",
            heartbeat=tmp_path / "health.json",
            once=True,
        )
        assert result["reason"] == "already_running"
        assert not (tmp_path / "health.json").exists()
    finally:
        lock.close()


def test_background_heartbeat_cannot_claim_alive_from_stale_data(tmp_path):
    path = tmp_path / "health.json"
    def receipt(when):
        path.write_text(json.dumps({
            "service": "RoAgentOrcaWorkerReaper",
            "observed_at": when.isoformat(),
        }), encoding="utf-8")

    receipt(datetime.now(UTC) - timedelta(seconds=10))
    fresh = observe_standalone_heartbeat(path)
    assert fresh["state"] == "recent"
    assert fresh["age_seconds"] >= 0

    receipt(datetime.now(UTC) - timedelta(minutes=12))
    assert observe_standalone_heartbeat(path)["state"] == "stale"

    path.write_text('{"service":"other","observed_at":"2026-10-13"}', encoding="utf-8")
    assert observe_standalone_heartbeat(path)["state"] == "missing"
    path.write_bytes(b"x" * 10000)
    assert observe_standalone_heartbeat(path)["state"] == "missing"


def test_service_stop_signal_wakes_long_offline_sleep(tmp_path, monkeypatch):
    counter = []

    class Healthy:
        def __init__(self, **kwargs):
            pass

        def tick(self):
            counter.append(True)
            return {
                "enabled": True, "reachable": False,
                "reason": "orca_runtime_not_running",
                "observed_at": "2026-10-13T00:00:00+00:00",
                "counts": {}, "watching": [],
                "blocked_attempts": 0, "last_release": None,
            }

    monkeypatch.setattr(orca_reaper_service, "OrcaWorkerReaper", Healthy)
    stop = threading.Event()
    stop.set()
    result = service_loop(
        journal=tmp_path / "journal.sqlite3",
        lock=tmp_path / "one-instance.lock",
        heartbeat=tmp_path / "health.json",
        stop=stop,
    )
    assert result["reachable"] is False
    assert len(counter) == 1
