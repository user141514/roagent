"""Direct HTTP model transport for RoAgent's own tool/child execution loop.

No CLI, agent SDK, implicit login, provider fallback, redirects or automatic
retries. A run receives one immutable API route/key snapshot; children inherit
that route. Keys are never included in events, errors, model context or output.
"""
from __future__ import annotations

import asyncio
import ipaddress
import json
import os
import re
import threading
import time
import urllib.request
from contextlib import suppress
from typing import Any
from urllib.parse import urlsplit

import httpx

from .chat_credentials import (
    MODEL_RE,
    CredentialError,
    validate_api_base_url,
    validate_api_route_protocol,
)
from .chat_providers import ProviderCancelled, ProviderError, ProviderOutcomeUnknown


def parse_wininet_https_proxy(raw: str) -> str | None:
    """Only the explicitly configured Windows HTTPS proxy, never raw credentials."""
    if not isinstance(raw, str) or not raw.strip():
        return None
    raw = raw.strip()
    if raw.partition("=")[0].strip().lower() in {"http", "https", "socks"}:
        entries = {}
        for part in raw.split(";"):
            if "=" not in part:
                continue
            key, value = part.split("=", 1)
            entries[key.strip().lower()] = value.strip()
        if "https" not in entries:
            if "socks" in entries:
                raise ProviderError(
                    "Windows 代理只配置了 SOCKS；请启用 HTTP 混合代理端口",
                    code="provider_unavailable",
                )
            return None
        raw = entries["https"]
    candidate = raw if "://" in raw else "http://" + raw
    try:
        parsed = urlsplit(candidate)
        port = parsed.port
    except ValueError as error:
        raise ProviderError(
            "Windows HTTPS 代理地址格式无效", code="provider_unavailable",
        ) from error
    if (
        parsed.scheme not in ("http", "https")
        or not parsed.hostname or not port
        or parsed.username is not None or parsed.password is not None
        or parsed.path not in ("", "/") or parsed.query or parsed.fragment
        or "\\" in candidate or any(ch.isspace() for ch in candidate)
    ):
        raise ProviderError("Windows HTTPS 代理地址格式无效", code="provider_unavailable")
    return candidate.rstrip("/")


def windows_https_proxy() -> str | None:
    """Read WinINET's HTTPS proxy when Python has no proxy environment.

    Windows browsers/PowerShell can use a WinINET proxy without exporting
    HTTPS_PROXY. httpx does not consult that registry setting by default.
    """
    if os.name != "nt":
        return None
    try:
        import winreg

        with winreg.OpenKey(
            winreg.HKEY_CURRENT_USER,
            r"Software\Microsoft\Windows\CurrentVersion\Internet Settings",
        ) as key:
            enabled = winreg.QueryValueEx(key, "ProxyEnable")[0]
            if not enabled:
                return None
            server = winreg.QueryValueEx(key, "ProxyServer")[0]
    except OSError:
        return None
    return parse_wininet_https_proxy(server)


def model_api_proxy(base_url: str) -> str | None:
    """Let explicit env settings win; otherwise use the Windows OS HTTPS proxy."""
    host = (urlsplit(base_url).hostname or "").lower()
    try:
        if host == "localhost" or ipaddress.ip_address(host).is_loopback:
            return None
    except ValueError:
        pass
    if any(
        os.environ.get(key) for key in (
            "HTTPS_PROXY", "https_proxy", "ALL_PROXY", "all_proxy",
            "HTTP_PROXY", "http_proxy",
        )
    ):
        return None
    if urllib.request.proxy_bypass(host):
        return None
    return windows_https_proxy()


def _text(message: dict) -> str:
    content = message.get("content", "")
    if isinstance(content, str):
        return content
    return "".join(block.get("text", "") for block in content
                   if isinstance(block, dict) and block.get("type") == "text")


def _calls(message: dict) -> list[dict]:
    content = message.get("content")
    return [b for b in content if isinstance(b, dict) and b.get("type") == "toolCall"] \
        if isinstance(content, list) else []


def _tool(identifier: Any, name: Any, arguments: Any) -> dict:
    try:
        value = json.loads(arguments) if isinstance(arguments, str) else arguments
    except (ValueError, TypeError) as error:
        raise ProviderOutcomeUnknown() from error
    if (not isinstance(identifier, str) or not identifier or len(identifier) > 256
            or not isinstance(name, str) or not name or len(name) > 80
            or not isinstance(value, dict)):
        raise ProviderOutcomeUnknown()
    return {"type": "toolCall", "id": identifier, "name": name, "arguments": value}


