from __future__ import annotations

import json
import subprocess
from types import SimpleNamespace

from fastapi.testclient import TestClient

from roagent import orca_status
from roagent.api import create_app


def _fake_status(*, running: bool, reachable: bool, state: str) -> str:
    return json.dumps(
        {
            "id": "local-status",
            "ok": True,
            "result": {
                "app": {"running": running, "pid": None},
                "runtime": {"state": state, "reachable": reachable},
                "graph": {"state": state},
            },
        }
    )


def test_missing_orca_cli_does_not_launch_anything(monkeypatch):
    monkeypatch.setattr(orca_status.shutil, "which", lambda name: None)

    def unexpected_run(*args, **kwargs):
        raise AssertionError("No subprocess when Orca is not installed")

    monkeypatch.setattr(orca_status.subprocess, "run", unexpected_run)
    observed = orca_status.observe_orca_status()
    assert observed["installed"] is False
    assert observed["reachable"] is False
    assert observed["reason"] == "cli_missing"


def test_orca_not_running_preserves_distinct_install_and_runtime_states(monkeypatch):
    monkeypatch.setattr(orca_status.shutil, "which", lambda name: "/usr/bin/orca")
    arguments = []

    def fake_run(args, **kwargs):
        arguments.append((args, kwargs))
        return SimpleNamespace(
            returncode=0, stdout=_fake_status(running=False, reachable=False, state="not_running")
        )

    monkeypatch.setattr(orca_status.subprocess, "run", fake_run)
    observed = orca_status.observe_orca_status()
    assert observed["installed"] is True
    assert observed["reachable"] is False
    assert observed["app_running"] is False
    assert observed["runtime_state"] == "not_running"
    assert observed["reason"] == "not_running"
    assert len(arguments) == 1
    assert arguments[0][0] == ["/usr/bin/orca", "status", "--json"]
    assert arguments[0][1]["timeout"] == 3.0
    assert arguments[0][1]["capture_output"] is True
    assert "observed_at" in observed


def test_ready_orca_is_only_external_observation(monkeypatch):
    monkeypatch.setattr(orca_status.shutil, "which", lambda name: "/opt/orca")
    monkeypatch.setattr(
        orca_status.subprocess,
        "run",
        lambda *a, **k: SimpleNamespace(
            returncode=0, stdout=_fake_status(running=True, reachable=True, state="running")
        ),
    )
    observed = orca_status.observe_orca_status()
    assert observed["app_running"] is True
    assert observed["reachable"] is True
    assert observed["runtime_state"] == "running"
    assert observed["reason"] is None
    assert "task_state" not in observed
    assert "worktree_owned" not in observed


def test_orca_timeout_and_invalid_json_are_unverified(monkeypatch):
    monkeypatch.setattr(orca_status.shutil, "which", lambda name: "/opt/orca")

    def timeout(*args, **kwargs):
        raise subprocess.TimeoutExpired("orca", kwargs.get("timeout"))

    monkeypatch.setattr(orca_status.subprocess, "run", timeout)
    assert orca_status.observe_orca_status()["reason"] == "timeout"
    monkeypatch.setattr(
        orca_status.subprocess,
        "run",
        lambda *a, **k: SimpleNamespace(returncode=0, stdout="not-json"),
    )
    assert orca_status.observe_orca_status()["reason"] == "invalid_response"


def test_fastapi_orca_status_endpoint_is_readonly_and_does_not_update_runtime(tmp_path,monkeypatch):
    monkeypatch.setattr(orca_status.shutil, "which", lambda name: "/opt/orca")
    monkeypatch.setattr(
        orca_status.subprocess,
        "run",
        lambda *a, **k: SimpleNamespace(
            returncode=0, stdout=_fake_status(running=False, reachable=False, state="not_running")
        ),
    )
    app=create_app(tmp_path/"runtime.sqlite3")
    with TestClient(app) as client:
        before=client.get("/events").json()
        response=client.get("/integrations/orca/status")
        after=client.get("/events").json()
        assert response.status_code==200
        assert response.json()["runtime_state"]=="not_running"
        assert response.json()["reachable"] is False
        assert before==after
