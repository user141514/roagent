"""Transport-only OMP RPC probe with an isolated profile and a FAKE API key.

No existing credential files are read or modified and the fake key should
receive HTTP 401 rather than produce a paid model response. Prints no tokens.
"""
from __future__ import annotations

import json
import os
import pathlib
import queue
import shutil
import subprocess
import tempfile
import threading
import time


def main():
    bun = shutil.which("bun")
    script = (pathlib.Path(os.environ["APPDATA"]) / "npm" / "node_modules" /
              "@oh-my-pi" / "pi-coding-agent" / "dist" / "cli.js")
    if not bun or not script.is_file():
        print("OMP executable not available")
        return 2

    with tempfile.TemporaryDirectory(prefix="roagent-omp-transport-isolated-") as tmp:
        env = dict(os.environ)
        env["PI_CODING_AGENT_DIR"] = str(pathlib.Path(tmp) / "agent")
        # Do not inherit any ambient service/API keys into this isolated test.
        for key in tuple(env):
            if any(term in key.upper() for term in (
                "_API_KEY", "_ACCESS_TOKEN", "_AUTH_TOKEN", "_SECRET_KEY",
            )) and key != "DEVSPACE_TRUST_PROXY":
                env.pop(key, None)
        args = [
            bun, str(script), "--mode", "rpc", "--no-tools", "--no-extensions",
            "--no-skills", "--no-rules", "--no-session", "--no-ui",
            "--model", "deepseek/deepseek-flash",
            "--api-key", "ROAGENT_FAKE_INVALID_TEST_KEY_NOT_REAL",
        ]
        process = subprocess.Popen(
            args, env=env, cwd=os.getcwd(), stdin=subprocess.PIPE,
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            text=True, encoding="utf-8", errors="replace", bufsize=1,
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
        )
        inbox = queue.Queue(maxsize=100)
        def read():
            for line in process.stdout:
                try:
                    item = json.loads(line)
                    if isinstance(item, dict):
                        inbox.put(item, timeout=2)
                except (ValueError, queue.Full):
                    return
            inbox.put(None)

        threading.Thread(target=read, daemon=True).start()
        ident = 0
        def command(op, timeout=30, **fields):
            nonlocal ident
            ident += 1
            code = "probe-" + str(ident)
            process.stdin.write(json.dumps({"id":code, "type":op, **fields})+"\n")
            process.stdin.flush()
            end=time.monotonic()+timeout
            while time.monotonic()<end:
                try:
                    record=inbox.get(timeout=min(2,max(.05,end-time.monotonic())))
                except queue.Empty:
                    continue
                if record is None:
                    raise RuntimeError("OMP process exited before response")
                if record.get("type")=="response" and record.get("id")==code:
                    return record
                if record.get("type") in ("agent_end","auto_retry_start"):
                    inbox.put(record)
            raise TimeoutError(op+" reply timed out")

        try:
            print("ISOLATED_PROFILE=True",flush=True)
            state=command("get_state",timeout=35)
            model=(state.get("data") or {}).get("model") or {}
            print("MODEL_SELECTED", model.get("provider"), model.get("id"),flush=True)
            if not state.get("success") or model.get("provider")!="deepseek":
                print("NO_VALID_MODEL=TRUE",flush=True)
                return 1
            retry=command("set_auto_retry",enabled=False)
            assert retry.get("success") is True
            print("AUTO_RETRY_DISABLED=True",flush=True)
            started=command("prompt", message="Reply exactly TEST_ONLY.", timeout=25)
            print("PROMPT_ADMITTED",started.get("success") is True,flush=True)
            until=time.monotonic()+55
            terminal=False
            while time.monotonic()<until:
                try:
                    event=inbox.get(timeout=min(2,max(.05,until-time.monotonic())))
                except queue.Empty:
                    continue
                if event is None:
                    print("TRANSPORT_LOST=TRUE",flush=True)
                    break
                if event.get("type")=="agent_end":
                    terminal=True
                    for msg in event.get("messages",[]):
                        if isinstance(msg,dict) and msg.get("role")=="assistant":
                            reason=msg.get("stopReason")
                            error=str(msg.get("errorMessage") or "")
                            classification=(
                                "401/auth" if "401" in error or "unauthorized" in error.lower()
                                else "connection" if "Unable to connect" in error
                                else "failed" if reason=="error" else str(reason)
                            )
                            print("TERMINAL",classification, "error_length",len(error),flush=True)
                    break
            print("TERMINAL_OBSERVED",terminal,flush=True)
            return 0 if terminal else 1
        finally:
            process.terminate()
            try:
                process.wait(timeout=3)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=4)


if __name__=="__main__":
    raise SystemExit(main())
