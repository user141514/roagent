from __future__ import annotations

import subprocess
from types import SimpleNamespace

from fastapi.testclient import TestClient

from roagent.api import create_app
from roagent.local_git import observe_local_git


def test_local_git_returns_unknown_when_not_checkout(tmp_path):
    report = observe_local_git(root=tmp_path)
    assert report["available"] is False
    assert report["reason"] == "not_a_source_checkout"
    assert report["worktrees"] == []


def test_local_git_has_bounded_git_porcelain_parser(tmp_path, monkeypatch):
    (tmp_path / ".git").mkdir()

    def fake_run(args, **kwargs):
        assert args[:2] == ["git", "--no-optional-locks"]
        assert args[4:7] == ["worktree", "list", "--porcelain"]
        assert kwargs["timeout"] == 3.0
        return SimpleNamespace(
            returncode=0,
            stdout=(
                "worktree E:/roagent\n"
                "HEAD abc123\n"
                "branch refs/heads/main\n\n"
                "worktree E:/worktrees/fix\n"
                "HEAD def456\n"
                "detached\n\n"
            ),
        )

    import roagent.local_git as module

    monkeypatch.setattr(module.subprocess, "run", fake_run)
    report = observe_local_git(root=tmp_path)
    assert report["available"] is True
    assert len(report["worktrees"]) == 2
    assert report["worktrees"][0]["branch"] == "refs/heads/main"
    assert report["worktrees"][1]["detached"] is True
    assert report["worktrees"][1]["branch"] is None


def test_local_git_timeout_is_unknown(tmp_path, monkeypatch):
    (tmp_path / ".git").mkdir()
    import roagent.local_git as module

    def timeout(*args, **kwargs):
        raise subprocess.TimeoutExpired("git", 3.0)

    monkeypatch.setattr(module.subprocess, "run", timeout)
    report = observe_local_git(root=tmp_path)
    assert report["available"] is False
    assert report["reason"] == "timeout"
    assert report["worktrees"] == []




def test_source_repo_uses_verified_metadata_without_waiting_for_git(tmp_path, monkeypatch):
    import roagent.local_git as module

    git_dir = tmp_path / ".git"
    (git_dir / "refs" / "heads").mkdir(parents=True)
    (git_dir / "config").write_text("[core]\nrepositoryformatversion = 0\n")
    (git_dir / "HEAD").write_text("ref: refs/heads/main\n")
    (git_dir / "refs" / "heads" / "main").write_text("a" * 40)
    monkeypatch.setattr(module, "__file__", str(tmp_path / "src" / "roagent" / "local_git.py"))
    def must_not_spawn_git(*args, **kwargs):
        raise AssertionError("Source checkout verification cannot wait for Git")

    monkeypatch.setattr(module.subprocess, "run", must_not_spawn_git)
    fallback = module.observe_local_git(root=tmp_path)
    assert fallback["available"] is True
    assert fallback["reason"] == "source_root_verified_without_git_cli"
    assert len(fallback["worktrees"]) == 1
    assert fallback["worktrees"][0]["path"] == str(tmp_path)
    assert fallback["worktrees"][0]["branch"] == "refs/heads/main"
    assert fallback["worktrees"][0]["head"] == "a" * 40
    assert fallback["worktrees"][0]["detached"] is False


def test_main_source_checkout_terminal_verification_does_not_spawn_git(tmp_path, monkeypatch):
    from roagent import local_git, local_terminal

    repo = tmp_path
    git_dir = repo / ".git"
    git_dir.mkdir()
    (git_dir / "config").write_text("[core]\n", encoding="utf-8")
    (git_dir / "HEAD").write_text("ref: refs/heads/feature\n", encoding="utf-8")
    monkeypatch.setattr(local_git, "__file__", str(repo / "src" / "roagent" / "local_git.py"))

    def no_subprocess(*args, **kwargs):
        raise AssertionError("New terminal must not block on Git or Orca")

    monkeypatch.setattr(local_git.subprocess, "run", no_subprocess)
    monkeypatch.setattr(local_terminal, "observe_local_git", local_git.observe_local_git)
    monkeypatch.setattr(
        local_terminal, "allowed_worktree_paths",
        lambda: (_ for _ in ()).throw(AssertionError("Orca must not be queried")),
    )
    assert local_terminal.verified_worktree(str(repo)) == local_terminal._canonical(str(repo))

def test_local_git_api_does_not_emit_runtime_events(tmp_path, monkeypatch):
    import roagent.api as api

    monkeypatch.setattr(
        api,
        "observe_local_git",
        lambda: {
            "observed_at": "2026-10-12T10:00:00+00:00",
            "available": True,
            "repository_root": "E:/roagent",
            "worktrees": [
                {
                    "path": "E:/roagent",
                    "branch": "refs/heads/main",
                    "head": "abc",
                    "bare": False,
                    "detached": False,
                }
            ],
            "reason": None,
        },
    )
    with TestClient(create_app(tmp_path / "runtime.sqlite3")) as client:
        before = client.get("/events").json()
        response = client.get("/integrations/local-git")
        after = client.get("/events").json()
        assert response.status_code == 200
        assert response.json()["available"] is True
        assert response.json()["worktrees"][0]["path"] == "E:/roagent"
        assert before == after
