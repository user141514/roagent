"""Optional OMP-backed Chat and OAuth. OMP remains the sole credential owner.

The RPC child is a no-tools, no-session process; it never reads or copies the
user's OMP credential database. RoAgent owns only a short-lived presentation
of provider status and the browser-login workflow, never OAuth tokens.
"""
from __future__ import annotations

import json
import os
import pathlib
import queue
import re
import shutil
import subprocess
import threading
import time
from collections.abc import Callable
from contextlib import suppress
from datetime import UTC, datetime
from typing import Any
from urllib.parse import urlsplit


class OmpRpcError(ValueError):
    pass


def _now() -> str:
    return datetime.now(UTC).isoformat()


def _omp_command() -> list[str]:
    """Launch the actual OMP CLI, not a shell or a user-provided command."""
    bun = shutil.which("bun")
    if not bun:
        raise OmpRpcError("本机没有找到 Bun，无法运行 OMP CLI")
    app_data = os.environ.get("APPDATA", "")
    if not app_data:
        raise OmpRpcError("没有可用的本机 OMP 安装目录")
    script = (pathlib.Path(app_data) / "npm" / "node_modules"
              / "@oh-my-pi" / "pi-coding-agent" / "dist" / "cli.js")
    if not script.is_file():
        raise OmpRpcError("没有找到 OMP CLI，请先安装 OMP")
    return [bun, str(script)]


def omp_installed() -> bool:
    try:
        _omp_command()
        return True
    except OmpRpcError:
        return False


def _auth_url(value: Any) -> str:
    if not isinstance(value, str) or not 12 <= len(value) <= 8192:
        raise OmpRpcError("OMP 没有返回有效的授权网址")
    try:
        parsed = urlsplit(value)
        if (parsed.scheme != "https" or not parsed.hostname or
                parsed.username is not None or parsed.password is not None or
                parsed.fragment):
            raise OmpRpcError("OMP 返回了不受支持的授权网址")
    except ValueError as exc:
        raise OmpRpcError("OMP 授权网址格式无效") from exc
    return value


