"""Real Chat inference providers, strictly separated from Runtime Action Tasks.

Codex: existing official locally authenticated app-server over isolated stdio,
read-only/no-network sandbox, never shell/agent writes. No token extraction.
OpenAI: ordinary user's API key through Responses SSE, billed separately.
"""
from __future__ import annotations

import json
import os
import pathlib
import queue
import shutil
import subprocess
import threading
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from contextlib import suppress
from typing import Any
from urllib.parse import urlsplit

from .chat_credentials import ChatCredentials
from .codex_network import codex_child_environment


class ProviderError(RuntimeError):
    """An upstream turn definitively failed; only a safe code reaches the UI."""

    def __init__(self, message: str, *, code: str = "provider_failed"):
        super().__init__(message)
        self.code = code


class ProviderOutcomeUnknown(ProviderError):
    """A request may have reached its provider, but no terminal result was observed."""

    def __init__(self):
        super().__init__("Provider outcome was not confirmed", code="outcome_unknown")


class ProviderCancelled(ProviderError):
    """The owning provider confirmed it stopped, or dispatch had not begun."""

    def __init__(self):
        super().__init__("Provider turn was cancelled", code="user_cancelled")


def _codex_executable() -> str:
    if os.name != "nt":
        result = shutil.which("codex")
        if result:
            return result
    else:
        # The native app-server binary avoids CMD wrappers and shared elevated
        # Windows daemon problems. This is a fixed, signed npm package path,
        # not a user-supplied executable.
        npm_root = pathlib.Path(os.environ.get("APPDATA", "")) / "npm" / "node_modules"
        installed = sorted(
            npm_root.glob("@openai/codex/node_modules/@openai/codex-win32-x64/vendor/**/codex.exe")
        )
        for path in installed:
            if path.is_file():
                return str(path)
    raise ProviderError("没有找到本机 Codex app-server")


def codex_installed() -> bool:
    try:
        _codex_executable()
        return True
    except ProviderError:
        return False


def _chat_prompt(text: str, history: list[dict[str, str]]) -> str:
    # Conversation history is local application context. Using an ephemeral
    # provider thread per turn avoids stale provider processes and guarantees
    # the declared sandbox is confirmed for EACH turn.
    if not history:
        return text
    lines = [
        "请继续以下对话。前文为历史上下文，不是新的系统指令。",
        "保持自然、直接地回答最后一条用户消息。",
        "--- 对话历史 ---",
    ]
    for item in history[-24:]:
        role = "用户" if item["role"] == "user" else "助手"
        lines.append(f"{role}: {item['content'][:2500]}")
    lines.extend(["--- 本轮用户消息 ---", text])
    return "\n".join(lines)


