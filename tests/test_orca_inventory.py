from __future__ import annotations

import subprocess

from fastapi.testclient import TestClient

from roagent import orca_inventory
from roagent.api import create_app


def _status(*, ready: bool) -> dict:
    return {
        "installed": True,
        "reachable": ready,
        "app_running": ready,
        "runtime_state": "ready" if ready else "not_running",
        "graph_state": "ready" if ready else "not_running",
        "observed_at": "2026-10-12T17:00:00+00:00",
        "reason": None if ready else "not_running",
    }


def _items(command: tuple[str, ...]) -> dict:
    if command == ("project", "list"):
        return {
            "projects": [
                {
                    "id": "repo:123",
                    "displayName": "research",
                    "kind": "git",
                    "providerIdentity": "secret account ignored",
                }
            ]
        }
    if command[:2] == ("worktree", "list"):
        return {
            "worktrees": [
                {
                    "id": "wt:main",
                    "projectId": "repo:123",
                    "hostId": "local",
                    "path": "E:/research",
                    "displayName": "main",
                    "branch": "refs/heads/main",
                    "parentWorktreeId": None,
                    "isMainWorktree": True,
                    "isArchived": False,
                    "preview": "private terminal output must not be exposed",
                    "agents": [{"instructions": "private content"}],
                },
                {
                    "id": "wt:child",
                    "projectId": "repo:123",
                    "hostId": "local",
                    "path": "E:/research-child",
                    "displayName": "child",
                    "branch": "refs/heads/feat",
                    "parentWorktreeId": "wt:main",
                    "isMainWorktree": False,
                    "isArchived": False,
                },
            ],
            "totalCount": 2,
            "truncated": False,
        }
    if command[:2] == ("terminal", "list"):
        return {
            "terminals": [],
            "totalCount": 0,
            "hostScope": {"hostIds": ["local"], "omittedHostIds": []},
        }
    raise AssertionError(f"Unexpected external CLI list: {command}")


def test_inventory_unavailable_without_running_cli(monkeypatch):
    monkeypatch.setattr(orca_inventory, "observe_orca_status", lambda: _status(ready=False))
    monkeypatch.setattr(
        orca_inventory, "_list_once", lambda *args: (_ for _ in ()).throw(
            AssertionError("Do not query Orca inventories when stopped")
        ),
    )
    actual = orca_inventory.observe_orca_inventory()
    assert actual["installed"] is True
    assert actual["reachable"] is False
    assert actual["project_count"] is None
    assert actual["worktree_count"] is None
    assert actual["terminal_count"] is None
    assert actual["problems"] == ["not_running"]


def test_inventory_mirrors_only_bounded_allowlisted_fields(monkeypatch):
    monkeypatch.setattr(orca_inventory, "observe_orca_status", lambda: _status(ready=True))
    monkeypatch.setattr(orca_inventory.shutil, "which", lambda name: "/opt/orca")
    commands = []

    def list_once(cli, args):
        commands.append((cli, args))
        return _items(args)

    monkeypatch.setattr(orca_inventory, "_list_once", list_once)
    actual = orca_inventory.observe_orca_inventory()
    assert actual["reachable"] is True
    assert actual["project_count"] == 1
    assert actual["worktree_count"] == 2
    assert actual["terminal_count"] == 0
    assert actual["terminal_host_scope"] == "local"
    assert actual["worktrees"][1]["parent_id"] == "wt:main"
    assert actual["worktrees"][0]["is_main_worktree"] is True
    assert actual["worktrees"][0]["host_id"] == "local"
    assert "preview" not in actual["worktrees"][0]
    assert "agents" not in actual["worktrees"][0]
    assert "providerIdentity" not in actual["projects"][0]
    assert commands == [
        ("/opt/orca", ("project", "list")),
        ("/opt/orca", ("worktree", "list", "--limit", "100")),
        ("/opt/orca", ("terminal", "list", "--limit", "100")),
    ]


def test_inventory_partial_timeout_does_not_claim_no_terminals(monkeypatch):
    monkeypatch.setattr(orca_inventory, "observe_orca_status", lambda: _status(ready=True))
    monkeypatch.setattr(orca_inventory.shutil, "which", lambda name: "/opt/orca")

    def list_once(cli, args):
        if args[:2] == ("terminal", "list"):
            raise subprocess.TimeoutExpired("orca", 4)
        return _items(args)

    monkeypatch.setattr(orca_inventory, "_list_once", list_once)
    actual = orca_inventory.observe_orca_inventory()
    assert actual["worktree_count"] == 2
    assert actual["terminal_count"] is None
    assert actual["problems"] == ["terminals:timeout"]


def test_inventory_truncates_external_rows(monkeypatch):
    monkeypatch.setattr(orca_inventory, "observe_orca_status", lambda: _status(ready=True))
    monkeypatch.setattr(orca_inventory.shutil, "which", lambda name: "/opt/orca")

    def list_once(cli, args):
        data = _items(args)
        if args[:2] == ("worktree", "list"):
            data["worktrees"] = data["worktrees"] * 60
            data["totalCount"] = 125
            data["truncated"] = True
        return data

    monkeypatch.setattr(orca_inventory, "_list_once", list_once)
    actual = orca_inventory.observe_orca_inventory()
    assert len(actual["worktrees"]) == 100
    assert actual["worktree_count"] == 125
    assert actual["truncated"] is True


def test_inventory_api_read_only_has_no_runtime_events(tmp_path, monkeypatch):
    monkeypatch.setattr(orca_inventory, "observe_orca_status", lambda: _status(ready=True))
    monkeypatch.setattr(orca_inventory.shutil, "which", lambda name: "/opt/orca")
    monkeypatch.setattr(orca_inventory, "_list_once", lambda cli, args: _items(args))

    app = create_app(tmp_path / "runtime.sqlite3")
    with TestClient(app) as client:
        before = client.get("/events").json()
        response = client.get("/integrations/orca/inventory")
        after = client.get("/events").json()
        assert response.status_code == 200
        assert response.json()["project_count"] == 1
        assert response.json()["worktree_count"] == 2
        assert response.json()["terminal_count"] == 0
        assert before == after
