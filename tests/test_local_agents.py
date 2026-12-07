from __future__ import annotations

from fastapi.testclient import TestClient

from roagent import local_agents
from roagent.api import create_app


def test_cli_discovery_reads_path_without_executing_agents(monkeypatch):
    checked: list[str] = []

    def fake_which(name: str) -> str | None:
        checked.append(name)
        return {"codex": "C:/codex.cmd", "orca": "C:/orca.exe"}.get(name)

    monkeypatch.setattr(local_agents.shutil, "which", fake_which)
    observed = local_agents.discover_local_agents()
    by_name = {item["name"]: item for item in observed["agents"]}
    assert checked == ["codex", "claude", "orca"]
    assert by_name["codex"]["detected"] is True
    assert by_name["codex"]["terminal_preset_supported"] is True
    assert by_name["claude"]["detected"] is False
    assert by_name["orca"]["detected"] is True
    assert by_name["orca"]["terminal_preset_supported"] is False
    assert local_agents.agent_command_present("codex") is True
    assert local_agents.agent_command_present("claude") is False
    assert local_agents.agent_command_present("orca") is False


def test_agent_inventory_is_restricted_and_readonly(tmp_path, monkeypatch):
    monkeypatch.setattr(local_agents.shutil, "which", lambda _: None)
    app = create_app(tmp_path / "runtime.sqlite3")
    with TestClient(app, client=("127.0.0.1", 9001)) as client:
        prior = client.get("/events").json()
        assert client.get("/studio/agents").status_code == 403
        ticket = client.get("/studio/terminal-access").json()["token"]
        response = client.get(
            "/studio/agents",
            headers={"X-RoAgent-Terminal-Key": ticket},
        )
        assert response.status_code == 200
        assert len(response.json()["agents"]) == 3
        assert all(not item["detected"] for item in response.json()["agents"])
        assert client.get("/events").json() == prior


def test_codex_preset_not_started_when_cli_missing(tmp_path, monkeypatch):
    from roagent import local_terminal

    monkeypatch.setattr(local_terminal, "agent_command_present", lambda _: False)

    def cannot_create_worktree(_: str):
        raise AssertionError("Do not touch worktree when CLI is absent")

    monkeypatch.setattr(local_terminal, "verified_worktree", cannot_create_worktree)
    manager = local_terminal.LocalTerminalManager()
    try:
        try:
            manager.create(worktree=str(tmp_path), preset="codex")
        except local_terminal.TerminalError as error:
            assert "PATH" in str(error)
        else:
            raise AssertionError("Missing Codex CLI was allowed")
        assert manager.list() == []
    finally:
        manager.shutdown()