class OmpRpcSession:
    """One owned no-tools RPC process; optional OMP-owned persistent transcript.

    Authentication probes and legacy Chat remain ephemeral by default.
    A future Chat bridge may pass a dedicated, isolated session directory
    and use OMP's native open_session / prompt_result contract.
    """

    def __init__(
        self, *, cwd: str | None = None,
        session_dir: str | None = None,
        popen_factory: Any = subprocess.Popen,
    ):
        args = [
            *_omp_command(), "--mode", "rpc", "--no-tools",
            "--no-extensions", "--no-skills", "--no-rules",
            "--no-ui", "--cwd", cwd or os.getcwd(),
        ]
        if session_dir is None:
            args.append("--no-session")
        else:
            location = pathlib.Path(session_dir)
            if not location.is_absolute():
                raise OmpRpcError("OMP 持久会话目录必须是绝对路径")
            location.mkdir(parents=True, exist_ok=True)
            args.extend(["--session-dir", str(location.resolve())])
        try:
            self.process = popen_factory(
                args, cwd=cwd or os.getcwd(),
                stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                text=True, encoding="utf-8", errors="replace", bufsize=1,
                creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
            )
        except OSError as exc:
            raise OmpRpcError("OMP RPC 无法启动") from exc
        self.messages: queue.Queue[dict[str, Any] | None] = queue.Queue(maxsize=4096)
        self._seq = 0
        self._write_lock = threading.Lock()
        self._closed = False
        threading.Thread(target=self._read, daemon=True, name="RoAgentOmpRpcReader").start()

    def _read(self) -> None:
        try:
            assert self.process.stdout is not None
            for line in self.process.stdout:
                if len(line) > 1024 * 1024:
                    break  # OMP v1 frames are capped at 1 MiB.
                try:
                    item = json.loads(line)
                    if isinstance(item, dict):
                        self.messages.put(item, timeout=3)
                except ValueError:
                    continue
                except queue.Full:
                    break
        finally:
            with suppress(queue.Full):
                self.messages.put_nowait(None)

    def send(self, command: str, **fields: Any) -> str:
        with self._write_lock:
            if self._closed or self.process.poll() is not None or self.process.stdin is None:
                raise OmpRpcError("OMP RPC 已退出")
            self._seq += 1
            identifier = "roagent-" + str(self._seq)
            frame = {"id": identifier, "type": command, **fields}
            try:
                self.process.stdin.write(json.dumps(frame, ensure_ascii=False) + "\n")
                self.process.stdin.flush()
            except OSError as exc:
                raise OmpRpcError("OMP RPC 连接已中断") from exc
            return identifier

    def reply_ui(self, identifier: str, value: str) -> None:
        if not re.fullmatch(r"[\w:-]{1,128}", identifier):
            raise OmpRpcError("OMP 输入请求 ID 无效")
        with self._write_lock:
            if self._closed or self.process.poll() is not None or self.process.stdin is None:
                raise OmpRpcError("OMP 登录会话已关闭")
            self.process.stdin.write(
                json.dumps(
                    {"type": "extension_ui_response", "id": identifier, "value": value}
                ) + "\n",
            )
            self.process.stdin.flush()

    def next(self, timeout: float) -> dict[str, Any]:
        try:
            item = self.messages.get(timeout=max(.05, timeout))
        except queue.Empty as exc:
            raise OmpRpcError("OMP RPC 响应超时") from exc
        if item is None:
            raise OmpRpcError("OMP RPC 连接中断")
        return item

    def wait(self, identifier: str, timeout: float,
             on_event: Callable[[dict[str, Any]], None] | None = None) -> dict[str, Any]:
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            item = self.next(deadline - time.monotonic())
            if item.get("type") == "response" and item.get("id") == identifier:
                if item.get("success") is not True:
                    # Upstream error messages might contain request/credential metadata.
                    raise OmpRpcError("OMP RPC 拒绝了 " + str(item.get("command", "请求")))
                data = item.get("data") or {}
                if not isinstance(data, dict):
                    raise OmpRpcError("OMP RPC 返回无效数据")
                return data
            if on_event is not None:
                on_event(item)
        raise OmpRpcError("OMP RPC 响应超时")

    def request(self, command: str, *, timeout: float = 22,
                on_event: Callable[[dict[str, Any]], None] | None = None,
                **fields: Any) -> dict[str, Any]:
        identifier = self.send(command, **fields)
        return self.wait(identifier, timeout, on_event)

    def close(self) -> None:
        with self._write_lock:
            if self._closed:
                return
            self._closed = True
        if self.process.poll() is None:
            self.process.terminate()
            try:
                self.process.wait(timeout=3)
            except subprocess.TimeoutExpired:
                self.process.kill()
                self.process.wait(timeout=3)
        if self.process.stdin is not None:
            with suppress(OSError):
                self.process.stdin.close()


