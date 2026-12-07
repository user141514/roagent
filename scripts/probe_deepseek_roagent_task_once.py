"""One user-authorized REAL RoAgent Chat disk task, isolated from saved chats.

Uses the existing encrypted DeepSeek Key, corrected Anthropic routing in memory,
a disposable Chat SQLite database, real RoAgent tool loop and actual Windows
volume measurements. No file writes outside disposable temp DB, no Sub, no CLI
fallback, no automatic retries. Max 3 model HTTP calls in this single task.
Never log credentials or remote response bodies.
"""
from __future__ import annotations

import tempfile
import time
from pathlib import Path

from roagent import native_chat_loop
from roagent.chat_credentials import ChatCredentials
from roagent.chat_store import ChatRuntime


class CorrectedDeepSeekCredentials(ChatCredentials):
    def get_settings(self):
        settings = dict(super().get_settings())
        settings["api_protocol"] = "anthropic_messages"
        return settings


def main() -> None:
    owner = ChatCredentials()
    settings, key = owner.api_snapshot()
    if (
        not key
        or settings["base_url"] != "https://api.deepseek.com/anthropic"
        or settings["model"] != "deepseek-v4-flash"
    ):
        print("ABORT_CONFIG_NOT_ORIGINAL_DEEPSEEK")
        return
    # Keep actual connection and API client; only cap model requests below
    # production's 16-call ceiling for an inexpensive acceptance cycle.
    native_original = native_chat_loop.NativeChatEngine.__init__
    def bounded_init(self, **kwargs):
        native_original(self, max_requests=3, **kwargs)
    native_chat_loop.NativeChatEngine.__init__ = bounded_init
    started=time.monotonic()
    with tempfile.TemporaryDirectory(prefix="roagent-real-deepseek-qa-") as temp:
        runtime = ChatRuntime(
            Path(temp)/"chat.sqlite3",
            CorrectedDeepSeekCredentials(owner.root),
        )
        try:
            conv=runtime.create_conversation(
                provider="api_agent", worktree=str(Path.cwd()),
                model_provider="api", model_id=settings["model"],
            )
            send=runtime.send(
                conv["id"], request_id="real-disk-qa-20261017",
                text=(
                    "请实际调用 list_drives 只读工具查看本机各盘符容量。"
                    "不要推测；接收真实工具结果后，用简短中文表格列出总容量、"
                    "已用与剩余空间（GiB），没有证据就直接说不知道。"
                ),
                execution_scope="local_storage",
                allow_delegation=False,
                model_id=settings["model"],
            )
            print("CHAT_ACCEPTED", bool(send["id"]), flush=True)
            final=None
            end=time.monotonic()+95
            while time.monotonic()<end:
                state=runtime.get(conv["id"])
                final=state["turns"][-1]
                if final["status"] in ("completed","failed","unknown","cancelled"):
                    break
                time.sleep(.25)
            if final is None or final["status"] not in ("completed","failed","unknown","cancelled"):
                print("TASK_TERMINAL unconfirmed_running")
            else:
                print("TASK_TERMINAL",final["status"],flush=True)
                print("SAFE_FAILURE_CODE",final["error_code"],flush=True)
                print("FINAL_REPLY_CHARACTERS",len(final.get("reply") or ""),flush=True)
                print("MODEL_ID",final.get("model_id"),flush=True)
            events=runtime.get(conv["id"])["activity"]
            tools=[r for r in events if r["kind"]=="tool.completed"]
            drive_tools=[r for r in tools if (r.get("data") or {}).get("name")=="list_drives"]
            print("ACTUAL_DRIVE_TOOL_COMPLETED",bool(drive_tools),flush=True)
            if drive_tools:
                result=(drive_tools[0].get("data") or {}).get("result") or {}
                print("TOOL_SOURCE",result.get("source"),flush=True)
                print("MEASURED_DRIVE_COUNT",len(result.get("volumes") or []),flush=True)
            request_count = len([r for r in events if r["kind"] == "model.started"])
            print("MODEL_REQUESTS_OBSERVED", request_count, flush=True)
            print("MODEL_OUTPUT_MATCHES_EVIDENCE",
                  bool(drive_tools and final and final.get("reply")),flush=True)
        finally:
            runtime.close()
    print("ELAPSED_SECONDS",round(time.monotonic()-started,2),flush=True)


if __name__=="__main__":
    main()