def _safe_error_code(raw: Any) -> str:
    """Whitelist only provider-defined categories, never upstream messages."""
    if not isinstance(raw, dict):
        return "provider_failed"
    values = {
        item.strip().lower()
        for key in ("code", "type")
        if isinstance((item := raw.get(key)), str)
    }
    if values.intersection({
        "insufficient_quota", "billing_hard_limit_reached",
        "usage_limit_reached", "credits_exhausted", "billing_not_active",
        "credit_balance_exhausted", "organization_usage_limit_exceeded",
        "organization_spend_limit_exceeded", "project_spend_limit_exceeded",
    }):
        return "quota_exceeded"
    if values.intersection({
        "rate_limit_exceeded", "rate_limit_error", "too_many_requests",
    }):
        return "rate_limited"
    value = str(raw.get("code") or raw.get("type") or "").strip().lower()
    if value in {
        "invalid_api_key", "invalid_authentication", "authentication_failed",
        "insufficient_permissions", "access_terminated",
    }:
        return "authentication_failed"
    if value in {
        "model_not_found", "unsupported_model", "invalid_model", "invalid_request_error",
        "unsupported_parameter",
    }:
        return "provider_unavailable"
    if value in {
        "server_error", "internal_error", "upstream_error", "service_unavailable",
        "overloaded_error",
    }:
        return "network_unavailable"
    if value in {"context_length_exceeded", "max_output_tokens"}:
        return "budget_exceeded"
    return "provider_failed"


def _http_failure(status: int, error: Any = None) -> ProviderError:
    code = _safe_error_code(error)
    if code == "provider_failed":
        code = "authentication_failed" if status in (401, 403) else (
            "rate_limited" if status == 429 else
            "quota_exceeded" if status == 402 else
            "network_unavailable" if status >= 500 else "provider_unavailable"
        )
    return ProviderError(f"API 请求未成功（HTTP {status}）", code=code)


def _stream_failure(event: dict) -> ProviderError:
    name = event.get("type")
    body = event.get("response")
    if not isinstance(body, dict):
        body = {}
    if name == "response.incomplete":
        details = body.get("incomplete_details")
        if isinstance(details, dict) and details.get("reason") in {
            "max_output_tokens", "max_tokens",
        }:
            return ProviderError("API 输出达到最大 token 预算", code="budget_exceeded")
    candidate = body.get("error", event.get("error"))
    if name == "error":
        candidate = event
    return ProviderError("API 本轮响应未完成", code=_safe_error_code(candidate))


