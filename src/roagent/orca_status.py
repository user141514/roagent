"""Read-only bounded Orca runtime health observation.

This is presentation evidence from an external application, never Task, Worktree
ResourceClaim, Dispatch, completion, or lease authority for RoAgent Runtime Core.
The probe never starts Orca, lists user conversations, or performs mutations.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from datetime import UTC, datetime
from typing import TypedDict


class OrcaStatusSnapshot(TypedDict):
    installed: bool
    reachable: bool
    app_running: bool
    runtime_state: str
    graph_state: str
    observed_at: str
    reason: str | None


def observe_orca_status(*, timeout_seconds: float = 3.0) -> OrcaStatusSnapshot:
    """Read the Orca CLI's non-mutating status --json contract once."""
    observed_at = datetime.now(UTC).isoformat()
    snapshot: OrcaStatusSnapshot = {
        "installed": False,
        "reachable": False,
        "app_running": False,
        "runtime_state": "unknown",
        "graph_state": "unknown",
        "observed_at": observed_at,
        "reason": None,
    }
    cli = shutil.which("orca")
    if not cli:
        snapshot["runtime_state"] = "unavailable"
        snapshot["reason"] = "cli_missing"
        return snapshot

    snapshot["installed"] = True
    try:
        flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
        process = subprocess.run(
            [cli, "status", "--json"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
            timeout=timeout_seconds,
            creationflags=flags,
        )
    except subprocess.TimeoutExpired:
        snapshot["reason"] = "timeout"
        return snapshot
    except OSError:
        snapshot["reason"] = "cli_unavailable"
        return snapshot

    if process.returncode != 0:
        snapshot["reason"] = "cli_error"
        return snapshot
    try:
        payload = json.loads(process.stdout)
    except (ValueError, TypeError):
        snapshot["reason"] = "invalid_response"
        return snapshot

    if not isinstance(payload, dict) or payload.get("ok") is not True:
        snapshot["reason"] = "runtime_unavailable"
        return snapshot
    result = payload.get("result")
    if not isinstance(result, dict):
        snapshot["reason"] = "invalid_response"
        return snapshot

    runtime = result.get("runtime")
    app = result.get("app")
    graph = result.get("graph")
    if not isinstance(runtime, dict) or not isinstance(app, dict):
        snapshot["reason"] = "invalid_response"
        return snapshot
    if not isinstance(graph, dict):
        graph = {}

    state = runtime.get("state")
    graph_state = graph.get("state")
    snapshot["runtime_state"] = state if isinstance(state, str) and state else "unknown"
    snapshot["graph_state"] = (
        graph_state if isinstance(graph_state, str) and graph_state else "unknown"
    )
    snapshot["app_running"] = app.get("running") is True
    snapshot["reachable"] = runtime.get("reachable") is True
    if not snapshot["reachable"]:
        snapshot["reason"] = "not_running" if state == "not_running" else "runtime_unavailable"
    return snapshot
