from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
from pathlib import Path

from roagent.api import create_app

ROOT = Path(__file__).resolve().parents[1]
FRONTEND = ROOT / "frontend"
OPENAPI_PATH = FRONTEND / "openapi.json"
SCHEMA_PATH = FRONTEND / "src" / "runtime-client" / "schema.d.ts"


def main() -> int:
    schema = create_app(ROOT / ".roagent" / "schema-only.sqlite3").openapi()
    OPENAPI_PATH.write_text(
        json.dumps(schema, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )

    npm = shutil.which("npm")
    if npm is None:
        raise RuntimeError("npm is required to generate the TypeScript runtime client")

    subprocess.run(
        [
            npm,
            "--prefix",
            str(FRONTEND),
            "exec",
            "--",
            "openapi-typescript",
            str(OPENAPI_PATH),
            "-o",
            str(SCHEMA_PATH),
        ],
        check=True,
        cwd=ROOT,
    )

    digest = hashlib.sha256(OPENAPI_PATH.read_bytes()).hexdigest()
    generated = SCHEMA_PATH.read_text(encoding="utf-8")
    SCHEMA_PATH.write_text(
        f"// RoAgent-OpenAPI-SHA256: {digest}\n{generated}",
        encoding="utf-8",
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
