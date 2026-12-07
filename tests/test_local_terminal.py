from __future__ import annotations

import os
import sys
from types import SimpleNamespace

from fastapi.testclient import TestClient

from roagent import local_terminal
from roagent.api import create_app


class FakePTY:
    pid = 72590

    def __init__(self):
        self.alive = True
        self.received: list[str] = []
        self.size = (25, 100)

    def isalive(self):
        return self.alive

    def read(self, size=4096):
        raise EOFError("Synthetic PTY has no reader")

    def write(self, text):
        self.received.append(text)

    def setwinsize(self, rows, cols):
        self.size = (rows, cols)

    def terminate(self, force=False):
        self.alive = False


class FakeSpawner:
    last: FakePTY | None = None
    last_kwargs: dict | None = None
    last_command: str | None = None

    @classmethod
    def spawn(cls, *args, **kwargs):
        cls.last = FakePTY()
        cls.last_command = args[0]
        cls.last_kwargs = kwargs
        return cls.last


def _ready(tmp_path, monkeypatch):
    allowed = {local_terminal._canonical(str(tmp_path))}
    monkeypatch.setattr(local_terminal, "allowed_worktree_paths", lambda: allowed)
    monkeypatch.setattr(local_terminal, "agent_command_present", lambda _: True)
    monkeypatch.setitem(sys.modules, "winpty", SimpleNamespace(PtyProcess=FakeSpawner))
    app = create_app(tmp_path / "runtime.sqlite3")
    return TestClient(app, client=("127.0.0.1", 8002))


def test_powershell_startup_sets_literal_worktree_without_policy_override():
    command = local_terminal._powershell_launch_command(
        r"C:\repo\Bob's & Co"
    )
    assert " -NoExit -Command " in command
    assert "Set-Location -LiteralPath 'C:\\repo\\Bob''s & Co'" in command
    assert "-ExecutionPolicy" not in command


def test_owned_pty_removes_only_inherited_codex_powershell_modules(monkeypatch):
    from pathlib import Path

    injected = str(
        Path.home() / ".cache" / "codex-runtimes" /
        "codex-primary-runtime" / "dependencies" / "native" /
        "powershell" / "Modules"
    )
    trusted = r"C:\Windows\System32\WindowsPowerShell\v1.0\Modules"
    original = injected + os.pathsep + trusted
    monkeypatch.setenv("PSModulePath", original)
    env = local_terminal._terminal_child_environment("powershell")
    module_path = next(value for key, value in env.items() if key.casefold() == "psmodulepath")
    assert module_path == trusted
    assert os.environ["PSMODULEPATH"] == original

    monkeypatch.setattr(local_terminal, "codex_child_environment", lambda: {
        "PSModulePath": original,
        "HTTPS_PROXY": "http://127.0.0.1:7897",
        "NO_PROXY": "localhost",
    })
    codex_env = local_terminal._terminal_child_environment("codex")
    assert codex_env["PSModulePath"] == trusted
    assert codex_env["HTTPS_PROXY"] == "http://127.0.0.1:7897"


def test_terminal_api_local_auth_and_single_explicit_creation(tmp_path, monkeypatch):
    with _ready(tmp_path, monkeypatch) as client:
        denied = client.get(
            "/studio/terminal-access", headers={"Origin": "http://attacker.tld"}
        )
        assert denied.status_code == 403
        access = client.get("/studio/terminal-access")
        assert access.status_code == 200
        token = access.json()["token"]
        headers = {"X-RoAgent-Terminal-Key": token, "Origin": "http://127.0.0.1:5178"}
        before = client.get("/events").json()
        assert client.post("/studio/terminals", json={
            "worktree": str(tmp_path), "preset": "powershell",
        }).status_code == 403

        created = client.post("/studio/terminals", json={
            "worktree": str(tmp_path), "preset": "powershell", "cols": 100, "rows": 30,
        }, headers=headers)
        assert created.status_code == 200, created.text
        terminal_id = created.json()["terminal_id"]
        assert created.json()["worktree"] == local_terminal._canonical(str(tmp_path))
        assert "Set-Location -LiteralPath" in FakeSpawner.last_command
        assert len(client.get("/studio/terminals", headers=headers).json()) == 1
        assert client.get("/events").json() == before

        submitted = client.post(
            f"/studio/terminals/{terminal_id}/input",
            json={"data": "Write-Output OK\\r"}, headers=headers,
        )
        assert submitted.status_code == 204
        assert FakeSpawner.last.received == ["Write-Output OK\\r"]

        manager = client.app.state.terminal_manager
        manager.get(terminal_id).append("PROMPT_OK\\r\\n")
        observed = client.get(
            f"/studio/terminals/{terminal_id}/output?cursor=0", headers=headers,
        )
        assert observed.status_code == 200
        assert "PROMPT_OK" in observed.json()["output"]

        assert client.post(
            f"/studio/terminals/{terminal_id}/resize",
            json={"rows": 50, "cols": 180}, headers=headers,
        ).status_code == 204
        assert FakeSpawner.last.size == (50, 180)
        renamed = client.patch(
            f"/studio/terminals/{terminal_id}",
            json={"title": "Claude · research"}, headers=headers,
        )
        assert renamed.status_code == 200
        assert renamed.json()["title"] == "Claude · research"
        assert client.delete(f"/studio/terminals/{terminal_id}", headers=headers).status_code == 204
        assert FakeSpawner.last.alive is False
        assert client.get("/studio/terminals", headers=headers).json() == []
        assert client.get("/events").json() == before


