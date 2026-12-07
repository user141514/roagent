from __future__ import annotations

import threading
from pathlib import Path

import pytest


def tools(root: Path, *, disk: bool = False):
    from roagent.native_chat_tools import NativeTools
    return NativeTools(root, disk_metadata=disk, cancel=threading.Event())


def test_directory_evidence_is_real_bounded_and_nonmutating(tmp_path):
    (tmp_path / "data").mkdir()
    (tmp_path / "data" / "a.txt").write_text("abcd", encoding="utf8")
    (tmp_path / "top.txt").write_text("123", encoding="utf8")
    result = tools(tmp_path).execute("inspect_directory", {"path": str(tmp_path)})
    assert result["ok"] is True
    assert result["logical_bytes"] == 7
    assert result["files"] == 2
    assert result["measurement"] == "logical_file_bytes"
    assert result["complete"] is True
    assert (tmp_path / "top.txt").read_text() == "123"
    assert len(result["evidence_id"]) > 10


def test_workspace_file_read_is_allowed_but_secret_and_escape_denied(tmp_path):
    (tmp_path / "code.py").write_text("print(42)", encoding="utf8")
    (tmp_path / ".env").write_text("PRIVATE=secret", encoding="utf8")
    t = tools(tmp_path)
    assert t.execute("read_workspace_file", {"path": "code.py"})["text"] == "print(42)"
    assert t.execute("read_workspace_file", {"path": ".env"})["error"] == "permission_denied"
    escaped = t.execute("read_workspace_file", {"path": "../outside.txt"})
    assert escaped["error"] == "permission_denied"
    assert t.execute("read_workspace_file", {"path": "file:///C:/secrets"})["ok"] is False


def test_app_state_and_agent_credentials_are_not_model_readable(tmp_path):
    for folder in (".roagent", ".codex", ".omp", ".claude", ".devspace"):
        target = tmp_path / folder
        target.mkdir()
        (target / "settings.json").write_text('{"secret":"sentinel"}')
        result = tools(tmp_path).execute(
            "read_workspace_file", {"path": f"{folder}/settings.json"},
        )
        assert result["error"] == "permission_denied"
    (tmp_path / "credentials.json").write_text('{"secret":"sentinel"}')
    assert tools(tmp_path).execute(
        "read_workspace_file", {"path": "credentials.json"},
    )["error"] == "permission_denied"


def test_local_storage_is_an_explicit_separate_capability(tmp_path):
    assert tools(tmp_path).execute("list_drives", {})["error"] == "permission_denied"
    result = tools(tmp_path, disk=True).execute("list_drives", {})
    assert result["ok"] is True
    assert result["volumes"]
    for row in result["volumes"]:
        assert row["total_bytes"] >= row["free_bytes"] >= 0
        assert row["used_bytes"] == row["total_bytes"] - row["free_bytes"]


def test_tool_arguments_and_unknown_tools_cannot_execute_commands(tmp_path):
    t = tools(tmp_path)
    assert t.execute("powershell", {"command": "Remove-Item"})["error"] == "tool_not_allowed"
    assert t.execute("inspect_directory", {"path": str(tmp_path), "command": "bad"})["ok"] is False
    assert t.execute("inspect_directory", {"path": str(tmp_path), "max_entries": -1})["ok"] is False
    excessive = t.execute("inspect_directory", {"path": str(tmp_path), "max_entries": 10000000})
    assert excessive["ok"] is False


def test_cancelled_scan_never_reports_complete(tmp_path):
    from roagent.chat_providers import ProviderCancelled
    t = tools(tmp_path)
    t.cancel.set()
    with pytest.raises(ProviderCancelled):
        t.execute("inspect_directory", {"path": str(tmp_path)})


def test_scan_limit_is_not_reported_as_full_usage(tmp_path):
    for n in range(5):
        (tmp_path / f"{n}.bin").write_bytes(b"0123456789")
    result = tools(tmp_path).execute("inspect_directory", {"path": str(tmp_path), "max_entries": 2})
    assert result["complete"] is False
    assert result["logical_bytes"] <= 20
    assert result["limit_reached"] is True


def test_link_cannot_escape_the_selected_workspace(tmp_path):
    outside = tmp_path.parent / (tmp_path.name + "_external")
    outside.mkdir()
    (outside / "secret.txt").write_text("secret")
    try:
        (tmp_path / "linked").symlink_to(outside, target_is_directory=True)
    except OSError:
        pytest.skip("OS denies symlink creation")
    t = tools(tmp_path)
    assert t.execute("read_workspace_file", {"path": "linked/secret.txt"})["ok"] is False
    result = t.execute("inspect_directory", {"path": str(tmp_path)})
    assert result["files"] == 0
    assert result["skipped_links"] >= 1
