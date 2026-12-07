"""Bounded real Windows PTY readiness/command echo diagnostic.

Works only on RoAgent's own checkout and uses one owned terminal.
"""
from __future__ import annotations

import time

from roagent.local_terminal import LocalTerminalManager


def main() -> None:
    manager = LocalTerminalManager()
    seen = 0
    try:
        record = manager.create(worktree="E:/roagent", preset="powershell")
        terminal = manager.get(record["terminal_id"])
        print("created", record["terminal_id"], "alive", record["running"], flush=True)
        first = time.monotonic() + 18
        while time.monotonic() < first:
            data = terminal.read(seen)
            seen = data["cursor"]
            if data["output"]:
                print("INITIAL", repr(data["output"][-320:]), flush=True)
            if "PS " in data["output"]:
                print("PROMPT_READY", flush=True)
                break
            time.sleep(.25)
        terminal.send("Write-Output 'ROAGENT_PTY_DIAG_PASS'\r")
        print("SENT", flush=True)
        until = time.monotonic() + 24
        while time.monotonic() < until:
            data = terminal.read(seen)
            seen = data["cursor"]
            if data["output"]:
                print("OUTPUT", repr(data["output"][-800:]), flush=True)
            if "ROAGENT_PTY_DIAG_PASS" in data["output"]:
                print("MARKER_FOUND",flush=True)
                break
            if not data["running"]:
                raise AssertionError("PTY exited before output")
            time.sleep(.25)
        else:
            raise AssertionError("PTY command timed out")
    finally:
        manager.shutdown()
        print("SHUTDOWN",flush=True)


if __name__ == "__main__":
    main()
