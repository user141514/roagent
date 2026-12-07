"""Read-only detection of installed local AI CLIs.

Detect executables on this API process's PATH only; do not start agents,
read credentials, open app profiles, or claim account/session availability.
Orca is an orchestrator, not a supported direct-terminal agent preset.
"""
from __future__ import annotations

import shutil
from datetime import UTC, datetime
from typing import Literal, TypedDict


class LocalAgentCLI(TypedDict):
    name: Literal["codex", "claude", "orca"]
    label: str
    kind: Literal["coding_agent", "orchestrator"]
    detected: bool
    terminal_preset_supported: bool


class LocalAgentDiscovery(TypedDict):
    observed_at: str
    agents: list[LocalAgentCLI]


_NAMES: tuple[tuple[str, str, str, bool], ...] = (
    ("codex", "Codex CLI", "coding_agent", True),
    ("claude", "Claude Code", "coding_agent", True),
    ("orca", "Orca", "orchestrator", False),
)


def agent_command_present(preset: str) -> bool:
    """Availability only; does not claim successful authentication or model reachability."""
    return preset in {"codex", "claude"} and bool(shutil.which(preset))


def discover_local_agents() -> LocalAgentDiscovery:
    return {
        "observed_at": datetime.now(UTC).isoformat(),
        "agents": [
            {
                "name": name,
                "label": label,
                "kind": kind,
                "detected": bool(shutil.which(name)),
                "terminal_preset_supported": launchable,
            }
            for name, label, kind, launchable in _NAMES
        ],
    }