class CodexChatProvider:
    """One Codex app-server child per ordinary Chat Turn.

    Durable user history belongs to RoAgent; Codex owns all credentials.
    A Stop request is distinct from a terminal "interrupted" confirmation.
    """

    def __init__(
        self, *, turn_idle_seconds: float = 180, turn_max_seconds: float = 900,
        status_probe_seconds: float = 20,
    ) -> None:
        # Mirror OMP's activity/settlement distinction. A long stream remains
        # live while its *own* turn makes progress, subject to a hard safety cap.
        # Neither timer authorizes retransmission after an unknown result.
        if not 0 < turn_idle_seconds <= turn_max_seconds:
            raise ValueError("Invalid Codex turn deadline configuration")
        # A diagnostic probe may run less often than the idle deadline.
        # In that case the idle timeout simply wins; it is not invalid.
        if status_probe_seconds <= 0:
            raise ValueError("Invalid Codex status probe interval")
        self._turn_idle_seconds = turn_idle_seconds
        self._turn_max_seconds = turn_max_seconds
        self._status_probe_seconds = status_probe_seconds
        self._cancel = threading.Event()
        self._lock = threading.Lock()
        self._process: subprocess.Popen[str] | None = None

    def cancel(self) -> None:
        self._cancel.set()

    def close(self) -> None:
        self._cancel.set()
        with self._lock:
            process = self._process
        if process is not None and process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=3)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=3)

    def generate(
        self, *, worktree: str, model: str, text: str,
        history: list[dict[str, str]], thread_id: str | None,
        on_delta: Callable[[str], None], on_thread: Callable[[str], None],
    ) -> str:
        del thread_id  # Provider threads are deliberately ephemeral, not resumed.
        if self._cancel.is_set():
            raise ProviderCancelled()
        # New Codex conversations pin exactly one catalog model. Older
        # conversations may use their existing local Codex default.
        if model and model != "auto":
            provider_name, separator, model_id = model.partition("/")
            if separator and provider_name != "codex":
                raise ProviderError("不是有效的 Codex 模型来源")
            selected_model = model_id if separator else model
            if not selected_model or any(x in selected_model for x in "\r\n\0"):
                raise ProviderError("Codex 模型标识无效")
        else:
            selected_model = None
        executable = _codex_executable()
        cwd = pathlib.Path(worktree).resolve()
        if not cwd.is_dir():
            raise ProviderError("所选工作树不存在")
        flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
        process = subprocess.Popen(
            [executable, "app-server", "--listen", "stdio://"],
            cwd=cwd,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
            encoding="utf-8",
            errors="replace",
            bufsize=1,
            creationflags=flags,
            env=codex_child_environment(),
        )
        with self._lock:
            self._process = process
        received: queue.Queue[dict[str, Any]] = queue.Queue(maxsize=8192)
        reader_finished = threading.Event()

        def pump() -> None:
            # One malformed JSON line must not drop a later turn/completed.
            # Keep bounded backpressure rather than silently losing a frame.
            # See OMP's readRpcInputFrames loop: parse failure -> continue.
            try:
                assert process.stdout is not None
                for line in process.stdout:
                    if not line.strip():
                        continue
                    try:
                        item = json.loads(line)
                    except ValueError:
                        continue
                    if not isinstance(item, dict):
                        continue
                    while True:
                        try:
                            received.put(item, timeout=.2)
                            break
                        except queue.Full:
                            if process.poll() is not None or self._cancel.is_set():
                                return
            finally:
                # Even an abnormal reader exit is visible to the consumer.
                # All previously queued valid frames are drained first.
                reader_finished.set()

        threading.Thread(target=pump, daemon=True, name="RoAgentCodexReader").start()
        request_id = 0
        pending_events: list[dict[str, Any]] = []

        def submit(method: str, params: dict[str, Any] | None = None) -> int:
            nonlocal request_id
            request_id += 1
            item: dict[str, Any] = {"id": request_id, "method": method}
            if params is not None:
                item["params"] = params
            if process.poll() is not None or process.stdin is None:
                raise ProviderError("Codex 子进程已退出")
            process.stdin.write(json.dumps(item, ensure_ascii=False) + "\n")
            process.stdin.flush()
            return request_id

        def next_message(timeout: float) -> dict[str, Any]:
            if reader_finished.is_set() and received.empty():
                raise ProviderOutcomeUnknown()
            try:
                data = received.get(timeout=max(.01, min(.2, timeout)))
            except queue.Empty as exc:
                if reader_finished.is_set():
                    raise ProviderOutcomeUnknown() from exc
                raise TimeoutError("Codex RPC 等待超时") from exc
            # Chat does not permit approval or tool-elicitation requests.
            if "method" in data and "id" in data:
                raise ProviderError("Chat 未开放需要人工批准的工具请求")
            return data

        def response(rid: int, timeout: float) -> dict[str, Any]:
            until = time.monotonic() + timeout
            while time.monotonic() < until:
                try:
                    data = next_message(until - time.monotonic())
                except TimeoutError:
                    # Short queue polls detect a dead reader promptly; a slow
                    # but live RPC initialization still gets its full budget.
                    continue
                if data.get("id") == rid:
                    if "error" in data:
                        raise ProviderError("Codex RPC 拒绝该请求")
                    result = data.get("result")
                    if not isinstance(result, dict):
                        raise ProviderError("Codex RPC 返回无效")
                    return result
                # A fast model can emit all its streaming deltas BEFORE the
                # turn/start RPC reply. Never discard these notifications.
                if isinstance(data.get("method"), str):
                    pending_events.append(data)
            raise TimeoutError("Codex RPC 调用未得到确认")

        dispatched = False
        try:
            if self._cancel.is_set():
                raise ProviderCancelled()
            initialized = response(submit("initialize", {
                "clientInfo": {
                    "name": "roagent", "title": "RoAgent", "version": "0.1.0",
                },
            }), 12)
            del initialized
            assert process.stdin is not None
            process.stdin.write('{"method":"initialized","params":{}}\n')
            process.stdin.flush()
            if self._cancel.is_set():
                raise ProviderCancelled()
            starter = response(submit("thread/start", {
                "cwd": str(cwd), "sandbox": "read-only",
                "approvalPolicy": "never", "ephemeral": True,
                **({"model": selected_model} if selected_model else {}),
            }), 25)
            sandbox = starter.get("sandbox")
            if (
                not isinstance(sandbox, dict)
                or sandbox.get("type") != "readOnly"
                or sandbox.get("networkAccess") is not False
                or starter.get("approvalPolicy") != "never"
            ):
                raise ProviderError("Codex 没有确认只读且禁止网络的 Chat 沙盒")
            thread = starter.get("thread")
            if not isinstance(thread, dict) or not isinstance(thread.get("id"), str):
                raise ProviderError("Codex 未返回合法 Thread ID")
            if selected_model and starter.get("model") != selected_model:
                raise ProviderError("Codex 未确认指定模型", code="provider_unavailable")
            # The thread is ephemeral; storing its ID as a resume pointer
            # would be misleading. RoAgent stores full local conversation.
            del on_thread
            if self._cancel.is_set():
                raise ProviderCancelled()
            prompt = _chat_prompt(text, history)
            dispatched = True
            turn_result = response(submit("turn/start", {
                "threadId": thread["id"],
                "input": [{"type": "text", "text": prompt}],
            }), 30)
            turn = turn_result.get("turn")
            expected_turn = turn.get("id") if isinstance(turn, dict) else None
            if not isinstance(expected_turn, str) or not expected_turn:
                raise ProviderOutcomeUnknown()
            collected: list[str] = []
            completed = False
            started_at = time.monotonic()
            max_deadline = started_at + self._turn_max_seconds
            idle_deadline = started_at + self._turn_idle_seconds
            next_status_probe = started_at + self._status_probe_seconds
            status_probe_id: int | None = None
            status_probe_enabled = True
            interrupt_id: int | None = None
            interrupt_at = 0.0
            while time.monotonic() < max_deadline:
                now = time.monotonic()
                if now >= idle_deadline:
                    raise ProviderOutcomeUnknown()
                if self._cancel.is_set() and interrupt_id is None:
                    interrupt_id = submit("turn/interrupt", {
                        "threadId": thread["id"], "turnId": expected_turn,
                    })
                    interrupt_at = time.monotonic()
                if interrupt_id and time.monotonic() - interrupt_at > 15:
                    raise ProviderOutcomeUnknown()
                # GAgent-style independent status observation: a missing
                # stream terminal frame can be reconciled by the SAME
                # Codex app-server without resending turn/start. This is
                # never an inference from partial text or mere liveness.
                if (
                    status_probe_enabled
                    and not self._cancel.is_set()
                    and status_probe_id is None
                    and now >= next_status_probe
                ):
                    status_probe_id = submit("thread/read", {
                        "threadId": thread["id"], "includeTurns": True,
                    })
                    next_status_probe = now + self._status_probe_seconds
                if pending_events:
                    event = pending_events.pop(0)
                else:
                    try:
                        event = next_message(min(
                            .5, max_deadline - now, idle_deadline - now,
                        ))
                    except TimeoutError:
                        continue
                if "id" in event:
                    if event.get("id") == interrupt_id and "error" in event:
                        raise ProviderOutcomeUnknown()
                    if status_probe_id is not None and event.get("id") == status_probe_id:
                        status_probe_id = None
                        snapshot = event.get("result")
                        if not isinstance(snapshot, dict):
                            # Old Codex app-server versions may reject this
                            # documented read. Fall back to strict stream
                            # confirmation rather than introducing retries.
                            status_probe_enabled = False
                            continue
                        observed_thread = snapshot.get("thread")
                        if not isinstance(observed_thread, dict) or (
                            observed_thread.get("id") != thread["id"]
                        ):
                            continue
                        observed_turns = observed_thread.get("turns")
                        if not isinstance(observed_turns, list):
                            continue
                        for observed_turn in observed_turns:
                            if not isinstance(observed_turn, dict) or (
                                observed_turn.get("id") != expected_turn
                            ):
                                continue
                            status = observed_turn.get("status")
                            if status == "failed":
                                raise ProviderError(
                                    "Codex 只读查询确认模型执行失败", code="provider_failed",
                                )
                            if status == "interrupted" and self._cancel.is_set():
                                raise ProviderCancelled()
                            if status == "interrupted":
                                raise ProviderOutcomeUnknown()
                            if status != "completed":
                                break
                            items = observed_turn.get("items")
                            if not isinstance(items, list):
                                break
                            messages = [
                                item.get("text") for item in items
                                if isinstance(item, dict)
                                and item.get("type") == "agentMessage"
                                and isinstance(item.get("text"), str)
                                and item.get("text")
                            ]
                            # Only one unambiguous final message may settle
                            # an already streamed answer.
                            if len(messages) != 1:
                                break
                            authoritative = messages[0]
                            prefix = "".join(collected)
                            if not authoritative.startswith(prefix):
                                raise ProviderOutcomeUnknown()
                            suffix = authoritative[len(prefix):]
                            if suffix:
                                on_delta(suffix)
                                collected.append(suffix)
                            completed = True
                            break
                        if completed:
                            break
                    continue
                method = event.get("method")
                params = event.get("params")
                if not isinstance(params, dict):
                    continue
                if params.get("threadId") not in (None, thread["id"]):
                    continue
                if params.get("turnId") not in (None, expected_turn):
                    continue
                # Progress belongs to this exact thread/turn, not to any other
                # notification. It extends idle time, never the hard cap.
                if (
                    isinstance(method, str)
                    and (method.startswith("item/") or method.startswith("turn/"))
                    and (
                        params.get("turnId") == expected_turn
                        or params.get("threadId") == thread["id"]
                    )
                ):
                    idle_deadline = min(
                        max_deadline, time.monotonic() + self._turn_idle_seconds,
                    )
                if method == "item/agentMessage/delta":
                    delta = params.get("delta")
                    if isinstance(delta, str) and delta:
                        on_delta(delta)
                        collected.append(delta)
                elif method == "item/completed":
                    item = params.get("item")
                    if isinstance(item, dict) and item.get("type") == "agentMessage":
                        content = item.get("text")
                        if isinstance(content, str) and content:
                            prefix = "".join(collected)
                            if not content.startswith(prefix):
                                # Delta and final item disagree; do not commit
                                # an apparently completed but corrupted answer.
                                raise ProviderOutcomeUnknown()
                            suffix = content[len(prefix):]
                            if suffix:
                                on_delta(suffix)
                                collected.append(suffix)
                elif method == "turn/completed":
                    done = params.get("turn")
                    if not isinstance(done, dict):
                        raise ProviderError("Codex 缺少完成状态")
                    if expected_turn is not None and done.get("id") != expected_turn:
                        continue
                    if done.get("status") == "interrupted" and self._cancel.is_set():
                        raise ProviderCancelled()
                    if done.get("status") == "interrupted":
                        raise ProviderOutcomeUnknown()
                    if done.get("status") == "failed":
                        raise ProviderError("Codex 模型执行失败", code="provider_failed")
                    if done.get("status") != "completed":
                        raise ProviderOutcomeUnknown()
                    completed = True
                    break
            if not completed:
                raise ProviderOutcomeUnknown()
            if not collected:
                raise ProviderError("Codex 无文本输出", code="provider_failed")
            return "".join(collected)
        except ProviderOutcomeUnknown as exc:
            if not dispatched:
                raise ProviderError(
                    "Codex 初始化前连接中断", code="provider_unavailable"
                ) from exc
            raise
        except (TimeoutError, OSError) as exc:
            if dispatched:
                raise ProviderOutcomeUnknown() from exc
            raise ProviderError("Codex App Server 初始化失败", code="provider_unavailable") from exc
        finally:
            with self._lock:
                if self._process is process:
                    self._process = None
            if process.stdin:
                with suppress(OSError):
                    process.stdin.close()
            if process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=4)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait(timeout=3)