class OmpAuthManager:
    """Explicit one-at-a-time OAuth operation; never persists credentials."""

    def __init__(self, *, rpc_factory: Any = OmpRpcSession, login_ttl: int = 600):
        self.rpc_factory = rpc_factory
        self.login_ttl = login_ttl
        self._lock = threading.RLock()
        self._status = "idle"
        self._provider_id: str | None = None
        self._started_at: str | None = None
        self._deadline = 0.0
        self._reason: str | None = None
        self._url: str | None = None
        self._input_id: str | None = None
        self._input_title: str | None = None
        self._session: OmpRpcSession | None = None
        self._generation = 0

    @staticmethod
    def _providers(session: OmpRpcSession) -> list[dict[str, Any]]:
        data = session.request("get_login_providers", timeout=24)
        items = data.get("providers")
        if not isinstance(items, list):
            raise OmpRpcError("OMP 未返回 Provider 清单")
        return [
            {"id": item["id"][:80], "name": str(item.get("name", item["id"]))[:90],
             "available": item.get("available") is True,
             "authenticated": item.get("authenticated") is True}
            for item in items[:150]
            if isinstance(item, dict) and isinstance(item.get("id"), str)
        ]

    def providers(self) -> dict[str, Any]:
        if not omp_installed():
            return {"installed": False, "reachable": False, "providers": [],
                    "observed_at": _now(), "reason": "本机未安装 OMP CLI"}
        session = None
        try:
            session = self.rpc_factory()
            records = self._providers(session)
            return {"installed": True, "reachable": True, "providers": records,
                    "observed_at": _now(), "reason": None}
        except (OmpRpcError, OSError):
            return {"installed": True, "reachable": False, "providers": [],
                    "observed_at": _now(), "reason": "OMP RPC 认证状态暂时无法读取"}
        finally:
            if session is not None:
                session.close()

    def models(self) -> dict[str, Any]:
        """Observed OMP catalog/selection. No login, credentials, or model turn."""
        session = None
        try:
            session = self.rpc_factory()
            state = session.request("get_state", timeout=24)
            observed = state.get("model")
            current = (
                {"provider": observed["provider"], "id": observed["id"]}
                if isinstance(observed, dict)
                and isinstance(observed.get("provider"), str)
                and isinstance(observed.get("id"), str)
                else None
            )
            data = session.request("get_available_models", timeout=40)
            raw = data.get("models")
            if not isinstance(raw, list):
                raise OmpRpcError("OMP 未返回有效模型清单")
            valid = re.compile(r"^[a-zA-Z0-9_.:@/+-]{1,160}$")
            models = []
            for item in raw[:300]:
                if not isinstance(item, dict):
                    continue
                provider, identifier = item.get("provider"), item.get("id")
                if (isinstance(provider, str) and isinstance(identifier, str)
                        and valid.fullmatch(provider) and valid.fullmatch(identifier)):
                    models.append({"provider": provider, "id": identifier})
            return {"current": current, "models": models,
                    "truncated": len(raw) > 300, "observed_at": _now()}
        except (OmpRpcError, OSError) as error:
            raise OmpRpcError("OMP 模型清单暂时不可用") from error
        finally:
            if session is not None:
                session.close()

    def state(self) -> dict[str, Any]:
        with self._lock:
            if self._status == "pending" and time.monotonic() > self._deadline:
                self._cancel_locked("expired")
            return {
                "status": self._status, "provider_id": self._provider_id,
                "started_at": self._started_at, "reason": self._reason,
                "authorization_url": self._url if self._status == "pending" else None,
                "input_title": self._input_title if self._status == "pending" else None,
            }

    def start(self, provider_id: str) -> dict[str, Any]:
        if not isinstance(provider_id, str) or not re.fullmatch(
            r"[a-zA-Z0-9_.-]{1,80}", provider_id
        ):
            raise OmpRpcError("Provider ID 无效")
        if not omp_installed():
            raise OmpRpcError("本机尚未安装 OMP")
        with self._lock:
            if self._status == "pending":
                raise OmpRpcError("已有一个 OMP 登录流程正在执行")
            self._generation += 1
            generation = self._generation
            self._provider_id = provider_id
            self._started_at = _now()
            self._deadline = time.monotonic() + self.login_ttl
            self._status = "pending"
            self._reason = self._url = self._input_id = self._input_title = None
            worker = threading.Thread(
                target=self._run_login, args=(generation, provider_id),
                daemon=True, name="RoAgentOmpLogin",
            )
            worker.start()
            return self.state()

    def _run_login(self, generation: int, provider_id: str) -> None:
        session = None
        try:
            session = self.rpc_factory()
            with self._lock:
                if generation != self._generation or self._status != "pending":
                    return
                self._session = session
            prior = self._providers(session)
            if not any(p["id"] == provider_id and p["available"] for p in prior):
                raise OmpRpcError("该 OMP Provider 不支持授权")
            def event(message: dict[str, Any]) -> None:
                if message.get("type") != "extension_ui_request":
                    return
                method = message.get("method")
                with self._lock:
                    if generation != self._generation or self._status != "pending":
                        raise OmpRpcError("登录流程已取消")
                    if method == "open_url":
                        self._url = _auth_url(message.get("url"))
                    elif method == "input":
                        identifier = message.get("id")
                        if not isinstance(identifier, str):
                            raise OmpRpcError("OMP 输入事件缺少 ID")
                        self._input_id = identifier
                        self._input_title = str(message.get("title", "授权验证码"))[:180]
            session.request("login", providerId=provider_id, timeout=self.login_ttl, on_event=event)
            verified = self._providers(session)
            if not any(p["id"] == provider_id and p["authenticated"] for p in verified):
                raise OmpRpcError("OMP 未确认凭据已经保存")
            with self._lock:
                if generation == self._generation and self._status == "pending":
                    self._status = "completed"
                    self._url = self._input_id = self._input_title = None
        except (OmpRpcError, OSError):
            with self._lock:
                if generation == self._generation and self._status == "pending":
                    self._status = "failed"
                    self._reason = "OMP 登录失败，或未能验证持久化的认证状态"
                    self._url = self._input_id = self._input_title = None
        finally:
            if session is not None:
                session.close()
            with self._lock:
                if self._session is session:
                    self._session = None

    def submit_code(self, value: str) -> dict[str, Any]:
        if not isinstance(value, str) or not 1 <= len(value) <= 8192:
            raise OmpRpcError("授权验证码内容无效")
        with self._lock:
            if self._status != "pending" or not self._session or not self._input_id:
                raise OmpRpcError("当前没有需要输入的 OMP 授权验证码")
            identifier = self._input_id
            self._input_id = self._input_title = None
            self._session.reply_ui(identifier, value)
            return self.state()

    def _cancel_locked(self, status: str) -> None:
        self._generation += 1
        session = self._session
        self._session = None
        self._status = status
        self._url = self._input_id = self._input_title = None
        if session is not None:
            session.close()

    def cancel(self) -> dict[str, Any]:
        with self._lock:
            if self._status == "pending":
                self._cancel_locked("cancelled")
            return self.state()

    def close(self) -> None:
        with self._lock:
            self._cancel_locked("cancelled")


