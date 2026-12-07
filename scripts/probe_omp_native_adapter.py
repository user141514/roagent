"""One disposable paid-turn diagnostic across the actual RoAgent OMP native adapter.

No credential, prompt body, model output, upstream raw error or login data is
printed. Strictly one short explicit provider call, no retries or tools.
"""
from __future__ import annotations

import tempfile
import time
from pathlib import Path
from typing import Any

from roagent import omp_native_chat
from roagent.chat_providers import ProviderCancelled, ProviderError, ProviderOutcomeUnknown
from roagent.omp_rpc import OmpRpcSession

begin = time.monotonic()


def tick() -> float:
    return round(time.monotonic() - begin, 2)


class TracedSession(OmpRpcSession):
    def send(self, command: str, **fields: Any) -> str:
        identifier = super().send(command, **fields)
        print("SEND", command, "at", tick(), flush=True)
        return identifier

    def request(self, command: str, **fields: Any) -> dict:
        output = super().request(command, **fields)
        if command == "open_session":
            print("OPEN", "cancelled", output.get("cancelled"),
                  "resumed", output.get("resumed"), "at", tick(), flush=True)
        elif command == "get_state":
            model = output.get("model") or {}
            print("STATE", model.get("provider"), model.get("id"),
                  "has_session_file", bool(output.get("sessionFile")),
                  "at", tick(), flush=True)
        else:
            print("REQUEST_OK", command, "at", tick(), flush=True)
        return output

    def next(self, timeout: float) -> dict:
        frame = super().next(timeout)
        kind = frame.get("type")
        if kind == "response" and frame.get("command") == "prompt":
            data = frame.get("data") or {}
            print("ACK", "success", frame.get("success"),
                  "agentInvoked", data.get("agentInvoked"),
                  "at", tick(), flush=True)
        elif kind == "prompt_result":
            err = frame.get("error") or {}
            print("RESULT", "status", frame.get("status"),
                  "agentInvoked", frame.get("agentInvoked"),
                  "settled", frame.get("sessionSettled"),
                  "httpStatus", err.get("httpStatus"),
                  "retryable", err.get("retryable"),
                  "at", tick(), flush=True)
        elif kind == "agent_end":
            messages = frame.get("messages") or []
            print("AGENT_END", [m.get("stopReason") for m in messages
                  if isinstance(m, dict) and m.get("role") == "assistant"],
                  "at", tick(), flush=True)
        elif kind == "message_update":
            print("DELTA_EVENT", "at", tick(), flush=True)
        return frame


def main() -> None:
    omp_native_chat.OmpRpcSession = TracedSession
    with tempfile.TemporaryDirectory(prefix="roagent-native-adapter-probe-") as root:
        provider = omp_native_chat.OmpNativeChatProvider(idle_seconds=40, max_seconds=70)
        chars: list[int] = []
        try:
            result = provider.generate(
                worktree=str(Path.cwd()),
                model="openai-codex/gpt-5.6-terra",
                text="Answer with just the word READY.",
                history=[], thread_id=str(Path(root).resolve()),
                on_delta=lambda delta: chars.append(len(delta)),
                on_thread=lambda _id: None,
            )
            print("ADAPTER_RESULT", "completed", "chars", len(result),
                  "stream_chars", sum(chars), "time", tick(), flush=True)
        except ProviderCancelled:
            print("ADAPTER_RESULT cancelled", "time", tick(), flush=True)
        except ProviderOutcomeUnknown:
            print("ADAPTER_RESULT unknown", "time", tick(), flush=True)
        except ProviderError as error:
            print("ADAPTER_RESULT failed", "safe_code", error.code,
                  "time", tick(), flush=True)
        finally:
            provider.close()


if __name__ == "__main__":
    main()