def test_nonlocal_and_cross_site_terminal_access_denied(tmp_path, monkeypatch):
    with _ready(tmp_path, monkeypatch) as client:
        token = client.get("/studio/terminal-access").json()["token"]
        for bad_origin in ("https://site.example", "http://site.example", "http://[invalid"):
            response = client.get(
                "/studio/terminals", headers={
                    "Origin": bad_origin, "X-RoAgent-Terminal-Key": token,
                }
            )
            assert response.status_code == 403
        response = client.get(
            "/studio/terminals",
            headers={"X-RoAgent-Terminal-Key": token, "Sec-Fetch-Site": "cross-site"},
        )
        assert response.status_code == 403
        assert client.post(
            "/studio/terminals",
            json={"worktree": "C:/Windows/System32", "preset": "powershell"},
            headers={"X-RoAgent-Terminal-Key": token},
        ).status_code == 409

    bad_client = TestClient(create_app(tmp_path / "remote.sqlite3"), client=("192.0.2.55", 8002))
    with bad_client:
        assert bad_client.get("/studio/terminal-access").status_code == 403


def test_manual_git_project_can_open_native_pty_without_runtime_task(tmp_path, monkeypatch):
    import roagent.api as api

    local_path = local_terminal._canonical(str(tmp_path))
    monkeypatch.setattr(local_terminal, "allowed_worktree_paths", lambda: set())
    fake_git = {
        "observed_at": "2026-10-12T18:00:00+00:00",
        "available": True,
        "repository_root": local_path,
        "worktrees": [{
            "path": local_path,
            "branch": "refs/heads/main",
            "head": "abc",
            "bare": False,
            "detached": False,
        }],
        "reason": None,
    }
    monkeypatch.setattr(api, "observe_local_git", lambda root=None: fake_git)
    monkeypatch.setattr(local_terminal, "observe_local_git", lambda root=None: fake_git)
    monkeypatch.setitem(sys.modules, "winpty", SimpleNamespace(PtyProcess=FakeSpawner))
    app = create_app(tmp_path / "manual.sqlite3")
    with TestClient(app, client=("127.0.0.1", 8200)) as client:
        ticket = client.get("/studio/terminal-access").json()["token"]
        headers = {"X-RoAgent-Terminal-Key": ticket}
        prior = client.get("/events").json()
        response = client.post(
            "/studio/projects/inspect", json={"path": str(tmp_path)}, headers=headers
        )
        assert response.status_code == 200
        assert response.json()["available"] is True
        assert len(response.json()["worktrees"]) == 1
        terminal = client.post(
            "/studio/terminals",
            headers=headers,
            json={"worktree": str(tmp_path), "preset": "powershell"},
        )
        assert terminal.status_code == 200
        assert terminal.json()["worktree"] == local_path
        assert client.get("/events").json() == prior


def test_verified_git_checkout_does_not_block_on_orca(tmp_path, monkeypatch):
    git_path = local_terminal._canonical(str(tmp_path))
    fake_git = {
        "available": True,
        "worktrees": [{"path": git_path}],
    }
    monkeypatch.setattr(local_terminal, "observe_local_git", lambda root=None: fake_git)

    def unexpected_orca():
        raise AssertionError("Local Git checkout should not query Orca to open a PTY")

    monkeypatch.setattr(local_terminal, "allowed_worktree_paths", unexpected_orca)
    assert local_terminal.verified_worktree(str(tmp_path)) == git_path


def test_network_share_is_not_a_local_worktree():
    try:
        local_terminal.verified_worktree(r"\\\\server\\share\\repo")
    except local_terminal.TerminalError as error:
        assert "本机磁盘" in str(error)
    else:
        raise AssertionError("UNC network worktree was accepted")