class OmpChatProvider:
    """One no-tools OMP RPC process per user-requested Chat turn.

    The RoAgent turn owns this object and its child process. UI detachment
    does not stop it; an explicit stop requests abort in the same RPC session.
    """

    def __init__(self) -> None:
        self._cancel = threading.Event()
        self._session_lock = threading.Lock()
        self._session: OmpRpcSession | None = None

    def cancel(self) -> None:
        """Request cancellation. Only a real terminal event can confirm it."""
        self._cancel.set()

    def close(self) -> None:
        """Service shutdown fences this owned subprocess, not the user's CLI."""
        self._cancel.set()
        with self._session_lock:
            owned = self._session
        if owned is not None:
            owned.close()

    def generate(self, *, worktree: str, model: str, text: str,
                 history: list[dict[str, str]], thread_id: str | None,
                 on_delta: Callable[[str], None], on_thread: Callable[[str], None]) -> str:
        del thread_id, on_thread  # OMP owns the credential and external session.
        from .chat_providers import (
            ProviderCancelled,
            ProviderError,
            ProviderOutcomeUnknown,
            _chat_prompt,
        )
        session = None
        dispatched = False
        if self._cancel.is_set():
            raise ProviderCancelled()
        try:
            session = OmpRpcSession(cwd=worktree)
            with self._session_lock:
                self._session = session
            if self._cancel.is_set():
                raise ProviderCancelled()
            requested = None
            if model:
                model_provider, separator, model_id = model.partition("/")
                if not separator or not model_provider or not model_id:
                    raise ProviderError("OMP 模型选择不完整")
                selected = session.request(
                    "set_model", provider=model_provider, modelId=model_id, timeout=45
                )
                if selected.get("provider") != model_provider or selected.get("id") != model_id:
                    raise ProviderError("OMP 未确认所选模型")
                requested = (model_provider, model_id)
            data = session.request("get_state")
            active_model = data.get("model")
            if not isinstance(active_model, dict) or not active_model.get("id"):
                raise ProviderError("OMP 没有选中可用模型")
            if requested and (
                active_model.get("provider"), active_model.get("id")
            ) != requested:
                raise ProviderError("OMP 当前模型与对话绑定不一致")
            # A single user send is one provider attempt. The standard OMP
            # automatic-retry loop can silently hold a broken Chat for minutes.
            # This setting belongs only to this ephemeral RPC child.
            session.request("set_auto_retry", enabled=False, timeout=15)
            if self._cancel.is_set():
                raise ProviderCancelled()
            dispatched = True  # Even a lost write ACK leaves effects uncertain.
            reply_id = session.send("prompt", message=_chat_prompt(text, history))
            deadline = time.monotonic() + 120
            accepted = False
            ended = False
            pieces: list[str] = []
            abort_id: str | None = None
            abort_sent_at = 0.0
            while time.monotonic() < deadline:
                if self._cancel.is_set() and abort_id is None:
                    abort_id = session.send("abort")
                    abort_sent_at = time.monotonic()
                if abort_id and time.monotonic() - abort_sent_at > 12:
                    raise ProviderOutcomeUnknown()
                try:
                    message = session.next(min(0.75, deadline - time.monotonic()))
                except OmpRpcError as exc:
                    # Poll the cancellation flag without changing RPC framing.
                    if str(exc) == "OMP RPC 响应超时":
                        continue
                    raise
                if message.get("type") == "response" and message.get("id") == abort_id:
                    if message.get("success") is not True:
                        raise ProviderOutcomeUnknown()
                    continue
                if message.get("type") == "response" and message.get("id") == reply_id:
                    if message.get("success") is not True:
                        raise ProviderError("OMP 拒绝本轮消息")
                    payload = message.get("data")
                    if isinstance(payload, dict) and payload.get("agentInvoked") is False:
                        raise ProviderError("OMP 未启动模型推理")
                    accepted = True
                elif message.get("type") == "message_update":
                    item = message.get("assistantMessageEvent")
                    if isinstance(item, dict) and item.get("type") == "text_delta":
                        delta = item.get("delta")
                        if isinstance(delta, str) and delta:
                            on_delta(delta)
                            pieces.append(delta)
                elif message.get("type") == "agent_end":
                    messages = message.get("messages")
                    if isinstance(messages, list):
                        for item in messages:
                            if isinstance(item, dict) and item.get("role") == "assistant" and (
                                item.get("stopReason") in {"error", "aborted"}
                            ):
                                if item.get("stopReason") == "aborted" and self._cancel.is_set():
                                    # A terminal abort from this owned session proves it stopped.
                                    raise ProviderCancelled()
                                message_text = str(item.get("errorMessage") or "")
                                lower = message_text.lower()
                                if "unable to connect" in lower or "network error" in lower:
                                    code = "network_unavailable"
                                elif any(term in lower for term in (
                                    "unauthorized", "invalid api key", "status 401", "status 403"
                                )):
                                    code = "authentication_failed"
                                else:
                                    code = "provider_failed"
                                raise ProviderError("OMP 模型 Turn 未成功完成", code=code)
                    ended = True
                if accepted and ended:
                    break
            if not accepted or not ended:
                raise ProviderOutcomeUnknown()
            output = session.request("get_last_assistant_text", timeout=15).get("text")
            if not isinstance(output, str) or not output:
                raise ProviderError("OMP 完成但没有产生文字回复")
            prefix = "".join(pieces)
            if not output.startswith(prefix):
                raise ProviderError("OMP 流式回复与最终结果不一致")
            if output != prefix:
                on_delta(output[len(prefix):])
            return output
        except OmpRpcError as exc:
            if dispatched:
                raise ProviderOutcomeUnknown() from exc
            raise ProviderError("OMP Chat 初始化失败", code="provider_unavailable") from exc
        finally:
            with self._session_lock:
                self._session = None
            if session is not None:
                session.close()
