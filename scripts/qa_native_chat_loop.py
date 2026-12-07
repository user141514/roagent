"""Explicit real-model acceptance of RoAgent's own tool/agent loop.

Read-only observations, bounded 4 model requests in single-agent mode, no
external agent CLI. Does not touch production Chat history or retry failures.
"""
from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

from roagent.native_chat_loop import NativeChatEngine


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--team", action="store_true")
    parser.add_argument("--model", default="openai-codex/gpt-5.6-terra")
    args = parser.parse_args()
    events = []
    chunks = []
    started = time.monotonic()

    def emit(kind, data):
        events.append({"kind": kind, "data": data})
        if kind != "agent.delta":
            print(json.dumps({"event": kind, "agent": data.get("agent_id"),
                              "name": data.get("name"), "at": round(time.monotonic()-started, 2)},
                             ensure_ascii=True), flush=True)

    task = (
        "请查看本机各个盘符的容量、已用和剩余空间。必须调用 list_drives 获取真实数据，"
        "不要扫描文件目录，不要委派，输出中文Markdown表格，标注GiB，不要估计。"
    )
    if args.team:
        task = (
            "请实际委派两个子智能体：一个检查D盘根目录占用构成，一个检查E盘根目录占用构成。"
            "每个只调用一次inspect_directory，参数max_entries=5000,seconds=5。"
            "他们必须用真实工具，只读不修改；主智能体汇总其证据为中文Markdown表格，"
            "明确这是有限扫描，不要称为完整磁盘占用。"
        )
    engine = NativeChatEngine(on_event=emit, disk_metadata=True, max_requests=10 if args.team else 4)
    try:
        answer = engine.generate(worktree=str(Path.cwd()), model=args.model, text=task, history=[],
            thread_id=None, on_thread=lambda _: None, on_delta=chunks.append)
        evidence = [e for e in events if e["kind"] == "tool.completed"]
        assert evidence, "No real tool evidence"
        if args.team:
            assert len({e["data"]["agent_id"] for e in events
                        if e["kind"] == "agent.started"}) == 3
        else:
            assert any(e["data"]["name"] == "list_drives" for e in evidence)
        assert "".join(chunks) == answer
        target = Path("D:/Tools/roagent-ui-preview/roagent-electron-chat-work-evidence")
        target.mkdir(parents=True, exist_ok=True)
        suffix = "team" if args.team else "single"
        (target / f"native-loop-{suffix}.json").write_text(json.dumps({
            "task": task, "model": args.model, "elapsed_s": round(time.monotonic()-started, 2),
            "answer": answer, "events": events,
        }, ensure_ascii=False, indent=2), encoding="utf8")
        print("NATIVE_LOOP_REAL_TOOL_PASS", len(answer), "chars", len(chunks), "chunks", flush=True)
    finally:
        engine.close()


if __name__ == "__main__":
    main()
