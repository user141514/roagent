"""Extract only bounded, explicitly chosen local ASAR JavaScript for REA.

This creates analysis copies outside the RoAgent repository, never runs code,
does not extract credentials, account data, fonts, or entire applications.
"""
import hashlib
import importlib.util
import json
from pathlib import Path

tool=Path("D:/Tools/claude-style-study/inventory_asar.py")
spec=importlib.util.spec_from_file_location("asar_inventory", tool)
module=importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
source=Path("C:/Users/Administrator/AppData/Local/AnthropicClaude/app-2.16120.0/resources/app.asar")
output=Path("D:/Tools/roagent-ui-preview/rea-claude-lifecycle-scope-20261013")
output.mkdir(parents=True,exist_ok=True)
selected=[
    ".vite/build/index.pre.js",
    ".vite/build/index.chunk-Dp-z0Dv3.js",
    ".vite/build/index.chunk-1uNYWM78.js",
    ".vite/build/index.chunk-IorLLZxX.js",
]
header,base=module.parse(source)
entries=dict(module.files_in(header))
receipts=[]
for name in selected:
    node=entries.get(name)
    if not node:continue
    payload=module.read_chunk(source,base,node,10_000_000)
    if payload is None:continue
    dest=output / name.lstrip(".").replace("/","__")
    dest.write_bytes(payload)
    receipts.append({"source_in_asar":name, "sha256":hashlib.sha256(payload).hexdigest(),
                     "byte_count":len(payload),"output":str(dest)})
(output / "manifest.json").write_text(json.dumps({
    "asar_sha256":hashlib.sha256(source.read_bytes()).hexdigest(),
    "limitation":"ASAR has 6 recorded unpacked integrity contradictions; these are only local static slices",
    "files":receipts,
},indent=2))
print("SELECTED_JS_FILES",len(receipts),"BYTES",sum(x["byte_count"] for x in receipts))
