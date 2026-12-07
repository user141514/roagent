"""Single-shot, bounded OMP Native inference diagnostic using a disposable session.

No credentials printed, no raw model text, no retries, no tools. Invoke only
when explicitly auditing model execution connectivity. Never alters production
Chat history or user-owned OMP sessions.
"""
from __future__ import annotations

import tempfile
import time
from pathlib import Path
from typing import Any

from roagent.omp_rpc import OmpRpcError, OmpRpcSession


def classify(raw: Any) -> dict[str, Any]:
    result: dict[str, Any] = {}
    if not isinstance(raw, dict):
        return result
    code = raw.get("httpStatus")
    if isinstance(code, int):
        result["http_status"] = code
    result["retryable"] = raw.get("retryable") is True
    message = str(raw.get("message") or raw.get("errorMessage") or "")[:900].lower()
    terms = (
        ("authentication", (
            "401", "403", "not logged in", "unauthorized", "authentication",
            "api key", "invalid token",
        )),
        ("rate_limit", ("429", "too many", "rate limit", "quota", "insufficient quota")),
        ("model_selection", (
            "model not found", "invalid model", "unsupported model",
            "not available", "unknown model",
        )),
        ("connection", (
            "connection", "network", "timeout", "econn", "proxy", "dns",
            "unable to connect", "ssl", "certificate",
        )),
        ("rpc", ("rpc", "session", "protocol", "invalid request")),
    )
    result["categories"] = [name for name, words in terms if any(t in message for t in words)]
    result["error_present"] = bool(message)
    result["error_length"] = len(message)
    return result


def main() -> None:
    with tempfile.TemporaryDirectory(prefix="roagent-omp-single-diagnostic-") as place:
        session = OmpRpcSession(cwd=str(Path.cwd()), session_dir=str(Path(place).resolve()))
        request: str | None = None
        try:
            opened = session.request(
                "open_session", timeout=45, sessionDir=str(Path(place).resolve()),
                provider="openai-codex", modelId="gpt-5.6-terra",
            )
            state = session.request("get_state", timeout=20)
            selected = state.get("model") or {}
            print("MODEL_BOUND", selected.get("provider"), selected.get("id"),
                  "SESSION_OPENED", opened.get("cancelled") is False, flush=True)
            session.request("set_auto_retry", timeout=15, enabled=False)
            request = session.send("prompt", message="Reply with exactly one word: READY.")
            deadline = time.monotonic() + 75
            began = time.monotonic()
            observed: dict[str, int] = {}
            terminal = None
            while time.monotonic() < deadline:
                try:
                    frame = session.next(min(4, deadline-time.monotonic()))
                except OmpRpcError as exc:
                    if str(exc) == "OMP RPC 响应超时":
                        continue
                    print("TRANSPORT_EXIT", type(exc).__name__, flush=True)
                    break
                kind = str(frame.get("type") or "unknown")
                observed[kind] = observed.get(kind, 0) + 1
                if kind == "response" and frame.get("id") == request:
                    print("PROMPT_ACK", frame.get("success") is True,
                          "AGENT_INVOKED", (frame.get("data") or {}).get("agentInvoked"),
                          flush=True)
                if kind == "agent_end":
                    msgs = frame.get("messages")
                    if isinstance(msgs, list):
                        print("AGENT_END", [
                            {"stop": m.get("stopReason"), **classify(m)}
                            for m in msgs if isinstance(m, dict)
                            and m.get("role") == "assistant"
                        ], flush=True)
                if kind == "prompt_result" and frame.get("id") == request:
                    terminal = frame
                    print("PROMPT_RESULT", {
                        "status": frame.get("status"),
                        "agentInvoked": frame.get("agentInvoked"),
                        "sessionSettled": frame.get("sessionSettled"),
                        "failure": classify(frame.get("error")),
                        "elapsed_s": round(time.monotonic()-began, 2),
                    }, flush=True)
                    break
            if terminal is None:
                print("NO_TERMINAL", dict(observed), flush=True)
            else:
                print("FRAME_COUNTS", dict(observed), flush=True)
        finally:
            session.close()


if __name__ == "__main__":
    main()
