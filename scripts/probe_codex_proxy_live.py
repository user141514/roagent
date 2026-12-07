"""One minimal, bounded live Codex inference through RoAgent's subprocess.

One prompt, existing authenticated Codex only, no tools or file writes.
Timeout explicitly cancels and closes the *owned* child; no implicit retry.
Never prints credentials or raw upstream exception bodies.
"""
from __future__ import annotations

import threading
import time

from roagent.chat_providers import CodexChatProvider, ProviderError
from roagent.codex_network import codex_child_environment


def main():
    env = codex_child_environment()
    selected = env.get("HTTPS_PROXY")
    print(
        "CHILD_PROXY_PRESENT", selected is not None,
        "CHILD_PROXY_LOOPBACK", bool(
            selected and (selected.startswith("http://127.0.0.1:") or
                          selected.startswith("http://localhost:"))
        ),
        flush=True,
    )
    worker = CodexChatProvider()
    result: dict[str, str] = {}
    deltas: list[str] = []

    def run() -> None:
        try:
            output = worker.generate(
                worktree="E:/roagent",
                model="codex/gpt-5.6-luna",
                text="Reply with exactly: ROAGENT_CODEX_PROXY_OK",
                history=[],
                thread_id=None,
                on_delta=deltas.append,
                on_thread=lambda _: None,
            )
            result["outcome"] = "completed"
            result["match"] = str("ROAGENT_CODEX_PROXY_OK" in output)
            result["length"] = str(len(output))
        except ProviderError as exc:
            result["outcome"] = "failed"
            result["code"] = exc.code
        except Exception as exc:
            result["outcome"] = "failed"
            result["code"] = type(exc).__name__

    thread = threading.Thread(target=run, daemon=True)
    start = time.monotonic()
    thread.start()
    thread.join(timeout=42)
    if thread.is_alive():
        print("TIMEOUT_BEFORE_TERMINAL=True", flush=True)
        worker.cancel()
        worker.close()
        thread.join(timeout=6)
    else:
        worker.close()
    print(
        "REAL_CODEX_OBSERVATION",
        result,
        "SECONDS", round(time.monotonic() - start, 2),
        "DELTA_COUNT", len(deltas),
        "WORKER_EXITED", not thread.is_alive(),
        flush=True,
    )


if __name__ == "__main__":
    main()
