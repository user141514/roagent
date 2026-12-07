"""Scope installed Codex Desktop lifecycle JS for REA static analysis.

Never executes extracted application code, reads user credentials, or adds
proprietary assets to the RoAgent product bundle.
"""
import hashlib
import importlib.util
import json
from pathlib import Path

utility = Path("D:/Tools/claude-style-study/inventory_asar.py")
spec = importlib.util.spec_from_file_location("asar_inventory", utility)
reader = importlib.util.module_from_spec(spec)
spec.loader.exec_module(reader)
asar = Path("C:/Program Files/WindowsApps/OpenAI.Codex_26.1007.2314.0_x64__2p2nqsd0c76g0/app/resources/app.asar")
root = Path("D:/Tools/roagent-ui-preview/rea-codex-desktop-scope-20261013")
root.mkdir(parents=True, exist_ok=True)
chosen = [
    ".vite/build/main-BklS_2Y2.js",
    "webview/assets/codex-micro-bridge-bcf34d89e4ed.js",
    "webview/assets/artifact-session-tab-content.electron-b054c59f10ad.js",
    "webview/assets/gate.electron-d84c033a0990.js",
]
header, base = reader.parse(asar)
entries = dict(reader.files_in(header))
result = []
for name in chosen:
    node = entries.get(name)
    if not node:
        continue
    raw = reader.read_chunk(asar, base, node, 6_000_000)
    if raw is None:
        continue
    dest = root / name.replace("/", "__").lstrip(".")
    dest.write_bytes(raw)
    result.append({"origin": name, "sha256": hashlib.sha256(raw).hexdigest(),
                   "bytes": len(raw)})
(root / "source-manifest.json").write_text(json.dumps(
    {"scope": "provisional static app lifecycle subset", "files": result},
    indent=2,
), encoding="utf-8")
print("CODEx_BUNDLE_EXTRACTED", len(result),
      "BYTES", sum(item["bytes"] for item in result))
