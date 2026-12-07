"""Read-only live RoAgent -> OMP RPC auth probe (no login or inference)."""
from __future__ import annotations

import tempfile
from pathlib import Path

from fastapi.testclient import TestClient

from roagent.api import create_app


def main() -> None:
    with tempfile.TemporaryDirectory(prefix="roagent-omp-auth-smoke-") as temporary:
        app = create_app(Path(temporary) / "runtime.sqlite3")
        with TestClient(app, client=("127.0.0.1", 8134)) as client:
            denied = client.get("/studio/chat/auth/omp")
            assert denied.status_code == 403, "Local session guard unexpectedly failed"
            ticket = client.get("/studio/terminal-access").json()["token"]
            data = client.get("/studio/chat/auth/omp", headers={
                "X-RoAgent-Terminal-Key": ticket,
            })
            assert data.status_code == 200, data.status_code
            payload = data.json()
            assert payload["installed"] and payload["reachable"], "OMP RPC unavailable"
            authenticated = sorted(
                x["id"] for x in payload["providers"]
                if x["available"] and x["authenticated"]
            )
            print("RoAgent HTTP -> OMP RPC: PASS")
            print("Provider count:", len(payload["providers"]))
            print("Authenticated Provider IDs:", ", ".join(authenticated))
            print("No login, logout, tokens, or model requests were issued.")


if __name__ == "__main__":
    main()
