"""Bounded cleanup for Orca *supervised* worker terminals, not arbitrary CLIs.

Authoritative interface: orca orchestration worker-list / worker-release.
The Orca runtime alone owns PTYs and termination. We never inspect or kill PIDs.

Only a settled, reclaimable, exclusively owned agent terminal is eligible.
It must remain the same resource across two observations and five minutes.
Retained / unsupervised / active / uncertain or unavailable workers are safe.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from .orca_reaper_journal import OrcaReleaseJournal, ReaperJournalError

RECLAIM_AFTER_SECONDS = 300
POLL_SECONDS = 60
OFFLINE_POLL_SECONDS = 180
MAX_RELEASES_PER_SCAN = 2
_OUTPUT_CAP = 1_000_000
_DISPATCH_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_:-]{2,127}$")


class OrcaUncertain(RuntimeError):
    pass


@dataclass(frozen=True)
class Reclaimable:
    dispatch_id: str
    resource_id: str
    terminal_handle: str
    run_id: str
    worker_state: str


def _safe_candidate(row: object) -> Reclaimable | None:
    if not isinstance(row, dict):
        return None
    if row.get("terminalState") != "reclaimable":
        return None
    if row.get("workerState") not in ("succeeded", "failed"):
        return None
    dispatch_id = row.get("dispatchId")
    resource = row.get("resource")
    if not isinstance(dispatch_id, str) or not _DISPATCH_ID.fullmatch(dispatch_id):
        return None
    if not isinstance(resource, dict):
        return None
    if (
        resource.get("ownershipState") != "owned"
        or resource.get("releaseState") != "not_requested"
        or resource.get("ownerDispatchId") != dispatch_id
        or resource.get("originDispatchId") != dispatch_id
        or resource.get("retainedReason") is not None
        or not isinstance(resource.get("id"), str)
        or not resource["id"]
        or resource.get("terminalHandle") != row.get("agentTerminalHandle")
        or not isinstance(row.get("runId"), str)
    ):
        return None
    return Reclaimable(
        dispatch_id=dispatch_id,
        resource_id=resource["id"],
        terminal_handle=resource["terminalHandle"],
        run_id=row["runId"],
        worker_state=row["workerState"],
    )


def _call_orca(*args: str, timeout: int = 6) -> dict[str, Any]:
    cli = shutil.which("orca")
    if not cli:
        raise OrcaUncertain("orca_cli_missing")
    try:
        result = subprocess.run(
            [cli, *args, "--json"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            check=False,
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
        )
    except (OSError, subprocess.TimeoutExpired) as error:
        raise OrcaUncertain("orca_rpc_unreachable") from error
    if len(result.stdout) > _OUTPUT_CAP or len(result.stderr) > _OUTPUT_CAP:
        raise OrcaUncertain("orca_response_too_large")
    try:
        response = json.loads(result.stdout)
    except ValueError as error:
        raise OrcaUncertain("orca_invalid_json") from error
    if not isinstance(response, dict) or response.get("ok") is not True or result.returncode != 0:
        raise OrcaUncertain("orca_rpc_unavailable")
    body = response.get("result")
    if not isinstance(body, dict):
        raise OrcaUncertain("orca_invalid_shape")
    return body


class OrcaWorkerReaper:
    """Observe -> wait -> re-observe -> native release; no own PID killing."""

    def __init__(
        self,
        *,
        rpc: Callable[..., dict[str, Any]] = _call_orca,
        clock: Callable[[], float] = time.monotonic,
        grace_seconds: int = RECLAIM_AFTER_SECONDS,
        journal_path: Path | None = None,
    ):
        if grace_seconds < 1:
            raise ValueError("grace_seconds must be positive")
        self._rpc = rpc
        self._clock = clock
        self._grace = grace_seconds
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._seen: dict[str, tuple[Reclaimable, float, int]] = {}
        self._runtime_id: str | None = None
        self._blocked: set[str] = set()
        self._journal = OrcaReleaseJournal(journal_path) if journal_path else None
        self._last: dict[str, Any] = {
            "enabled": False,
            "reachable": False,
            "reason": "not_observed",
            "observed_at": None,
            "counts": {},
            "watching": [],
            "blocked_attempts": len(self._journal.blocked()) if self._journal else 0,
            "needs_review": self._journal.attention_count() if self._journal else 0,
            "last_release": self._journal.latest() if self._journal else None,
        }

    def state(self) -> dict[str, Any]:
        with self._lock:
            return {
                **self._last,
                "counts": dict(self._last["counts"]),
                "watching": [dict(row) for row in self._last["watching"]],
            }

    def _inventory(self) -> tuple[list[dict[str, Any]], dict[str, int], str]:
        status = self._rpc("status", timeout=5)
        runtime = status.get("runtime")
        if not isinstance(runtime, dict) or runtime.get("reachable") is not True:
            raise OrcaUncertain("orca_runtime_not_running")
        incarnation = runtime.get("runtimeId")
        if not isinstance(incarnation, str) or not incarnation.strip():
            raise OrcaUncertain("orca_runtime_identity_missing")
        snapshot = self._rpc("orchestration", "worker-list", timeout=7)
        workers = snapshot.get("workers")
        counts = snapshot.get("counts")
        if not isinstance(workers, list) or len(workers) > 5000 or not isinstance(counts, dict):
            raise OrcaUncertain("orca_worker_inventory_invalid")
        if not all(isinstance(item, dict) for item in workers):
            raise OrcaUncertain("orca_worker_inventory_invalid")
        states = (
            "active", "reclaimable", "retained",
            "release_pending", "release_unknown", "released",
        )
        count_values = {
            state: value for state, value in counts.items()
            if state in states and isinstance(value, int) and not isinstance(value, bool)
            and 0 <= value <= 5_000_000
        }
        return workers, count_values, incarnation

    def tick(self) -> dict[str, Any]:
        """One bounded scan. Overlapping probes are discarded, not queued."""
        if not self._lock.acquire(blocking=False):
            # Do not queue a second slow Orca probe behind an in-flight scan.
            return dict(self._last)
        try:
            now = self._clock()
            workers, counts, runtime_id = self._inventory()
            # An Orca daemon restart invalidates elapsed grace, even if a
            # future Dispatch accidentally reuses the same logical ID.
            if self._runtime_id != runtime_id:
                self._seen.clear()
                self._runtime_id = runtime_id
            blocked = self._journal.blocked() if self._journal else set(self._blocked)
            eligible: dict[str, Reclaimable] = {}
            # Duplicate dispatch IDs make all candidate identity ambiguous.
            duplicated: set[str] = set()
            for worker in workers:
                candidate = _safe_candidate(worker)
                if candidate is None:
                    continue
                if candidate.dispatch_id in eligible:
                    duplicated.add(candidate.dispatch_id)
                eligible[candidate.dispatch_id] = candidate
            for key in duplicated:
                eligible.pop(key, None)
            for key in tuple(self._seen):
                if key not in eligible:
                    self._seen.pop(key, None)
            for key, candidate in eligible.items():
                previous = self._seen.get(key)
                if previous is None or previous[0] != candidate:
                    self._seen[key] = (candidate, now, 1)
                else:
                    self._seen[key] = (candidate, previous[1], previous[2] + 1)

            last_release = self._last["last_release"]
            attempted = 0
            for key in sorted(eligible):
                if (
                    self._stop.is_set()
                    or attempted >= MAX_RELEASES_PER_SCAN
                    or key in blocked
                ):
                    continue
                candidate, first_seen, count = self._seen[key]
                if count < 2 or now - first_seen < self._grace:
                    continue
                # A second fresh snapshot fences any terminal takeover,
                # Dispatch reincarnation, user retention or release elsewhere.
                latest, _, fresh_runtime_id = self._inventory()
                matches = [
                    _safe_candidate(row) for row in latest
                    if row.get("dispatchId") == key
                ]
                if (
                    fresh_runtime_id != runtime_id
                    or matches != [candidate]
                    or self._stop.is_set()
                ):
                    self._seen.pop(key, None)
                    continue
                # Fence the external effect BEFORE sending the native close
                # RPC. A crash or timeout must not trigger a repeat after
                # either an app restart or a second concurrent RoAgent owner.
                if self._journal and not self._journal.claim(
                    key, candidate.resource_id, candidate.terminal_handle
                ):
                    blocked.add(key)
                    self._seen.pop(key, None)
                    continue
                attempted += 1
                blocked.add(key)
                self._blocked.add(key)
                state = "unknown"
                try:
                    receipt = self._rpc(
                        "orchestration", "worker-release", "--dispatch", key,
                        timeout=18,
                    )
                    if receipt.get("dispatchId") == key and receipt.get("state") in (
                        "released", "already_released", "retained",
                        "release_pending", "release_unknown",
                    ):
                        state = receipt["state"]
                except Exception:
                    # Includes transport interruption after possible process
                    # action. Keep a durable unknown fence, not a retry.
                    state = "unknown"
                finally:
                    if self._journal:
                        self._journal.settle(key, state)
                last_release = {
                    "dispatch_id": key,
                    "state": state,
                    "observed_at": datetime.now(UTC).isoformat(),
                }
                # Orca owns archival, identity recheck, and PTY termination.
                self._seen.pop(key, None)
            self._last = {
                "enabled": True,
                "reachable": True,
                "reason": None,
                "observed_at": datetime.now(UTC).isoformat(),
                "counts": counts,
                "blocked_attempts": len(blocked),
                "needs_review": self._journal.attention_count() if self._journal else 0,
                "watching": [
                    {
                        "dispatch_id": key,
                        "worker_state": record.worker_state,
                        "age_seconds": max(0, round(now - since)),
                        "eligible_in_seconds": max(0, round(self._grace - (now - since))),
                        "eligible": checks >= 2 and now - since >= self._grace,
                    }
                    for key, (record, since, checks) in sorted(self._seen.items())
                    if key not in blocked
                ][:50],
                "last_release": last_release,
            }
            return self.state_unlocked()
        except (OrcaUncertain, ReaperJournalError) as error:
            self._seen.clear()
            self._runtime_id = None
            self._last = {
                **self._last,
                "enabled": True,
                "reachable": False,
                "reason": str(error),
                "observed_at": datetime.now(UTC).isoformat(),
                "counts": {},
                "watching": [],
            }
            return self.state_unlocked()
        finally:
            self._lock.release()

    def state_unlocked(self) -> dict[str, Any]:
        """The caller must already own self._lock."""
        return {
            **self._last,
            "counts": dict(self._last["counts"]),
            "watching": [dict(row) for row in self._last["watching"]],
        }

    def start(self) -> None:
        with self._lock:
            if self._thread is not None:
                return
            self._stop.clear()
            self._last["enabled"] = True
            self._thread = threading.Thread(
                target=self._run,
                daemon=True,
                name="RoAgentOrcaNativeWorkerReaper",
            )
            self._thread.start()

    def _run(self) -> None:
        while not self._stop.is_set():
            status = self.tick()
            interval = POLL_SECONDS if status["reachable"] else OFFLINE_POLL_SECONDS
            if self._stop.wait(interval):
                break

    def close(self) -> None:
        self._stop.set()
        thread = self._thread
        if thread is not None and thread is not threading.current_thread():
            thread.join(timeout=2)
        self._thread = None
