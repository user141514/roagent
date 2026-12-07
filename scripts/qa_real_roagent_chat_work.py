"""REAL RoAgent model tests: independent Chat, then Chat/Sub -> Work handoff.

No fake model, other provider, or CLI acting as the model. Uses the already
saved encrypted DeepSeek Key and current RoAgent-owned APIs in a disposable
FastAPI/SQLite instance. Work may create exactly one new Markdown file in
E:/roagent/docs, never edit existing files. Never retry uncertain turns.

Usage:
  uv run python scripts/qa_real_roagent_chat_work.py --case chat
  uv run python scripts/qa_real_roagent_chat_work.py --case sub-work
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import os
import time
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

from fastapi.testclient import TestClient

from roagent.api import create_app
from roagent.chat_credentials import ChatCredentials

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "docs" / "ROAGENT_FEATURE_OVERVIEW_REAL_SUB_VERIFIED_20261017.md"
MODEL = "deepseek-v4-flash"
BOUND = 150


def valid_owner() -> None:
    if os.environ.get("ROAGENT_PRIVATE_STATE_DIR"):
        raise RuntimeError("Refuse redirected Chat credential state")
    cfg, key = ChatCredentials().api_snapshot()
    if (not key or cfg["base_url"] != "https://api.deepseek.com/anthropic"
            or cfg["api_protocol"] != "anthropic_messages" or cfg["model"] != MODEL):
        raise RuntimeError("Current stored DeepSeek identity no longer matches expected")
    if not (ROOT / ".git").exists() or not (ROOT / "src" / "roagent").exists():
        raise RuntimeError("Source workspace no longer matches RoAgent")


def inspect_turn(client: TestClient, headers: dict, conv: str,
                 expected_turn: int, timeout: float = BOUND) -> dict:
    deadline = time.monotonic() + timeout
    latest = None
    while time.monotonic() < deadline:
        response = client.get(f"/studio/chat/conversations/{conv}", headers=headers)
        if response.status_code != 200:
            raise RuntimeError(f"Chat history HTTP {response.status_code}")
        latest = response.json()
        if len(latest["turns"]) >= expected_turn:
            turn = latest["turns"][expected_turn - 1]
            if turn["status"] in {"completed", "unknown", "failed", "cancelled"}:
                return latest
        time.sleep(.30)
    if latest and len(latest["turns"]) >= expected_turn:
        turn = latest["turns"][expected_turn - 1]
        if turn["status"] in {"running", "queued", "cancelling"}:
            client.post(
                f"/studio/chat/conversations/{conv}/turns/{turn['id']}/stop",
                headers=headers,
            )
    raise RuntimeError("Turn exceeded bounded waiting period; stop requested, no resend")


def chat(client: TestClient, headers: dict, prompt: str,
         *, scope: str, sub: bool) -> tuple[dict, dict]:
    identifier = "real" + uuid4().hex[:18]
    created = client.post("/studio/chat/conversations", headers=headers, json={
        "provider": "api_agent", "worktree": str(ROOT),
        "model_provider": "api", "model_id": MODEL,
        "request_id": identifier + "c",
    })
    if created.status_code != 200:
        raise RuntimeError(f"Chat creation HTTP {created.status_code}")
    c = created.json()
    accepted = client.post(f"/studio/chat/conversations/{c['id']}/turns",
        headers=headers, json={
            "request_id": identifier + "t",
            "text": prompt,
            "model_id": MODEL,
            "execution_scope": scope,
            "allow_delegation": sub,
        })
    if accepted.status_code != 200:
        raise RuntimeError(f"Chat send HTTP {accepted.status_code}")
    print("CHAT_ACCEPTED", c["id"], "SUB_ENABLED", sub, flush=True)
    history = inspect_turn(client, headers, c["id"], 1)
    turn = history["turns"][0]
    events = history["activity"]
    print("CHAT_TERMINAL", turn["status"], "SAFE_CODE", turn.get("error_code"),
          "REPLY_CHARS", len(turn.get("reply") or ""), flush=True)
    print("MODEL_START_EVENTS", len([e for e in events if e["kind"] == "model.started"]),
          "TOOL_COMPLETED", len([e for e in events if e["kind"] == "tool.completed"]),
          flush=True)
    return c, history


def run_disk(client: TestClient, headers: dict) -> None:
    before = client.get("/events").json()
    _conv, history = chat(client, headers, (
        "你必须实际使用 RoAgent 的 list_drives 工具获取本机固定盘符容量；"
        "然后实际使用 inspect_directory 只读扫描 D:/ 根目录，"
        "参数 max_entries=450、seconds=3。不要读取正文或写入文件。"
        "依据工具结果用中文输出盘符的总容量、已用和剩余GiB表格，"
        "并说明目录扫描仅覆盖有限项目，逻辑文件大小不代表磁盘分配占用。"
        "不要委派子智能体。"
    ), scope="local_storage", sub=False)
    turn = history["turns"][0]
    tools = [e for e in history["activity"] if e["kind"] == "tool.completed"]
    names = {e["data"]["name"] for e in tools}
    drive = next((e for e in tools if e["data"]["name"] == "list_drives"), None)
    valid = (
        turn["status"] == "completed" and drive is not None
        and (drive["data"]["result"] or {}).get("source") == "local_os"
        and len((drive["data"]["result"] or {}).get("volumes") or []) >= 2
        and "inspect_directory" in names
    )
    print("REAL_CHAT_DISK_E2E", "PASS" if valid else "FAIL", flush=True)
    print("ACTUAL_TOOL_NAMES", sorted(names), flush=True)
    print("DRIVE_COUNT", len(drive["data"]["result"]["volumes"]) if drive else 0, flush=True)
    print("READ_ONLY_RUNTIME_EVENTS_UNCHANGED",
          client.get("/events").json() == before, flush=True)
    if not valid:
        raise RuntimeError("Chat disk task lacked terminal and/or required real tool evidence")


def evaluate_real_sub_evidence(events: list[dict]) -> dict:
    """Success requires EACH child to finish with its own genuine file evidence.

    Parent fallback and agent.started events alone do not count. Work writing
    is not permitted until the exact two children are independently confirmed.
    """
    starts = {
        data["agent_id"] for event in events
        if event.get("kind") == "agent.started"
        and isinstance((data := event.get("data")), dict)
        and data.get("parent_agent_id") == "main"
        and isinstance(data.get("agent_id"), str)
    }
    done = {
        data["agent_id"]: set(data["evidence_ids"])
        for event in events
        if event.get("kind") == "agent.completed"
        and isinstance((data := event.get("data")), dict)
        and data.get("agent_id") in starts
        and data.get("parent_agent_id") == "main"
        and data.get("partial") is False
        and isinstance(data.get("evidence_ids"), list)
    }
    failed = {
        data.get("agent_id") for event in events
        if event.get("kind") in ("agent.failed", "agent.unknown", "agent.cancelled")
        and isinstance((data := event.get("data")), dict)
        and data.get("agent_id") in starts
    }
    model_calls = {
        data.get("agent_id") for event in events
        if event.get("kind") == "model.started"
        and isinstance((data := event.get("data")), dict)
    }
    evidence = {}
    for event in events:
        data = event.get("data")
        if (event.get("kind") != "tool.completed"
                or not isinstance(data, dict)
                or data.get("agent_id") not in starts
                or data.get("name") != "read_workspace_file"):
            continue
        result = data.get("result")
        if (isinstance(result, dict) and result.get("ok") is True
                and result.get("truncated") is not True
                and isinstance(result.get("evidence_id"), str)):
            evidence.setdefault(data["agent_id"], set()).add(result["evidence_id"])
    delegate_done = any(
        event.get("kind") == "tool.completed"
        and isinstance((data := event.get("data")), dict)
        and data.get("agent_id") == "main"
        and data.get("name") == "delegate"
        and isinstance((result := data.get("result")), dict)
        and result.get("ok") is True
        and result.get("partial") is False
        and isinstance(result.get("children"), list)
        and {c.get("agent_id") for c in result["children"]
             if isinstance(c, dict) and c.get("ok") is True
             and c.get("partial") is not True} == starts
        for event in events
    )
    passed = (
        len(starts) == 2 and not failed and delegate_done
        and all(child in done and child in model_calls
                and bool(done[child] & evidence.get(child, set()))
                for child in starts)
    )
    return {
        "passed": passed,
        "started": len(starts),
        "successful": len((starts & set(done)) - failed),
        "failed": len(failed),
        "evidence_count": len({x for values in evidence.values() for x in values}),
    }


def owned_work_artifact(client: TestClient, headers: dict,
                        conv: dict, history: dict) -> None:
    if OUT.exists():
        raise RuntimeError("Output file already exists; refusing overwrite")
    outcome = history["turns"][0]
    events = history["activity"]
    proof = evaluate_real_sub_evidence(events)
    actual = (
        outcome["status"] == "completed"
        and proof["passed"]
        and len(outcome["reply"]) >= 170
    )
    print("REAL_CHILD_MODEL_WORK", "PASS" if actual else "FAIL",
          "STARTED", proof["started"], "SUCCESSFUL", proof["successful"],
          "FAILED", proof["failed"], "CHILD_EVIDENCE", proof["evidence_count"],
          flush=True)
    if not actual:
        raise RuntimeError(
            "Two individually successful evidence-bearing child agents not confirmed; "
            "Work write refused"
        )
    ids = {
        e["data"]["agent_id"] for e in events
        if e["kind"] == "agent.started"
        and (e.get("data") or {}).get("parent_agent_id") == "main"
    }
    evidence_ids = [
        str(e["data"]["result"]["evidence_id"]) for e in events
        if e["kind"] == "tool.completed"
        and (e.get("data") or {}).get("agent_id") in ids
        and (e.get("data") or {}).get("result", {}).get("evidence_id")
    ]
    # Only publish the exact model-generated text as a Markdown document,
    # with a transparent provenance header. Never execute model-supplied code.
    body = (
        "# RoAgent 功能说明｜真实双子智能体验收\n\n"
        "本说明源于 RoAgent Chat 的真实 DeepSeek 主智能体及两个子智能体的"
        "只读源码调研。内容仅为测试产生的模型报告，不是发行说明或架构权威。\n\n"
        f"**模型：** {MODEL}；**来源对话：** `{conv['id']}`。\n\n"
        "## 模型调研报告\n\n"
        + outcome["reply"].strip()[:2300]
        + "\n\n## 验收范围与限制\n\n"
        "- 子智能体仅使用只读工作区工具；本文件由 RoAgent Work 终端"
        "在确认交接后写入，不是 Chat 子智能体直接写文件。\n"
        "- 工具及子代理结果需要按源码与持久回执再次复核。\n"
        f"- 本次确认的子智能体数：{len(ids)}；证据指纹数量：{len(evidence_ids)}。\n"
    )
    encoded = base64.b64encode(body.encode("utf-8")).decode("ascii")
    chunks = [encoded[i:i+1700] for i in range(0, len(encoded), 1700)]
    if len(chunks) > 6:
        raise RuntimeError("Work document payload exceeded bounded input segments")
    record = client.post("/studio/work/handoffs", headers=headers, json={
        "worktree": str(ROOT),
        "request_id": "real-work-" + uuid4().hex,
        "source_conversation_id": conv["id"],
        "task_text": (
            "根据本来源 Chat 的两个真实 Sub 源码调研结果，"
            "通过 Work 终端只写一个新文件 docs/"
            + OUT.name + "；不得覆盖已有文件或改动其他项目文件。"
        ),
    })
    if record.status_code != 200:
        raise RuntimeError(f"Work handoff HTTP {record.status_code}")
    handoff = record.json()
    print("WORK_HANDOFF", handoff["status"], "LINKED_CHAT", bool(
        handoff["source_conversation_id"]), flush=True)
    terminal_id = None
    try:
        terminal = client.post("/studio/terminals", headers=headers, json={
            "worktree": str(ROOT), "preset": "powershell",
        })
        if terminal.status_code != 200:
            raise RuntimeError(f"Work terminal create HTTP {terminal.status_code}")
        terminal_id = terminal.json()["terminal_id"]
        attached = client.post(
            f"/studio/work/handoffs/{handoff['id']}/attach",
            headers=headers, json={"terminal_id": terminal_id},
        )
        if attached.status_code != 200 or attached.json()["status"] != "attached":
            raise RuntimeError("Work handoff attach was not confirmed")
        def send(line: str) -> None:
            response = client.post(
                f"/studio/terminals/{terminal_id}/input", headers=headers,
                json={"data": line + "\r"},
            )
            if response.status_code != 204:
                raise RuntimeError("Owned Work terminal input was not accepted")
            time.sleep(.15)
        for i, segment in enumerate(chunks):
            send(f"$rga{i}='{segment}'")
        parts = "+".join(f"$rga{i}" for i in range(len(chunks)))
        # The only command allowed to write project state. Model output is
        # base64 data, never interpreted as PowerShell/source code.
        safe_path = str(OUT).replace("'", "''")
        command = (
            f"$rgaPath='{safe_path}';"
            "if(Test-Path -LiteralPath $rgaPath){"
            "Write-Output 'WORK_OUTPUT_ALREADY_EXISTS';"
            "}else{"
            f"$rgaData=[Convert]::FromBase64String(({parts}));"
            "[IO.File]::WriteAllBytes($rgaPath,$rgaData);"
            "$rgaHash=(Get-FileHash -LiteralPath $rgaPath -Algorithm SHA256).Hash;"
            "Write-Output ('ROAGENT_WORK_WRITE_OK_SHA256='+$rgaHash)"
            "}"
        )
        if len(command) > 4090:
            raise RuntimeError("Work write command exceeded terminal limit")
        send(command)
        deadline = time.monotonic() + 28
        output = ""
        while time.monotonic() < deadline:
            result = client.get(
                f"/studio/terminals/{terminal_id}/output?cursor=0", headers=headers,
            )
            if result.status_code != 200:
                raise RuntimeError("Work terminal output unavailable")
            output = result.json()["output"]
            if OUT.exists() and "ROAGENT_WORK_WRITE_OK_SHA256=" in output:
                break
            time.sleep(.25)
        if not OUT.exists():
            raise RuntimeError("Work terminal did not create artifact")
        readback = OUT.read_bytes()
        digest = hashlib.sha256(readback).hexdigest()
        if readback != body.encode("utf-8"):
            raise RuntimeError("Work artifact differs from approved model-generated text")
        if "ROAGENT_WORK_WRITE_OK_SHA256=" not in output:
            raise RuntimeError("Work write marker absent from terminal receipt")
        review = client.post(
            f"/studio/work/handoffs/{handoff['id']}/review", headers=headers,
            json={
                "terminal_id": terminal_id,
                "note": (
                    "已独立检查目标文件存在、UTF-8 内容与 Chat 汇总一致，"
                    "确认 Work 终端哈希和两个实际子智能体的调研回执。"
                ),
            },
        )
        if review.status_code != 200 or review.json()["status"] != "reviewed":
            raise RuntimeError("Work acceptance receipt missing")
        print("WORK_REVIEWED", True, "ARTIFACT", str(OUT.relative_to(ROOT)),
              "SHA256", digest, "BYTES", len(readback), flush=True)
        print("REAL_CHAT_SUB_WORK_E2E PASS", flush=True)
    finally:
        if terminal_id:
            client.delete(f"/studio/terminals/{terminal_id}", headers=headers)


def run_sub_work(client: TestClient, headers: dict) -> None:
    prompt = (
        "现在请调用一次 delegate 工具，恰好派出两个独立真实子智能体。"
        "不能只描述分工，必须有两个子模型的工具读取与最终回复。"
        "任务一名称「Sub实现」，其 objective 必须为："
        "只调用一次 read_workspace_file，路径 src/roagent/native_chat_team.py。"
        "从实际返回的短源码里说明并发上限、子级无法再次委派的约束。"
        "只返回不超过三句话的中文结论，禁止继续读取其他文件。"
        "任务二名称「Work交接」，其 objective 必须为："
        "只调用一次 read_workspace_file，路径 src/roagent/work_handoffs.py。"
        "从实际源码说明 prepared、attached、reviewed 以及不会自动启动智能体。"
        "只返回不超过三句话的中文结论，禁止继续读取其他文件。"
        "等待两子任务真正成功结束并各自有文件工具证据之后，"
        "主智能体生成 260—400 字 Markdown 简介，明确注明"
        "Chat/Sub 为只读执行，Work 写文件须经过显式终端交接。"
        "若任何子任务预算失败，直接说明失败，不要自己额外读取替代其证据，"
        "也不要声称它已成功。"
    )
    conv, history = chat(client, headers, prompt, scope="workspace", sub=True)
    owned_work_artifact(client, headers, conv, history)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--case", choices=["chat", "sub-work"], required=True)
    args = parser.parse_args()
    valid_owner()
    os.environ["ROAGENT_ORCA_SAFE_REAPER"] = "0"
    started = time.monotonic()
    with (
        TemporaryDirectory(prefix="roagent-real-chat-work-") as tmp,
        TestClient(
            create_app(Path(tmp) / "runtime.sqlite3"),
            client=("127.0.0.1", 8183),
        ) as client,
    ):
        token_response = client.get("/studio/terminal-access")
        if token_response.status_code != 200:
            raise RuntimeError("RoAgent local owner token unavailable")
        headers = {"X-RoAgent-Terminal-Key": token_response.json()["token"]}
        conf = client.get("/studio/chat/config", headers=headers).json()
        if conf["api_chat_protocol_version"] != 2:
            raise RuntimeError("Expected updated DeepSeek protocol contract v2")
        if args.case == "chat":
            run_disk(client, headers)
        else:
            run_sub_work(client, headers)
    print("TOTAL_SECONDS", round(time.monotonic() - started, 1), flush=True)


if __name__ == "__main__":
    main()