def check_api_connection(
    *, settings: dict, api_key: str | None, transport: Any = None,
) -> dict[str, Any]:
    """One authenticated, read-only GET; never a model call or billable probe.

    This proves reachability, token authorization and model visibility only.
    It deliberately cannot certify inference, usage quota or tool capability.
    """
    empty = {
        "status": "not_configured", "key_accepted": False,
        "model_listed": False, "suggested_models": [], "available_models": [],
    }
    if not api_key:
        return empty
    base = validate_api_base_url(str(settings["base_url"]))
    parsed = urlsplit(base)
    if parsed.scheme != "https":
        return {**empty, "status": "unsupported_route"}
    if parsed.hostname == "api.openai.com" and parsed.path == "/v1":
        model_url = base + "/models"
        source = "openai"
    elif parsed.hostname == "api.deepseek.com" and parsed.path in (
        "", "/", "/v1", "/anthropic", "/anthropic/v1",
    ):
        # DeepSeek /models is served on its OpenAI-compatible root even
        # when the user's model API uses the Anthropic /anthropic gateway.
        # This is the SAME exact official hostname and credential owner.
        model_url = "https://api.deepseek.com/models"
        source = "deepseek"
    else:
        return {**empty, "status": "unsupported_route"}
    try:
        validate_api_route_protocol(base, str(settings["api_protocol"]))
    except CredentialError:
        return {**empty, "status": "protocol_mismatch"}

    async def call() -> dict[str, Any]:
        try:
            selected_proxy = None if transport is not None else model_api_proxy(base)
            async with httpx.AsyncClient(
                transport=transport, proxy=selected_proxy, follow_redirects=False,
                timeout=httpx.Timeout(connect=20, read=12, write=10, pool=10),
            ) as client:
                response = await client.get(
                    model_url, headers={"Authorization": "Bearer " + api_key},
                )
        except ProviderError as error:
            return {**empty, "status": error.code}
        except httpx.HTTPError:
            return {**empty, "status": "network_unavailable"}
        if response.status_code != 200:
            details = None
            try:
                if len(response.content) <= 8192:
                    body = response.json()
                    if isinstance(body, dict):
                        details = body.get("error")
            except (ValueError, TypeError):
                pass
            return {
                **empty,
                "status": _http_failure(response.status_code, details).code,
            }
        try:
            body = response.json()
            values = body.get("data")
            if not isinstance(values, list):
                raise ValueError("invalid model list")
            models = {
                row.get("id") for row in values
                if isinstance(row, dict) and isinstance(row.get("id"), str)
            }
        except (ValueError, AttributeError):
            return {**empty, "status": "provider_unavailable", "key_accepted": True}

        configured = str(settings["model"])
        # DeepSeek's documented legacy aliases map to V4.1 Flash. This
        # does not prove cost/quota or completion of an actual model turn.
        deepseek_alias = {
            "deepseek-v4-flash": "deepseek-flash",
            "deepseek-v4-flash-vision-exp": "deepseek-flash",
        }
        model_listed = configured in models or (
            source == "deepseek" and deepseek_alias.get(configured) in models
        )
        priority = (
            ("deepseek-flash", "deepseek-v4-pro")
            if source == "deepseek" else
            ("gpt-5.5", "gpt-5.6-terra", "gpt-5.6-luna",
             "gpt-5.6-sol", "gpt-6-luna", "gpt-6-sol")
        )
        suggestions = [item for item in priority if item in models][:6]
        # GET /models does not certify inference/tools/price. Only offer
        # syntactically valid text-model candidates, not embeddings/audio.
        candidates = sorted(
            item for item in models
            if MODEL_RE.fullmatch(item)
            and (
                item.startswith("deepseek-") if source == "deepseek"
                else (item.startswith("gpt-") or re.match(r"^o[1-9][0-9]*($|-)", item))
            )
            and not any(x in item for x in ("-audio", "-realtime", "-tts", "-image"))
        )[:80]
        return {
            "status": "connected" if model_listed else "model_not_listed",
            "key_accepted": True,
            "model_listed": model_listed,
            "suggested_models": suggestions if not model_listed else [],
            "available_models": candidates,
        }

    return asyncio.run(call())


def _chat_input(messages: list[dict]) -> list[dict]:
    result = []
    for message in messages:
        role = message.get("role")
        if role == "toolResult":
            result.append({"role": "tool", "tool_call_id": message["toolCallId"],
                           "content": _text(message)})
        elif role == "assistant":
            entry: dict[str, Any] = {"role": "assistant", "content": _text(message) or None}
            calls = _calls(message)
            if calls:
                entry["tool_calls"] = [{"id": c["id"], "type": "function", "function": {
                    "name": c["name"], "arguments": json.dumps(c["arguments"], ensure_ascii=False),
                }} for c in calls]
            result.append(entry)
        elif role == "user":
            result.append({"role": "user", "content": _text(message)})
    return result


def _responses_input(messages: list[dict]) -> list[dict]:
    result = []
    for message in messages:
        role = message.get("role")
        if role == "toolResult":
            result.append({"type": "function_call_output", "call_id": message["toolCallId"],
                           "output": _text(message)})
        elif role == "assistant" and isinstance(message.get("_responses_output"), list):
            result.extend(message["_responses_output"])
        elif role in ("user", "assistant"):
            if _text(message):
                result.append({"role": role, "content": _text(message)})
            for call in _calls(message):
                result.append({"type": "function_call", "call_id": call["id"],
                               "name": call["name"], "arguments": json.dumps(call["arguments"])})
    return result


