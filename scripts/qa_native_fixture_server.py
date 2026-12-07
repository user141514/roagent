"""Isolated acceptance server: scripted MODEL decisions, REAL read-only OS tools.
Never imports credentials or contacts a model provider; not a production entry.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import threading
from pathlib import Path

import uvicorn

from roagent import native_chat_api
from roagent.api import create_app
from roagent.chat_providers import ProviderCancelled


class Catalog:
    def catalog(self, _workspace):
        return {"available": True, "transport": "acceptance_fixture_only",
                "sdk_version": "fixture", "models": [{"provider": "fixture", "id": "scripted",
                "name": "Scripted model / real OS tools", "reasoning": False}]}
    def close(self):
        pass


class ScriptedModel:
    def __init__(self, cancel):
        self.cancel = cancel
        self.calls = 0
    def close(self):
        pass
    def generate(self, **kw):
        self.calls += 1
        objective = next(m["content"] for m in reversed(kw["messages"]) if m["role"] == "user")
        if "停止测试" in objective:
            self.cancel.wait(20)
            raise ProviderCancelled()
        parent = any(t["name"] == "delegate" for t in kw["tools"])
        if self.calls == 1:
            if parent and "两个" in objective:
                call = {"id": "delegate-1", "name": "delegate", "arguments": {"tasks": [
                    {"name": "D盘检查", "objective": "只读检查 D:/ 根目录，最多50项"},
                    {"name": "E盘检查", "objective": "只读检查 E:/ 根目录，最多50项"},
                ]}}
            elif not parent:
                target = "D:/" if "D:/" in objective else "E:/"
                call = {"id": "scan-1", "name": "inspect_directory",
                        "arguments": {"path": target, "max_entries": 50, "seconds": 1}}
            else:
                call = {"id": "drives-1", "name": "list_drives", "arguments": {}}
            return {"role": "assistant", "stopReason": "toolUse",
                    "content": [{"type": "toolCall", **call}]}
        result = json.loads(kw["messages"][-1]["content"][0]["text"])
        if "volumes" in result:
            lines = [
                "## 本机盘符容量", "", "|盘符|总容量 GiB|已用 GiB|剩余 GiB|",
                "|---|---:|---:|---:|",
            ]
            for row in result["volumes"]:
                if row.get("available"):
                    values = [
                        f"{row[k]/1073741824:.2f}"
                        for k in ("total_bytes", "used_bytes", "free_bytes")
                    ]
                    label = row["root"].rstrip("/\\")
                    lines.append("|" + label + "|" + "|".join(values) + "|")
            lines.extend(["", "- [x] 已调用本机只读工具", "- [x] 结果含时间戳与证据 ID",
                          "", "```text", "验收模型为脚本；容量来自真实操作系统。", "```"])
            answer = "\n".join(lines)
        elif "children" in result:
            assert len(result["children"]) == 2
            answer = (
                "## 两个子任务的汇总\n\n|子任务|状态|\n|---|---|\n"
                "|D盘|有限扫描|\n|E盘|有限扫描|\n\n"
                "只覆盖前50项，不代表整个盘符的占用。"
            )
        else:
            answer = (
                f"目录 {result.get('path')}：已观察 {result.get('entries_scanned', 0)} 项，"
                f"逻辑大小 {result.get('logical_bytes', 0)} 字节。有限扫描。"
            )
        for index in range(0, len(answer), 24):
            if self.cancel.wait(.18):
                raise ProviderCancelled()
            kw["on_delta"](answer[index:index+24])
        return {"role": "assistant", "stopReason": "stop",
                "content": [{"type": "text", "text": answer}]}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, required=True)
    parser.add_argument("--db", type=Path, required=True)
    args = parser.parse_args()
    if not args.db.parent.name.startswith("roagent-native-acceptance-"):
        raise SystemExit("Refusing a non-disposable database")
    os.environ["ROAGENT_PRIVATE_STATE_DIR"] = str(args.db.parent / "private")
    os.environ["ROAGENT_ORCA_SAFE_REAPER"] = "0"
    native_chat_api.ModelSDK = Catalog
    app = create_app(args.db, native_model_factory=ScriptedModel)
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=args.port,
                                         log_level="warning", access_log=False))
    def stop():
        sys.stdin.buffer.readline()
        server.should_exit = True
    threading.Thread(target=stop, daemon=True).start()
    server.run()


if __name__ == "__main__":
    main()
