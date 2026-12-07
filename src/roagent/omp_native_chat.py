"""Feature-gated OMP-native Chat transport.

OMP owns the model session, transcript and prompt_result. RoAgent stores only
user-visible Chat receipts and invokes user-approved prompts. A missing result
stays UNKNOWN: this code never automatically resends an accepted prompt.

Unlike the legacy OmpChatProvider, this route uses an OMP-persisted session
directory and the request-correlated prompt_result frame. It is text-only:
OMP starts with tools, extensions, skills and rules disabled by OmpRpcSession.
"""
from __future__ import annotations

import pathlib
import threading
import time
from collections.abc import Callable
from typing import Any

from .chat_providers import ProviderCancelled, ProviderError, ProviderOutcomeUnknown
from .omp_rpc import OmpRpcError, OmpRpcSession


def _safe_omp_failure_code(error: Any) -> str:
    """Map OMP's structured HTTP status to a durable, non-secret error code.

    Never save an upstream error message or authentication metadata into
    RoAgent's UI, event ledger, or HTTP response.
    """
    if not isinstance(error, dict):
        return "provider_failed"
    status = error.get("httpStatus")
    if status in (401, 403):
        return "authentication_failed"
    if status == 429:
        return "rate_limited"
    if status in (408, 425, 500, 502, 503, 504, 529):
        return "network_unavailable"
    if status in (400, 404, 422):
        return "provider_unavailable"
    if error.get("retryable") is True:
        return "network_unavailable"
    return "provider_failed"