def _anthropic_input(messages: list[dict]) -> list[dict]:
    result = []
    for message in messages:
        role = message.get("role")
        if role == "toolResult":
            entry = {"role": "user", "content": [{"type": "tool_result",
                     "tool_use_id": message["toolCallId"], "content": _text(message),
                     "is_error": message.get("isError", False)}]}
        elif role == "assistant":
            content = message.get("_anthropic_content")
            if not isinstance(content, list):
                content = ([{"type": "text", "text": _text(message)}] if _text(message) else [])
                content += [{"type": "tool_use", "id": c["id"], "name": c["name"],
                             "input": c["arguments"]} for c in _calls(message)]
            entry = {"role": "assistant", "content": content}
        elif role == "user":
            entry = {"role": "user", "content": [{"type": "text", "text": _text(message)}]}
        else:
            continue
        if result and result[-1]["role"] == entry["role"]:
            result[-1]["content"].extend(entry["content"])
        else:
            result.append(entry)
    return result


class ApiChatModel:
    def __init__(self, *, settings: dict, api_key: str | None,
                 cancel: threading.Event | None = None, transport: Any = None,
                 timeout: float = 180):
        self.settings = dict(settings)
        self.key = api_key
        self.base = validate_api_base_url(str(settings["base_url"]))
        self.protocol = settings["api_protocol"]
        self.model = settings["model"]
        self.cancel = cancel or threading.Event()
        self.closed = threading.Event()
        self.transport, self.timeout = transport, timeout

    def close(self) -> None:
        self.closed.set()

    def _proxy(self) -> str | None:
        # MockTransport is an isolated test owner; never send it to a proxy.
        return None if self.transport is not None else model_api_proxy(self.base)

    def generate(self, *, workspace: str, model: str, system: str, messages: list[dict],
                 tools: list[dict], on_delta: Any, session_id: str | None = None) -> dict:
        del workspace, session_id
        if self.cancel.is_set() or self.closed.is_set():
            raise ProviderCancelled()
        if not self.key:
            raise ProviderError("尚未配置当前 API 地址对应的 Key", code="authentication_failed")
        if model != "api/" + self.model:
            raise ProviderError("对话模型与当前 API 配置不一致", code="provider_unavailable")
        return asyncio.run(self._bounded(system, messages, tools, on_delta))

    async def _bounded(self, system: str, messages: list[dict], tools: list[dict], delta: Any):
        task = asyncio.create_task(self._request(system, messages, tools, delta))
        started = time.monotonic()
        try:
            while not task.done():
                if self.cancel.is_set() or self.closed.is_set():
                    raise ProviderCancelled()
                if time.monotonic() - started >= self.timeout:
                    raise ProviderOutcomeUnknown()
                await asyncio.wait({task}, timeout=.1)
            return await task
        finally:
            if not task.done():
                task.cancel()
                with suppress(asyncio.CancelledError, Exception):
                    await task

    def _payload(self, system: str, messages: list[dict], tools: list[dict]):
        try:
            validate_api_route_protocol(self.base, self.protocol)
        except CredentialError as error:
            # Legacy incorrectly saved pairs must remain readable, but may
            # never send credentials or create a paid request using the wrong API.
            raise ProviderError(str(error), code="protocol_mismatch") from error
        headers = {"Authorization": "Bearer " + str(self.key), "Accept": "text/event-stream"}
        functions = [{"type": "function", "function": dict(tool)} for tool in tools]
        if self.protocol == "chat_completions":
            payload = {"model": self.model, "stream": True,
                       "messages": [{"role": "system", "content": system}, *_chat_input(messages)]}
            official = urlsplit(self.base).hostname == "api.openai.com"
            payload["max_completion_tokens" if official else "max_tokens"] = 4096
            if functions:
                payload.update(tools=functions, tool_choice="auto")
            return self.base + "/chat/completions", headers, payload
        if self.protocol == "responses":
            payload = {"model": self.model, "stream": True, "store": False,
                       "instructions": system, "input": _responses_input(messages),
                       "max_output_tokens": 4096, "include": ["reasoning.encrypted_content"]}
            if tools:
                payload.update(tools=[{"type": "function", **tool, "strict": False}
                                      for tool in tools], tool_choice="auto")
            return self.base + "/responses", headers, payload
        if self.protocol == "anthropic_messages":
            headers = {"x-api-key": str(self.key), "anthropic-version": "2023-06-01",
                       "Accept": "text/event-stream"}
            payload = {"model": self.model, "stream": True, "system": system,
                       "messages": _anthropic_input(messages), "max_tokens": 4096}
            if tools:
                payload["tools"] = [{"name": t["name"], "description": t["description"],
                                     "input_schema": t["parameters"]} for t in tools]
            # DeepSeek's Anthropic SDK base_url auto-appends /v1/messages.
            # RoAgent sends raw HTTP requests and must add the same /v1.
            uri = urlsplit(self.base)
            suffix = (
                "/v1/messages"
                if uri.hostname == "api.deepseek.com"
                and uri.path.rstrip("/") == "/anthropic"
                else "/messages"
            )
            return self.base + suffix, headers, payload
        raise ProviderError("未支持的 API 协议", code="provider_unavailable")

    async def _request(self, system: str, messages: list[dict], tools: list[dict], delta: Any):
        url, headers, payload = self._payload(system, messages, tools)
        chunks: list[str] = []
        calls: dict[int, dict] = {}
        blocks: dict[int, dict] = {}
        finish = None
        response_id = None
        result = None

        def emit(value):
            if value:
                if not isinstance(value, str) or sum(map(len, chunks)) + len(value) > 140000:
                    raise ProviderOutcomeUnknown()
                chunks.append(value)
                delta(value)

        try:
            async with (
                httpx.AsyncClient(
                    transport=self.transport, proxy=self._proxy(),
                    follow_redirects=False,
                    # Local OS proxies may need longer CONNECT/TLS setup.
                    # This extends the single attempt only; never resends.
                    timeout=httpx.Timeout(connect=30, read=120, write=15, pool=12),
                ) as client,
                client.stream("POST", url, headers=headers, json=payload) as response,
            ):
                    if response.status_code != 200:
                        # Bounded structured error classification. Never put
                        # the remote message or body in user-visible logs.
                        details = None
                        if response.headers.get("content-type", "").startswith("application/json"):
                            try:
                                if int(response.headers.get("content-length", "0")) <= 8192:
                                    raw_error = await response.aread()
                                    if len(raw_error) <= 8192:
                                        body = json.loads(raw_error)
                                        if isinstance(body, dict):
                                            details = body.get("error")
                            except (ValueError, TypeError, httpx.HTTPError):
                                pass
                        raise _http_failure(response.status_code, details)
                    if "text/event-stream" not in response.headers.get("content-type", ""):
                        raise ProviderError("API 未返回约定的流式事件", code="provider_unavailable")
                    data: list[str] = []
                    total = 0
                    async for line in response.aiter_lines():
                        if self.cancel.is_set() or self.closed.is_set():
                            raise ProviderCancelled()
                        total += len(line)
                        if len(line) > 1000000 or total > 4000000:
                            raise ProviderOutcomeUnknown()
                        if line.startswith("data:"):
                            data.append(line[5:].lstrip(" "))
                            continue
                        if line or not data:
                            continue
                        raw = "\n".join(data)
                        data.clear()
                        if raw == "[DONE]":
                            break
                        try:
                            event = json.loads(raw)
                        except ValueError as error:
                            raise ProviderOutcomeUnknown() from error
                        if not isinstance(event, dict):
                            raise ProviderOutcomeUnknown()
                        if event.get("error") or event.get("type") == "error":
                            raise _stream_failure(event)
                        if self.protocol == "chat_completions":
                            identity = event.get("id")
                            if identity:
                                if response_id and response_id != identity:
                                    raise ProviderOutcomeUnknown()
                                response_id = identity
                            for choice in event.get("choices", []):
                                if choice.get("index", 0) != 0:
                                    continue
                                change = choice.get("delta", {})
                                emit(change.get("content"))
                                for part in change.get("tool_calls", []):
                                    index = part.get("index")
                                    if type(index) is not int or not 0 <= index < 8:
                                        raise ProviderOutcomeUnknown()
                                    item = calls.setdefault(
                                        index, {"id": "", "name": "", "args": ""},
                                    )
                                    if part.get("id"):
                                        if item["id"] and item["id"] != part["id"]:
                                            raise ProviderOutcomeUnknown()
                                        item["id"] = part["id"]
                                    function = part.get("function", {})
                                    if function.get("name"):
                                        item["name"] += function["name"]
                                    if function.get("arguments"):
                                        item["args"] += function["arguments"]
                                    if len(item["args"]) > 100000:
                                        raise ProviderOutcomeUnknown()
                                if choice.get("finish_reason") is not None:
                                    finish = choice["finish_reason"]
                            if finish:
                                break
                        elif self.protocol == "responses":
                            kind = event.get("type")
                            if kind == "response.output_text.delta":
                                emit(event.get("delta"))
                            elif kind == "response.created":
                                response_id = event.get("response", {}).get("id")
                            elif kind in ("response.failed", "response.incomplete"):
                                raise _stream_failure(event)
                            elif kind == "response.completed":
                                body = event.get("response", {})
                                if body.get("status") != "completed" or (
                                    response_id and body.get("id") != response_id
                                ):
                                    raise ProviderOutcomeUnknown()
                                output = body.get("output")
                                if not isinstance(output, list):
                                    raise ProviderOutcomeUnknown()
                                text = "".join(block.get("text", "") for item in output
                                    if item.get("type") == "message"
                                    for block in item.get("content", [])
                                    if block.get("type") == "output_text")
                                content = ([{"type": "text", "text": text}] if text else [])
                                content += [_tool(item.get("call_id"), item.get("name"),
                                                  item.get("arguments")) for item in output
                                            if item.get("type") == "function_call"]
                                result = {"role": "assistant", "content": content,
                                          "stopReason": "toolUse" if any(
                                              x["type"] == "toolCall" for x in content) else "stop",
                                          "_responses_output": output}
                                break
                        else:
                            kind = event.get("type")
                            index = event.get("index", 0)
                            if kind == "content_block_start":
                                if type(index) is not int or not 0 <= index < 32:
                                    raise ProviderOutcomeUnknown()
                                block = dict(event.get("content_block", {}))
                                blocks[index] = block
                                if block.get("type") == "text":
                                    emit(block.get("text"))
                            elif kind == "content_block_delta":
                                block = blocks.get(index)
                                if block is None:
                                    raise ProviderOutcomeUnknown()
                                change = event.get("delta", {})
                                if change.get("type") == "text_delta":
                                    value = change.get("text", "")
                                    block["text"] = block.get("text", "") + value
                                    emit(value)
                                elif change.get("type") == "input_json_delta":
                                    block["_args"] = (
                                        block.get("_args", "") + change.get("partial_json", "")
                                    )
                                elif change.get("type") == "thinking_delta":
                                    block["thinking"] = (
                                        block.get("thinking", "") + change.get("thinking", "")
                                    )
                                elif change.get("type") == "signature_delta":
                                    block["signature"] = (
                                        block.get("signature", "") + change.get("signature", "")
                                    )
                            elif kind == "message_delta":
                                finish = event.get("delta", {}).get("stop_reason")
                            elif kind == "message_stop":
                                native = []
                                for index in sorted(blocks):
                                    block = blocks[index]
                                    if block.get("type") == "tool_use" and "_args" in block:
                                        block["input"] = json.loads(block.pop("_args"))
                                    native.append(block)
                                content = (
                                    [{"type": "text", "text": "".join(chunks)}] if chunks else []
                                )
                                content += [_tool(b.get("id"), b.get("name"), b.get("input"))
                                            for b in native if b.get("type") == "tool_use"]
                                stop = {"end_turn": "stop", "stop_sequence": "stop",
                                        "tool_use": "toolUse", "max_tokens": "length"}.get(finish)
                                if stop is None:
                                    raise ProviderOutcomeUnknown()
                                result = {"role": "assistant", "content": content,
                                          "stopReason": stop, "_anthropic_content": native}
                                break
        except (httpx.ConnectError, httpx.ConnectTimeout) as error:
            raise ProviderError(
                "无法连接当前 API 地址", code="network_unavailable",
            ) from error
        except (
            httpx.TimeoutException, httpx.TransportError, ValueError, KeyError, TypeError,
        ) as error:
            raise ProviderOutcomeUnknown() from error
        if self.protocol == "chat_completions":
            stop = {"stop": "stop", "tool_calls": "toolUse", "length": "length"}.get(finish)
            if stop is None or (calls and stop != "toolUse"):
                raise ProviderOutcomeUnknown()
            content = ([{"type": "text", "text": "".join(chunks)}] if chunks else [])
            content += [_tool(c["id"], c["name"], c["args"]) for _, c in sorted(calls.items())]
            result = {"role": "assistant", "stopReason": stop, "content": content}
        if result is None:
            raise ProviderOutcomeUnknown()
        final_text = _text(result)
        streamed = "".join(chunks)
        if not final_text.startswith(streamed):
            raise ProviderOutcomeUnknown()
        if len(final_text) > len(streamed):
            emit(final_text[len(streamed):])
        return result
