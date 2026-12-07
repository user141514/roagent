"""Isolated HTTP protocol simulator + real RoAgent API/tool execution.

The upstream endpoint in this file is a deterministic local test server, NOT a
real model. No credentials, tasks or files from a production session are used.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
import threading
from datetime import UTC, datetime
from pathlib import Path

import uvicorn
from fastapi import HTTPException, Request
from fastapi.responses import StreamingResponse

from roagent import api_chat_model
from roagent.api import create_app
from roagent.chat_credentials import ChatCredentials


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, required=True)
    parser.add_argument("--db", type=Path, required=True)
    args = parser.parse_args()
    if not args.db.parent.name.startswith("roagent-api-acceptance-"):
        raise SystemExit("Refusing a non-disposable database")
    base = f"http://127.0.0.1:{args.port}/test-api/v1"
    os.environ["ROAGENT_PRIVATE_STATE_DIR"] = str(args.db.parent / "private")
    os.environ["ROAGENT_ORCA_SAFE_REAPER"] = "0"
    os.environ["OPENAI_API_KEY"] = "test-local-api-key-only"
    os.environ["OPENAI_BASE_URL"] = base
    ChatCredentials().update(model="protocol-simulator", base_url=base,
                             api_protocol="chat_completions")
    # Only in this isolated HTTP protocol simulator: provide TWO mock model
    # identities so the real Electron UI can exercise per-turn switching.
    # Production still authenticates its actual official model catalog.
    api_chat_model.check_api_connection = lambda **_: {
        "status": "connected", "key_accepted": True, "model_listed": True,
        "suggested_models": [],
        "available_models": ["protocol-simulator", "protocol-simulator-secondary"],
    }
    app = create_app(args.db)
    observed = []

    @app.post("/test-api/v1/chat/completions")
    async def protocol_simulator(request: Request):
        payload = await request.json()
        assert request.headers.get("authorization") == "Bearer test-local-api-key-only"
        assert payload["model"] in (
            "protocol-simulator", "protocol-simulator-secondary",
        ) and payload["stream"] is True
        messages = payload["messages"]
        objective = next(m["content"] for m in reversed(messages) if m["role"] == "user")
        names = [t["function"]["name"] for t in payload.get("tools", [])]
        observed.append({
            "model": payload["model"], "tool_names": names,
            "last_role": messages[-1]["role"],
        })
        tool = None
        answer = ""
        if messages[-1]["role"] != "tool":
            if "两个" in objective and "delegate" in names:
                tool = {"id": "delegate-1", "type": "function", "function": {
                    "name": "delegate", "arguments": json.dumps({"tasks": [
                        {"name": "D盘检查", "objective": "检查 D:/ 根目录，有限只读扫描"},
                        {"name": "E盘检查", "objective": "检查 E:/ 根目录，有限只读扫描"},
                    ]}, ensure_ascii=False),
                }}
            elif "根目录" in objective:
                target = "D:/" if "D:/" in objective else "E:/"
                tool = {"id": "directory-1", "type": "function", "function": {
                    "name": "inspect_directory", "arguments": json.dumps({
                        "path": target, "seconds": 1, "max_entries": 50,
                    }),
                }}
            elif "停止测试" not in objective:
                tool = {"id": "drives-1", "type": "function", "function": {
                    "name": "list_drives", "arguments": "{}",
                }}
        else:
            result = json.loads(messages[-1]["content"])
            if "volumes" in result:
                lines = ["## 本机盘符容量", "", "|盘符|总容量 GiB|已用 GiB|剩余 GiB|",
                         "|---|---:|---:|---:|"]
                for row in result["volumes"]:
                    if row.get("available"):
                        values = [f"{row[k]/1073741824:.2f}"
                                  for k in ("total_bytes", "used_bytes", "free_bytes")]
                        lines.append("|" + row["root"].rstrip("/\\") + "|" + "|".join(values) + "|")
                lines += ["", "- [x] 调用了真实只读工具", "", "```text",
                          "此为本地 API 协议测试，模型回复由测试服务生成。", "```"]
                answer = "\n".join(lines)
            elif "children" in result:
                assert len(result["children"]) == 2
                answer = ("## 两个子任务的汇总\n\n|子任务|状态|\n|---|---|\n"
                          "|D盘|有限扫描|\n|E盘|有限扫描|\n\n仅检查有限目录项，不代表整盘占用。")
            else:
                answer = (f"目录 {result.get('path')} 已扫描 {result.get('entries_scanned')} 项，"
                          f"逻辑大小 {result.get('logical_bytes')} 字节；有限只读扫描。")

        async def stream():
            def frame(delta, finish=None):
                return "data: " + json.dumps({"id": "local-response", "choices": [{
                    "index": 0, "delta": delta, "finish_reason": finish,
                }]}, ensure_ascii=False) + "\n\n"
            if "停止测试" in objective:
                yield ": test heartbeat\n\n"
                await asyncio.sleep(15)
                yield frame({"content": "not expected"}, "stop")
            elif tool:
                yield frame({"tool_calls": [{"index": 0, **tool}]})
                await asyncio.sleep(.05)
                yield frame({}, "tool_calls")
            else:
                for start in range(0, len(answer), 20):
                    yield frame({"content": answer[start:start+20]})
                    await asyncio.sleep(.15)
                yield frame({}, "stop")
            yield "data: [DONE]\n\n"
        return StreamingResponse(stream(), media_type="text/event-stream")

    @app.post("/studio/qa/seed-work-handoff")
    def seed_work_handoff(request: Request):
        """Isolated completed Chat+Sub evidence; never dispatch any model."""
        if request.headers.get("x-roagent-terminal-key") != app.state.terminal_key:
            raise HTTPException(status_code=403)
        runtime = app.state.chat_runtime
        from roagent.local_terminal import verified_worktree

        source = runtime.create_conversation(
            provider="api_agent", worktree=verified_worktree(str(Path.cwd())),
            model_provider="api", model_id="protocol-simulator",
            create_request_id="qa-handoff-seed-conversation",
        )
        record_id = "qa_completed_chat_turn"
        stamp = datetime.now(UTC).isoformat()
        with runtime._tx() as db:
            db.execute(
                """INSERT INTO chat_turns
                   (id,conversation_id,request_id,text,reply,status,error_code,
                    model_id,execution_scope,allow_delegation,created_at,updated_at)
                   VALUES (?,?,?,?,?,'completed',NULL,?,'workspace',1,?,?)""",
                (
                    record_id, source["id"], "qa-complete-sub-turn",
                    "完成两个 Sub 的只读源码调研，然后准备交给 Work 人工复核。",
                    "两个独立子智能体已提供源码读取证据，Work 仍须人工确认启动。",
                    "protocol-simulator", stamp, stamp,
                ),
            )
            def emit(kind, identity, data):
                runtime._event(
                    db, source["id"], record_id, kind, data=data,
                )
            emit("agent.started", "main", {"agent_id": "main", "name": "主智能体"})
            for idx, label in enumerate(("执行与工具", "Work 交接"), 1):
                agent = f"child_{idx}"
                emit("agent.started", agent, {
                    "agent_id": agent, "parent_agent_id": "main", "name": label,
                })
                emit("model.started", agent, {"agent_id": agent, "round_id": 1})
                emit("tool.started", agent, {
                    "agent_id": agent, "call_id": f"read_{idx}",
                    "name": "read_workspace_file",
                    "arguments": {"path": f"docs/qa_source_{idx}.md"},
                })
                emit("tool.completed", agent, {
                    "agent_id": agent, "call_id": f"read_{idx}",
                    "name": "read_workspace_file",
                    "result": {"ok": True, "evidence_id": f"ev_fixture_{idx}"},
                })
                emit("agent.completed", agent, {
                    "agent_id": agent, "parent_agent_id": "main", "name": label,
                    "partial": False, "evidence_ids": [f"ev_fixture_{idx}"],
                })
            emit("agent.completed", "main", {
                "agent_id": "main", "name": "主智能体", "partial": False,
            })
            emit("completed", "main", {"error_code": None})
        return {
            "kind": "synthetic_persisted_chat_source_no_model",
            "conversation_id": source["id"], "turn_id": record_id,
        }

    @app.get("/studio/qa/receipts")
    def receipts(request: Request):
        if request.headers.get("x-roagent-terminal-key") != app.state.terminal_key:
            raise HTTPException(status_code=403)
        return {"simulated": True, "external_model_requests": 0, "requests": observed}

    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=args.port,
                                         log_level="warning", access_log=False))
    def stop():
        sys.stdin.buffer.readline()
        server.should_exit = True
    threading.Thread(target=stop, daemon=True).start()
    server.run()


if __name__ == "__main__":
    main()