class OmpNativeChatProvider:
    """Explicitly selected experimental OMP Chat, never a default fallback."""

    def __init__(self, *, idle_seconds: float = 300, max_seconds: float = 3600):
        if not 0 < idle_seconds <= max_seconds:
            raise ValueError("Invalid OMP Chat time budget")
        self._idle_seconds = idle_seconds
        self._max_seconds = max_seconds
        self._cancel = threading.Event()
        self._lock = threading.Lock()
        self._session: OmpRpcSession | None = None

    def cancel(self) -> None:
        self._cancel.set()

    def close(self) -> None:
        self._cancel.set()
        with self._lock:
            owned = self._session
        if owned is not None:
            owned.close()

    def generate(
        self, *, worktree: str, model: str, text: str,
        history: list[dict[str, str]], thread_id: str | None,
        on_delta: Callable[[str], None], on_thread: Callable[[str], None],
    ) -> str:
        # OMP persists its *own* history. Replaying RoAgent local history
        # would duplicate prompts and make the context drift after reconnect.
        del history, on_thread
        if self._cancel.is_set():
            raise ProviderCancelled()
        if not thread_id or not pathlib.Path(thread_id).is_absolute():
            raise ProviderError("OMP Chat 缺少受管理的会话目录", code="provider_unavailable")
        provider_name, separator, model_id = model.partition("/")
        if not separator or not provider_name or not model_id:
            raise ProviderError("OMP Chat 未绑定完整模型标识", code="provider_unavailable")

        session = None
        dispatched = False
        try:
            session = OmpRpcSession(cwd=worktree, session_dir=thread_id)
            with self._lock:
                self._session = session
            if self._cancel.is_set():
                raise ProviderCancelled()
            opened = session.request(
                "open_session", sessionDir=thread_id,
                provider=provider_name, modelId=model_id, timeout=45,
            )
            if opened.get("cancelled") is not False:
                raise ProviderError("OMP 未确认持久会话已打开", code="provider_unavailable")
            state = session.request("get_state", timeout=22)
            selected = state.get("model")
            if (
                not isinstance(selected, dict)
                or (selected.get("provider"), selected.get("id")) != (
                    provider_name, model_id,
                )
                or not isinstance(state.get("sessionFile"), str)
                or not pathlib.Path(state["sessionFile"]).resolve().is_relative_to(
                    pathlib.Path(thread_id).resolve()
                )
            ):
                raise ProviderError("OMP 会话归属或模型未确认", code="provider_unavailable")

            # Initial rollout deliberately disallows hidden paid retries.
            # The user explicitly sends each new prompt; OMP still owns
            # its native output and terminal event protocol.
            session.request("set_auto_retry", enabled=False, timeout=15)
            if self._cancel.is_set():
                raise ProviderCancelled()

            dispatched = True
            request = session.send("prompt", message=text)
            started = time.monotonic()
            hard_deadline = started + self._max_seconds
            idle_deadline = started + self._idle_seconds
            accepted = False
            terminal: dict[str, Any] | None = None
            session_settled = False
            saw_current_assistant = False
            pieces: list[str] = []
            abort_request = None
            abort_time = 0.0
            while time.monotonic() < hard_deadline:
                now = time.monotonic()
                if now >= idle_deadline:
                    raise ProviderOutcomeUnknown()
                if self._cancel.is_set() and abort_request is None:
                    abort_request = session.send("abort")
                    abort_time = now
                if abort_request and now - abort_time > 15:
                    raise ProviderOutcomeUnknown()
                try:
                    frame = session.next(min(.4, hard_deadline - now, idle_deadline - now))
                except OmpRpcError as exc:
                    if str(exc) == "OMP RPC 响应超时":
                        continue
                    raise

                kind = frame.get("type")
                if kind == "extension_ui_request":
                    raise ProviderOutcomeUnknown()
                if kind == "response" and frame.get("id") == request:
                    if frame.get("success") is not True:
                        raise ProviderError("OMP 拒绝本轮模型请求", code="provider_failed")
                    data = frame.get("data")
                    # OMP 18.8.9 acknowledges an accepted prompt with
                    # success=True and can omit data entirely. Absence of
                    # agentInvoked is NOT proof that the model was skipped.
                    # The matching prompt_result remains the completion owner.
                    if data is not None and not isinstance(data, dict):
                        raise ProviderOutcomeUnknown()
                    if isinstance(data, dict) and data.get("agentInvoked") is False:
                        raise ProviderError("OMP 明确确认未启动模型", code="provider_failed")
                    accepted = True
                    idle_deadline = min(hard_deadline, time.monotonic() + self._idle_seconds)
                elif kind == "response" and frame.get("id") == abort_request:
                    if frame.get("success") is not True:
                        raise ProviderOutcomeUnknown()
                elif kind == "message_update":
                    chunk = frame.get("assistantMessageEvent")
                    if isinstance(chunk, dict) and chunk.get("type") == "text_delta":
                        delta = chunk.get("delta")
                        if isinstance(delta, str) and delta:
                            on_delta(delta)
                            pieces.append(delta)
                            saw_current_assistant = True
                            idle_deadline = min(
                                hard_deadline, time.monotonic() + self._idle_seconds,
                            )
                elif kind == "message_end":
                    message = frame.get("message")
                    if isinstance(message, dict) and message.get("role") == "assistant":
                        blocks = message.get("content")
                        if isinstance(blocks, list) and any(
                            isinstance(block, dict)
                            and block.get("type") == "text"
                            and isinstance(block.get("text"), str)
                            and bool(block["text"].strip())
                            for block in blocks
                        ):
                            saw_current_assistant = True
                            idle_deadline = min(
                                hard_deadline, time.monotonic() + self._idle_seconds,
                            )
                elif kind == "prompt_result" and frame.get("id") == request:
                    if frame.get("agentInvoked") is not True:
                        raise ProviderError("OMP 未启动本轮模型", code="provider_failed")
                    # A command-id-correlated prompt_result is already proof
                    # of admission. Do not lose an authoritative result if
                    # its earlier asynchronous ACK was delayed or missing.
                    accepted = True
                    terminal = frame
                    session_settled = frame.get("sessionSettled") is True
                    idle_deadline = min(
                        hard_deadline, time.monotonic() + self._idle_seconds,
                    )
                elif kind == "session_settled" and terminal is not None:
                    session_settled = True
                if accepted and terminal and (
                    terminal.get("status") != "completed" or session_settled
                ):
                    break

            if not accepted or terminal is None:
                raise ProviderOutcomeUnknown()
            status = terminal.get("status")
            if status == "aborted" and self._cancel.is_set():
                raise ProviderCancelled()
            if status == "aborted":
                raise ProviderOutcomeUnknown()
            if status == "error":
                raise ProviderError(
                    "OMP 模型请求失败",
                    code=_safe_omp_failure_code(terminal.get("error")),
                )
            if status != "completed" or not session_settled or not saw_current_assistant:
                # get_last_assistant_text may otherwise return a PREVIOUS
                # turn's response from OMP's persisted session history.
                raise ProviderOutcomeUnknown()

            final = session.request("get_last_assistant_text", timeout=20).get("text")
            if not isinstance(final, str) or not final:
                raise ProviderOutcomeUnknown()
            partial = "".join(pieces)
            if not final.startswith(partial):
                raise ProviderOutcomeUnknown()
            if len(final) > len(partial):
                on_delta(final[len(partial):])
            return final
        except OmpRpcError as exc:
            if dispatched:
                raise ProviderOutcomeUnknown() from exc
            raise ProviderError("OMP 本机会话初始化失败", code="provider_unavailable") from exc
        finally:
            with self._lock:
                self._session = None
            if session is not None:
                session.close()
