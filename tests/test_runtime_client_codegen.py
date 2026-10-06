from __future__ import annotations

import hashlib
import json
from pathlib import Path

from roagent.api import create_app

ROOT = Path(__file__).resolve().parents[1]
OPENAPI_PATH = ROOT / "frontend" / "openapi.json"
SCHEMA_PATH = ROOT / "frontend" / "src" / "runtime-client" / "schema.d.ts"


def test_openapi_snapshot_matches_current_fastapi_contract(tmp_path):
    expected = create_app(tmp_path / "schema.sqlite3").openapi()
    committed = json.loads(OPENAPI_PATH.read_text(encoding="utf-8"))

    assert committed == expected


def test_generated_types_are_bound_to_exact_openapi_snapshot():
    digest = hashlib.sha256(OPENAPI_PATH.read_bytes()).hexdigest()
    first_line = SCHEMA_PATH.read_text(encoding="utf-8").splitlines()[0]

    assert first_line == f"// RoAgent-OpenAPI-SHA256: {digest}"


def test_runtime_client_contract_keeps_execution_evidence_routes_private():
    schema = json.loads(OPENAPI_PATH.read_text(encoding="utf-8"))
    paths = schema["paths"]

    assert "/tasks/{task_id}" in paths
    assert "/tasks/{task_id}/artifacts" in paths
    assert "/artifacts" in paths
    assert "/artifacts/{artifact_id}" in paths
    assert "/events" in paths
    assert "/leases/{lease_id}" in paths

    for path in paths:
        assert "/start" not in path
        assert "/succeed" not in path
        assert "/fail" not in path
        assert "/cancel-confirm" not in path
        assert "/upload" not in path
        assert "/download" not in path
        assert "/discover" not in path
        assert "/delete" not in path