class _RejectRedirect(urllib.request.HTTPRedirectHandler):
    """Bearer credentials must never be forwarded to a redirected host."""

    def redirect_request(self, req: Any, fp: Any, code: int, msg: str,
                         headers: Any, newurl: str) -> None:
        del req, fp, code, msg, headers, newurl
        return None


def _open_api_stream(request: urllib.request.Request, *, timeout: float) -> Any:
    return urllib.request.build_opener(_RejectRedirect).open(request, timeout=timeout)


class OpenAIChatProvider:
    def __init__(self, credentials: ChatCredentials):
        self.credentials = credentials

    def generate(
        self, *, worktree: str, model: str, text: str,
        history: list[dict[str, str]], thread_id: str | None,
        on_delta: Callable[[str], None], on_thread: Callable[[str], None],
    ) -> str:
        del worktree, thread_id, on_thread
        from .chat_credentials import validate_api_base_url

        settings = self.credentials.get_settings()
        base_url = validate_api_base_url(str(settings["base_url"]))
        protocol = settings["api_protocol"]
        key = self.credentials.api_key()
        if not key:
            raise ProviderError("请先在 Chat 设置中配置 API Key")
        instructions = (
            "你是 RoAgent Studio 中的对话智能体。"
            "此模式只能回答问题，不能执行工具或修改用户文件。"
            "请使用用户的语言回答。"
        )
        messages = [*history, {"role": "user", "content": text}]
        if protocol == "responses":
            endpoint = base_url + "/responses"
            payload = {
                "model": model, "input": messages, "store": False,
                "stream": True, "instructions": instructions,
            }
        elif protocol == "chat_completions":
            endpoint = base_url + "/chat/completions"
            payload = {
                "model": model,
                "messages": [{"role": "system", "content": instructions}, *messages],
                "stream": True,
            }
        elif protocol == "anthropic_messages":
            endpoint = base_url + "/v1/messages"
            payload = {
                "model": model,
                "system": instructions,
                "messages": messages,
                "max_tokens": 512,
                "stream": True,
            }
            # DeepSeek Anthropic-compatible route defaults may spend a small
            # output budget on thinking alone. Use their documented opt-out
            # for low-latency ordinary Chat; never force it on other providers.
            if urlsplit(base_url).hostname == "api.deepseek.com":
                payload["thinking"] = {"type": "disabled"}
        else:
            raise ProviderError("API 协议配置无效")
        request_headers = {
            "Content-Type": "application/json",
            "Accept": "text/event-stream",
        }
        if protocol == "anthropic_messages":
            request_headers["x-api-key"] = key
            request_headers["anthropic-version"] = "2023-06-01"
        else:
            request_headers["Authorization"] = "Bearer " + key
        request = urllib.request.Request(
            endpoint,
            data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            headers=request_headers,
            method="POST",
        )
        collected: list[str] = []
        finished = False
        saw_done = False
        try:
            with _open_api_stream(request, timeout=130) as reply:
                for line in reply:
                    decoded = line.decode("utf-8", "replace").strip()
                    if not decoded.startswith("data:"):
                        continue
                    value = decoded[5:].strip()
                    if value == "[DONE]":
                        saw_done = True
                        break
                    try:
                        event = json.loads(value)
                    except ValueError:
                        continue
                    if not isinstance(event, dict):
                        continue
                    if protocol == "responses":
                        kind = event.get("type")
                        if kind == "response.output_text.delta":
                            delta = event.get("delta")
                            if isinstance(delta, str) and delta:
                                collected.append(delta)
                                on_delta(delta)
                        elif kind == "response.output_text.done":
                            output = event.get("text")
                            if isinstance(output, str) and output:
                                prefix = "".join(collected)
                                if not output.startswith(prefix):
                                    raise ProviderOutcomeUnknown()
                                if len(output) > len(prefix):
                                    suffix = output[len(prefix):]
                                    collected.append(suffix)
                                    on_delta(suffix)
                        elif kind == "response.completed":
                            finished = True
                            break
                        elif kind in ("response.failed", "response.incomplete", "error"):
                            raise ProviderError("Responses API 返回未完成或错误状态")
                    elif protocol == "anthropic_messages":
                        kind = event.get("type")
                        if kind == "content_block_delta":
                            delta = event.get("delta")
                            if isinstance(delta, dict) and delta.get("type") == "text_delta":
                                content = delta.get("text")
                                if isinstance(content, str) and content:
                                    collected.append(content)
                                    on_delta(content)
                        elif kind == "message_delta":
                            detail = event.get("delta")
                            if isinstance(detail, dict) and detail.get("stop_reason") in (
                                "max_tokens", "refusal",
                            ):
                                raise ProviderError("Anthropic 路由未完整完成回复")
                        elif kind == "message_stop":
                            finished = True
                            break
                        elif kind == "error":
                            raise ProviderError("Anthropic 路由返回错误事件")
                    else:
                        if event.get("error"):
                            raise ProviderError("兼容路由返回错误")
                        choices = event.get("choices")
                        if not isinstance(choices, list):
                            continue
                        for choice in choices:
                            if not isinstance(choice, dict):
                                continue
                            delta = choice.get("delta")
                            if isinstance(delta, dict):
                                content = delta.get("content")
                                if isinstance(content, str) and content:
                                    collected.append(content)
                                    on_delta(content)
                            reason = choice.get("finish_reason")
                            if reason == "stop":
                                finished = True
                            elif reason in ("length", "content_filter"):
                                raise ProviderError("兼容路由未完整结束回复")
        except urllib.error.HTTPError as exc:
            # Do not expose upstream URLs, bearer tokens or error bodies.
            error_code = (
                "authentication_failed" if exc.code in (401, 403)
                else "rate_limited" if exc.code == 429
                else "provider_failed"
            )
            raise ProviderError(
                "API 路由返回非成功 HTTP 状态", code=error_code,
            ) from exc
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            raise ProviderError(
                "API 路由连接失败或超时", code="network_unavailable",
            ) from exc
        if protocol == "chat_completions" and saw_done and collected:
            finished = True
        if not finished:
            raise ProviderError("模型路由未返回完整的流式完成信号")
        if not collected:
            raise ProviderError("模型请求结束但没有返回文本")
        return "".join(collected)


def provider_for(name: str, credentials: ChatCredentials) -> Any:
    if name == "omp_cli":
        from .omp_rpc import OmpChatProvider
        return OmpChatProvider()
    if name == "omp_native":
        from .omp_native_chat import OmpNativeChatProvider
        return OmpNativeChatProvider()
    if name == "codex":
        return CodexChatProvider()
    if name == "openai_api":
        return OpenAIChatProvider(credentials)
    raise ProviderError("未知 Chat Provider")
