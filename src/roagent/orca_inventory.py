"""Bounded, read-only Orca Project / Worktree / Terminal inventory.

Orca controls its own records; this is external evidence, never a RoAgent
ResourceClaim, Git canonical identity, terminal ownership or Task completion.
CLI results are untrusted inputs: allowlist only selected fields and sizes.
No project/worktree/terminal mutations, process launches or user session reads.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from datetime import UTC, datetime
from typing import Any, TypedDict

from .orca_status import observe_orca_status

_ITEM_LIMIT = 100
_MAX_STDOUT_BYTES = 1_000_000
_TIMEOUT_SECONDS = 4.0


class OrcaProjectObservation(TypedDict):
    external_id: str
    display_name: str
    kind: str


class OrcaWorktreeObservation(TypedDict):
    external_id: str
    project_id: str | None
    host_id: str
    path: str
    display_name: str
    branch: str | None
    parent_id: str | None
    is_main_worktree: bool
    is_archived: bool


class OrcaInventoryObservation(TypedDict):
    installed: bool
    reachable: bool
    observed_at: str
    projects: list[OrcaProjectObservation]
    worktrees: list[OrcaWorktreeObservation]
    project_count: int | None
    worktree_count: int | None
    terminal_count: int | None
    terminal_host_scope: str | None
    truncated: bool
    problems: list[str]


def _string(obj: dict[str, Any], key: str, *, limit: int = 1024) -> str:
    value = obj.get(key)
    return value[:limit] if isinstance(value, str) else ""


def _optional_string(obj: dict[str, Any], key: str) -> str | None:
    value = _string(obj, key)
    return value or None


def _list_once(cli: str, args: tuple[str, ...]) -> dict[str, Any]:
    flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
    result = subprocess.run(
        [cli, *args, "--json"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=_TIMEOUT_SECONDS,
        check=False,
        creationflags=flags,
    )
    if result.returncode != 0 or len(result.stdout) > _MAX_STDOUT_BYTES:
        raise ValueError("cli_error")
    try:
        payload = json.loads(result.stdout)
    except (ValueError, TypeError) as error:
        raise ValueError("invalid_response") from error
    if not isinstance(payload, dict) or payload.get("ok") is not True:
        raise ValueError("runtime_unavailable")
    data = payload.get("result")
    if not isinstance(data, dict):
        raise ValueError("invalid_response")
    return data


def _bounded_count(value: object, default: int) -> int:
    if isinstance(value, int) and not isinstance(value, bool) and value >= default:
        return min(value, 10_000_000)
    return default


def observe_orca_inventory() -> OrcaInventoryObservation:
    """Never start Orca. Query each list once, preserving partial failure evidence."""
    status = observe_orca_status()
    snapshot: OrcaInventoryObservation = {
        "installed": status["installed"],
        "reachable": status["reachable"],
        "observed_at": datetime.now(UTC).isoformat(),
        "projects": [],
        "worktrees": [],
        "project_count": None,
        "worktree_count": None,
        "terminal_count": None,
        "terminal_host_scope": None,
        "truncated": False,
        "problems": [],
    }
    if not status["reachable"]:
        snapshot["problems"].append(status["reason"] or "runtime_unavailable")
        return snapshot
    cli = shutil.which("orca")
    if not cli:
        snapshot["reachable"] = False
        snapshot["problems"].append("cli_missing")
        return snapshot

    try:
        projects = _list_once(cli, ("project", "list")).get("projects")
        if not isinstance(projects, list):
            raise ValueError("invalid_response")
        snapshot["project_count"] = len(projects)
        snapshot["truncated"] |= len(projects) > _ITEM_LIMIT
        for item in projects[:_ITEM_LIMIT]:
            if not isinstance(item, dict):
                continue
            external_id = _string(item, "id", limit=256)
            if not external_id:
                continue
            snapshot["projects"].append(
                {
                    "external_id": external_id,
                    "display_name": _string(item, "displayName", limit=160),
                    "kind": _string(item, "kind", limit=30),
                }
            )
    except subprocess.TimeoutExpired:
        snapshot["problems"].append("projects:timeout")
    except (OSError, ValueError) as error:
        snapshot["problems"].append(
            "projects:invalid_response"
            if str(error) == "invalid_response"
            else "projects:unavailable"
        )

    try:
        data = _list_once(cli, ("worktree", "list", "--limit", str(_ITEM_LIMIT)))
        worktrees = data.get("worktrees")
        if not isinstance(worktrees, list):
            raise ValueError("invalid_response")
        snapshot["worktree_count"] = _bounded_count(data.get("totalCount"), len(worktrees))
        snapshot["truncated"] |= bool(data.get("truncated")) or len(worktrees) > _ITEM_LIMIT
        for item in worktrees[:_ITEM_LIMIT]:
            if not isinstance(item, dict):
                continue
            external_id = _string(item, "id", limit=512)
            path = _string(item, "path", limit=2048)
            host_id = _string(item, "hostId", limit=256)
            if not (external_id and path and host_id):
                continue
            snapshot["worktrees"].append(
                {
                    "external_id": external_id,
                    "project_id": _optional_string(item, "projectId"),
                    "host_id": host_id,
                    "path": path,
                    "display_name": _string(item, "displayName", limit=180),
                    "branch": _optional_string(item, "branch"),
                    "parent_id": _optional_string(item, "parentWorktreeId"),
                    "is_main_worktree": item.get("isMainWorktree") is True,
                    "is_archived": item.get("isArchived") is True,
                }
            )
    except subprocess.TimeoutExpired:
        snapshot["problems"].append("worktrees:timeout")
    except (OSError, ValueError) as error:
        snapshot["problems"].append(
            "worktrees:invalid_response"
            if str(error) == "invalid_response"
            else "worktrees:unavailable"
        )

    try:
        data = _list_once(cli, ("terminal", "list", "--limit", str(_ITEM_LIMIT)))
        terminals = data.get("terminals")
        if not isinstance(terminals, list):
            raise ValueError("invalid_response")
        snapshot["terminal_count"] = _bounded_count(data.get("totalCount"), len(terminals))
        host_scope = data.get("hostScope")
        if isinstance(host_scope, str):
            snapshot["terminal_host_scope"] = host_scope[:128]
        elif isinstance(host_scope, dict):
            host_ids = host_scope.get("hostIds")
            omitted_ids = host_scope.get("omittedHostIds")
            if isinstance(host_ids, list) and all(isinstance(item, str) for item in host_ids):
                snapshot["terminal_host_scope"] = (
                    "local" if host_ids == ["local"] else "multiple_or_remote"
                )
            if isinstance(omitted_ids, list) and omitted_ids:
                snapshot["truncated"] = True
        snapshot["truncated"] |= bool(data.get("truncated")) or len(terminals) > _ITEM_LIMIT
        # Deliberately never expose terminal previews, content, or command lines.
    except subprocess.TimeoutExpired:
        snapshot["problems"].append("terminals:timeout")
    except (OSError, ValueError) as error:
        snapshot["problems"].append(
            "terminals:invalid_response"
            if str(error) == "invalid_response"
            else "terminals:unavailable"
        )

    return snapshot