def test_session_output_bounded_and_truncation():
    process = FakePTY()
    terminal = local_terminal.TerminalSession(
        terminal_id="test",
        worktree="C:\\test",
        title="test",
        preset="powershell",
        created_at="2026-10-12T00:00:00+00:00",
        pty=process,
    )
    terminal.append("A" * 95_000)
    terminal.append("B" * 95_000)
    result = terminal.read(0)
    assert result["truncated"] is True
    assert "B" in result["output"]
    assert result["cursor"] > 0
    assert len(result["output"]) <= 65536


def test_shutdown_terminates_owned_terminal(tmp_path, monkeypatch):
    proxy_env = {"HTTPS_PROXY": "http://127.0.0.1:7897", "NO_PROXY": "localhost"}
    monkeypatch.setattr(local_terminal, "codex_child_environment", lambda: proxy_env)
    with _ready(tmp_path, monkeypatch) as client:
        token = client.get("/studio/terminal-access").json()["token"]
        created = client.post(
            "/studio/terminals",
            headers={"X-RoAgent-Terminal-Key": token},
            json={"worktree": str(tmp_path), "preset": "codex"},
        )
        assert created.status_code == 200
        assert FakeSpawner.last.received == ["codex --no-daemon\r"]
        assert FakeSpawner.last_kwargs["env"] == proxy_env
    assert FakeSpawner.last.alive is False

def test_handoff_terminal_creation_request_id_is_atomic_and_scoped(tmp_path, monkeypatch):
    created_processes = []
    def spawn(*args, **kwargs):
        process = FakePTY()
        created_processes.append(process)
        return process

    monkeypatch.setenv("ROAGENT_PRIVATE_STATE_DIR", str(tmp_path / "private"))
    with _ready(tmp_path, monkeypatch) as client:
        monkeypatch.setattr(FakeSpawner, "spawn", spawn)
        key = client.get("/studio/terminal-access").json()["token"]
        headers = {"X-RoAgent-Terminal-Key": key}
        root = local_terminal._canonical(str(tmp_path))
        proposal = client.post("/studio/work/handoffs", headers=headers, json={
            "request_id": "handoff-identity-123456", "worktree": root,
            "task_text": "Review the prior Chat evidence only; no automatic commands.",
        })
        assert proposal.status_code == 200
        handoff = proposal.json()
        payload = {
            "worktree": root, "preset": "powershell",
            "request_id": "terminal-for-" + handoff["id"],
        }
        first = client.post("/studio/terminals", headers=headers, json=payload)
        again = client.post("/studio/terminals", headers=headers, json=payload)
        assert first.status_code == again.status_code == 200
        assert first.json()["terminal_id"] == again.json()["terminal_id"]
        assert len(created_processes) == 1
        assert len(client.get("/studio/terminals", headers=headers).json()) == 1

        target = "/studio/work/handoffs/" + handoff["id"]
        for _ in range(2):
            attached = client.post(target + "/attach", headers=headers, json={
                "terminal_id": first.json()["terminal_id"],
            })
            assert attached.status_code == 200
            assert attached.json()["status"] == "attached"
        assert len(created_processes) == 1
        assert client.post("/studio/terminals", headers=headers, json={
            **payload, "cols": 120,
        }).status_code == 409
        assert len(created_processes) == 1

        assert client.delete(
            "/studio/terminals/" + first.json()["terminal_id"], headers=headers,
        ).status_code == 204
        closed_repeat = client.post("/studio/terminals", headers=headers, json=payload)
        assert closed_repeat.status_code == 409
        assert len(created_processes) == 1


def test_terminal_idempotency_key_validation_and_independent_sessions(tmp_path, monkeypatch):
    with _ready(tmp_path, monkeypatch) as client:
        key = client.get("/studio/terminal-access").json()["token"]
        headers = {"X-RoAgent-Terminal-Key": key}
        for bad in ("x", "a" * 129, "space in request id"):
            invalid = client.post("/studio/terminals", headers=headers, json={
                "worktree": str(tmp_path), "preset": "powershell",
                "request_id": bad,
            })
            assert invalid.status_code in (409, 422)
        assert client.get("/studio/terminals", headers=headers).json() == []

        default = client.post("/studio/terminals", headers=headers, json={
            "worktree": str(tmp_path), "preset": "powershell",
        })
        key_scoped = client.post("/studio/terminals", headers=headers, json={
            "worktree": str(tmp_path), "preset": "powershell",
            "request_id": "separate-pty-123456",
        })
        assert default.status_code == key_scoped.status_code == 200
        assert default.json()["terminal_id"] != key_scoped.json()["terminal_id"]

