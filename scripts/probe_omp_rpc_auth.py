"""Read-only OMP JSONL RPC auth inventory. Never initiates login or inference.

Run with: python scripts/probe_omp_rpc_auth.py
"""
import json
import os
from pathlib import Path
import queue
import shutil
import subprocess
import threading


def main():
    npm = Path(os.environ["APPDATA"]) / "npm" / "node_modules" / "@oh-my-pi" / "pi-coding-agent" / "dist" / "cli.js"
    bun = shutil.which("bun")
    if not bun or not npm.is_file():
        raise SystemExit("OMP/Bun is not installed")
    process = subprocess.Popen(
        [bun, str(npm), "--mode", "rpc", "--no-tools", "--no-extensions", "--no-skills",
         "--no-rules", "--no-session", "--no-ui", "--cwd", os.getcwd()],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
        text=True, encoding="utf-8", errors="replace", bufsize=1,
    )
    inbox = queue.Queue(maxsize=128)

    def read():
        for line in process.stdout:
            try:
                message = json.loads(line)
                if message.get("id") in {"probe-auth", "probe-model", "probe-models"}:
                    inbox.put(message)
            except ValueError:
                continue

    threading.Thread(target=read, daemon=True).start()
    try:
        process.stdin.write(json.dumps({"id": "probe-auth", "type": "get_login_providers"}) + "\n")
        process.stdin.flush()
        response = inbox.get(timeout=24)
        assert response.get("type") == "response", response
        assert response.get("success") is True, response
        providers = response.get("data", {}).get("providers")
        assert isinstance(providers, list), response
        print(json.dumps({"ok": True, "providers": [
            {"id": p.get("id"), "available": p.get("available"), "authenticated": p.get("authenticated")}
            for p in providers if p.get("authenticated")
        ]}, ensure_ascii=False))
        for command, identifier in (("get_state", "probe-model"), ("get_available_models", "probe-models")):
            process.stdin.write(json.dumps({"id": identifier, "type": command}) + "\n")
            process.stdin.flush()
            answer = inbox.get(timeout=40)
            assert answer.get("id") == identifier and answer.get("success"), answer
            if command == "get_state":
                active = (answer.get("data") or {}).get("model") or {}
                print("Selected OMP model:", active.get("provider"), active.get("id"))
            else:
                items = (answer.get("data") or {}).get("models") or []
                print("Available OMP models:", len(items))
                print("Models matching authenticated providers:", [
                    (item.get("provider"), item.get("id")) for item in items
                    if item.get("provider") in {p.get("id") for p in providers if p.get("authenticated")}
                ][:12])
    finally:
        process.terminate()
        try:
            process.wait(timeout=4)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=4)


if __name__ == "__main__":
    main()
