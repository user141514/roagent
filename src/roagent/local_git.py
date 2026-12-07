"""Read-only local Git checkout discovery for the installed RoAgent source.

The current source checkout is the only fixed root. No user-selected filesystem
paths, arbitrary Git commands or writes are accepted. Git observations are NOT
Runtime Core worktree ownership, Orca identity, or execution authorization.
"""
from __future__ import annotations

import os
import subprocess
from datetime import UTC, datetime
from pathlib import Path
from typing import TypedDict


class GitWorktreeObservation(TypedDict):
    path: str
    branch: str | None
    head: str | None
    bare: bool
    detached: bool


class LocalGitObservation(TypedDict):
    observed_at: str
    available: bool
    repository_root: str | None
    worktrees: list[GitWorktreeObservation]
    reason: str | None


def _verified_source_root(path: Path) -> GitWorktreeObservation | None:
    """Fast, read-only proof for this installed checkout, without spawning Git.

    The source root is part of the application installation; arbitrary paths
    and sibling worktrees are never trusted based on a .git directory alone.
    """
    source_root = Path(__file__).resolve().parents[2]
    if os.path.normcase(os.path.realpath(path)) != os.path.normcase(
        os.path.realpath(source_root)
    ):
        return None
    git = path / ".git"
    head_file = git / "HEAD"
    if not (git.is_dir() and (git / "config").is_file() and head_file.is_file()):
        return None
    try:
        if head_file.stat().st_size > 512:
            return None
        head_line = head_file.read_text(encoding="utf-8").strip()
        if head_line.startswith("ref: refs/heads/"):
            branch = head_line.removeprefix("ref: ")
            parts = branch.split("/")
            if (
                len(branch) > 255 or "\\" in branch
                or any(part in ("", ".", "..") for part in parts)
            ):
                return None
            ref = git / branch
            head = ref.read_text(encoding="ascii").strip() if ref.is_file() else None
            detached = False
        elif len(head_line) == 40 and all(c in "0123456789abcdef" for c in head_line):
            branch, head, detached = None, head_line, True
        else:
            return None
    except (OSError, UnicodeError, ValueError):
        return None
    return {
        "path": str(path),
        "branch": branch,
        "head": head if head and len(head) == 40 else None,
        "bare": False,
        "detached": detached,
    }


def observe_local_git(
    *,
    root: Path | None = None,
    timeout_seconds: float = 3.0,
) -> LocalGitObservation:
    path = (root if root is not None else Path(__file__).resolve().parents[2])
    output: LocalGitObservation = {
        "observed_at": datetime.now(UTC).isoformat(),
        "available": False,
        "repository_root": None,
        "worktrees": [],
        "reason": None,
    }
    # The main Work terminal must never depend on starting Git for Windows.
    # On PC2 the installed Electron process could serve /health while this
    # Git subprocess path hung for >28s, leaving workspace selection empty.
    trusted = _verified_source_root(path)
    if trusted is not None:
        output.update({
            "available": True,
            "repository_root": str(path),
            "worktrees": [trusted],
            "reason": "source_root_verified_without_git_cli",
        })
        return output
    if not (path / ".git").exists():
        output["reason"] = "not_a_source_checkout"
        return output
    try:
        flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
        result = subprocess.run(
            ["git", "--no-optional-locks", "-C", str(path), "worktree", "list", "--porcelain"],
            text=True,
            capture_output=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout_seconds,
            check=False,
            creationflags=flags,
        )
    except subprocess.TimeoutExpired:
        # Non-source repositories remain unverified if Git cannot complete.
        # The installed source root was handled above without this subprocess.
        output["reason"] = "timeout"
        return output
    except OSError:
        output["reason"] = "git_unavailable"
        return output
    if result.returncode != 0 or len(result.stdout) > 65_536:
        output["reason"] = "git_unavailable"
        return output

    records = []
    for paragraph in result.stdout.split("\n\n"):
        row = {}
        for line in paragraph.splitlines():
            key, _, value = line.partition(" ")
            if key in {"worktree", "HEAD", "branch", "bare", "detached"}:
                row[key] = value
        if not row.get("worktree"):
            continue
        records.append(
            {
                "path": row["worktree"][:2048],
                "branch": row.get("branch") or None,
                "head": row.get("HEAD") or None,
                "bare": "bare" in row,
                "detached": "detached" in row,
            }
        )
        if len(records) == 100:
            break

    output["available"] = True
    output["repository_root"] = str(path)
    output["worktrees"] = records
    return output
