"""Per-user Chat settings and secret storage for a redistributable RoAgent.

OpenAI API keys never enter Git, SQLite chat history, browser localStorage,
GET responses, or logs. Windows persists encrypted DPAPI bytes under APPDATA.
On other platforms, only OPENAI_API_KEY environment storage is supported until
an OS credential-store backend is added.
"""
from __future__ import annotations

import ctypes
import json
import os
import re
import threading
from contextlib import suppress
from ctypes import wintypes
from functools import wraps
from pathlib import Path
from urllib.parse import urlsplit
from uuid import uuid4

MODEL_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:/-]{0,95}$")
DEFAULT_API_BASE_URL = "https://api.openai.com/v1"
SUPPORTED_PROTOCOLS = frozenset(("responses", "chat_completions", "anthropic_messages"))
_API_STORE_LOCK = threading.RLock()


def _serialized_api_settings(function):
    @wraps(function)
    def guarded(*args, **kwargs):
        with _API_STORE_LOCK:
            return function(*args, **kwargs)
    return guarded


class CredentialError(ValueError):
    pass


def validate_api_base_url(value: str) -> str:
    """Validate an explicit API route, never an arbitrary browser URL.

    Remote HTTP is rejected to prevent bearer-token disclosure. Local HTTP is
    explicitly supported for self-hosted inference on the same machine.
    """
    if not isinstance(value, str) or not 9 <= len(value) <= 512:
        raise CredentialError("API Base URL 长度无效")
    candidate = value.strip().rstrip("/")
    if any(ch.isspace() or ord(ch) < 32 for ch in candidate):
        raise CredentialError("API Base URL 不能包含空白或控制字符")
    try:
        uri = urlsplit(candidate)
        host = uri.hostname
        port = uri.port
    except ValueError as error:
        raise CredentialError("API Base URL 格式无效") from error
    if (
        uri.scheme not in ("https", "http")
        or not host or port == 0
        or uri.username is not None or uri.password is not None
        or uri.query or uri.fragment or "\\" in candidate
        or any(part in (".", "..") for part in uri.path.split("/"))
        or "%" in uri.netloc
    ):
        raise CredentialError("API Base URL 必须是无凭据、无查询参数的服务根地址")
    if uri.scheme == "http" and host.lower() not in ("localhost", "127.0.0.1", "::1"):
        raise CredentialError("非本机 API 路由必须使用 HTTPS，以保护 API Key")
    if uri.path.endswith(("/responses", "/chat/completions", "/v1/messages")):
        raise CredentialError("请输入 /v1 等 API 根地址，不要包含具体接口路径")
    return candidate


def suggested_protocol_for_route(base_url: str) -> str | None:
    """Known provider routing hints, not general compatibility inference."""
    uri = urlsplit(validate_api_base_url(base_url))
    host = (uri.hostname or "").lower()
    path = uri.path.rstrip("/")
    if host == "api.deepseek.com" and path in ("/anthropic", "/anthropic/v1"):
        return "anthropic_messages"
    if host == "api.deepseek.com" and path in ("", "/v1"):
        return "responses"
    return None


def validate_api_route_protocol(base_url: str, protocol: str) -> None:
    """Reject a known impossible URL/protocol pair BEFORE credentials or HTTP."""
    uri = urlsplit(validate_api_base_url(base_url))
    path = uri.path.rstrip("/")
    host = (uri.hostname or "").lower()
    if host == "api.openai.com" and protocol == "anthropic_messages":
        raise CredentialError(
            "OpenAI 官方 /v1 地址不支持 Anthropic Messages；"
            "请选择 Responses 或 Chat Completions"
        )
    if host == "api.deepseek.com":
        if path in ("/anthropic", "/anthropic/v1") and protocol != "anthropic_messages":
            raise CredentialError(
                "DeepSeek /anthropic 地址必须选择 Anthropic Messages 协议；"
                "Responses API 请使用 https://api.deepseek.com"
            )
        if path in ("", "/v1") and protocol == "anthropic_messages":
            raise CredentialError(
                "DeepSeek Anthropic Messages 必须使用 "
                "https://api.deepseek.com/anthropic 地址"
            )


def _protect(raw: bytes) -> bytes:
    if os.name != "nt":
        raise CredentialError("本平台请通过 OPENAI_API_KEY 环境变量配置密钥")
    # User-scoped DPAPI: encrypted ciphertext is unusable by another Windows user.
    class Blob(ctypes.Structure):
        _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_byte))]

    crypt32 = ctypes.WinDLL("crypt32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    buffer = ctypes.create_string_buffer(raw)
    source = Blob(len(raw), ctypes.cast(buffer, ctypes.POINTER(ctypes.c_byte)))
    output = Blob()
    crypt32.CryptProtectData.argtypes = [
        ctypes.POINTER(Blob), wintypes.LPCWSTR, ctypes.c_void_p,
        ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(Blob),
    ]
    crypt32.CryptProtectData.restype = wintypes.BOOL
    kernel32.LocalFree.argtypes = [ctypes.c_void_p]
    kernel32.LocalFree.restype = ctypes.c_void_p
    ok = crypt32.CryptProtectData(ctypes.byref(source), "RoAgent Chat API key",
                                  None, None, None, 1, ctypes.byref(output))
    try:
        if not ok:
            raise CredentialError("Windows 加密存储失败")
        return ctypes.string_at(output.pbData, output.cbData)
    finally:
        ctypes.memset(buffer, 0, len(buffer))
        if output.pbData:
            ctypes.memset(output.pbData, 0, output.cbData)
            kernel32.LocalFree(output.pbData)


def _unprotect(cipher: bytes) -> bytes:
    if os.name != "nt":
        raise CredentialError("当前平台不支持读取 Windows DPAPI 密钥")
    class Blob(ctypes.Structure):
        _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_byte))]

    crypt32 = ctypes.WinDLL("crypt32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    buffer = ctypes.create_string_buffer(cipher)
    source = Blob(len(cipher), ctypes.cast(buffer, ctypes.POINTER(ctypes.c_byte)))
    result = Blob()
    crypt32.CryptUnprotectData.argtypes = [
        ctypes.POINTER(Blob), ctypes.c_void_p, ctypes.c_void_p,
        ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(Blob),
    ]
    crypt32.CryptUnprotectData.restype = wintypes.BOOL
    kernel32.LocalFree.argtypes = [ctypes.c_void_p]
    kernel32.LocalFree.restype = ctypes.c_void_p
    if not crypt32.CryptUnprotectData(ctypes.byref(source), None, None,
                                       None, None, 1, ctypes.byref(result)):
        raise CredentialError("Windows 无法解密该账户保存的密钥")
    try:
        return ctypes.string_at(result.pbData, result.cbData)
    finally:
        if result.pbData:
            ctypes.memset(result.pbData, 0, result.cbData)
            kernel32.LocalFree(result.pbData)


class ChatCredentials:
    def __init__(self, state_dir: Path | None = None):
        if state_dir is None:
            override = os.getenv("ROAGENT_PRIVATE_STATE_DIR")
            if override:
                state_dir = Path(override)
            elif os.name == "nt":
                state_dir = Path(os.environ.get("APPDATA", str(Path.home()))) / "RoAgent"
            else:
                state_dir = Path.home() / ".config" / "roagent"
        self.root = Path(state_dir)
        self.key_file = self.root / "openai-key.dpapi"
        self.settings_file = self.root / "chat-settings.json"

    def _stored_settings(self) -> dict[str, object]:
        if self.settings_file.exists():
            try:
                payload = json.loads(self.settings_file.read_text("utf-8"))
                if isinstance(payload, dict):
                    return payload
            except (OSError, ValueError):
                pass
        return {}

    def get_settings(self) -> dict[str, str | bool]:
        # The old gpt-5.6 alias was absent from the real API model list.
        # A listed default still requires explicit inference verification.
        model = "gpt-5.5"
        base_url = DEFAULT_API_BASE_URL
        protocol = "responses"
        settings = self._stored_settings()
        candidate = settings.get("model")
        if isinstance(candidate, str) and MODEL_RE.fullmatch(candidate):
            model = candidate
        candidate = settings.get("base_url", os.getenv("OPENAI_BASE_URL", DEFAULT_API_BASE_URL))
        if isinstance(candidate, str):
            with suppress(CredentialError):
                base_url = validate_api_base_url(candidate)
        candidate = settings.get("api_protocol", "responses")
        if isinstance(candidate, str) and candidate in SUPPORTED_PROTOCOLS:
            protocol = candidate
        source = "none"
        # A saved key belongs to ONE API route; changing Base URL does not
        # forward an old provider's key to a new gateway. Legacy keys without
        # metadata are bound to the default official OpenAI route only.
        binding = settings.get("key_base_url", DEFAULT_API_BASE_URL)
        if (
            self.key_file.exists() and os.name == "nt"
            and isinstance(binding, str) and binding == base_url
        ):
            source = "windows_dpapi"
        elif os.getenv("OPENAI_API_KEY"):
            # Ambient credentials are never silently sent to a custom route.
            # Users can intentionally configure both OPENAI_BASE_URL and
            # OPENAI_API_KEY, as with the standard OpenAI CLI workflow.
            allowed_env_route = DEFAULT_API_BASE_URL
            env_url = os.getenv("OPENAI_BASE_URL")
            if env_url:
                with suppress(CredentialError):
                    allowed_env_route = validate_api_base_url(env_url)
            if base_url in (DEFAULT_API_BASE_URL, allowed_env_route):
                source = "environment"
        return {
            "api_key_configured": source != "none",
            "api_key_source": source,
            "api_key_persistence_supported": os.name == "nt",
            "model": model,
            "base_url": base_url,
            "api_protocol": protocol,
        }

    def api_key(self) -> str | None:
        source = self.get_settings()["api_key_source"]
        if source == "windows_dpapi":
            return _unprotect(self.key_file.read_bytes()).decode("utf-8")
        if source == "environment":
            env = os.getenv("OPENAI_API_KEY")
            return env.strip() if env else None
        return None

    @_serialized_api_settings
    def api_snapshot(self) -> tuple[dict[str, str | bool], str | None]:
        """One in-process snapshot; a concurrent settings edit cannot mix hosts/keys."""
        return dict(self.get_settings()), self.api_key()

    @_serialized_api_settings
    def update(
        self, *, model: str | None = None, api_key: str | None = None,
        clear_key: bool = False, base_url: str | None = None,
        api_protocol: str | None = None,
    ) -> dict[str, str | bool]:
        if model is not None and not MODEL_RE.fullmatch(model):
            raise CredentialError("模型名称格式无效")
        if api_protocol is not None and api_protocol not in SUPPORTED_PROTOCOLS:
            raise CredentialError("不支持的 API 协议")
        checked_url = validate_api_base_url(base_url) if base_url is not None else None
        if clear_key and api_key is not None:
            raise CredentialError("不能同时保存并清除 API Key")
        encrypted = None
        if api_key is not None:
            key = api_key.strip()
            if not (8 <= len(key) <= 512) or "\n" in key or "\r" in key:
                raise CredentialError("API Key 格式无效")
            encrypted = _protect(key.encode("utf-8"))
        if any(x is not None for x in (model, checked_url, api_protocol, encrypted)):
            existing = self.get_settings()
            stored = self._stored_settings()
            new_data = {
                "model": model if model is not None else existing["model"],
                "base_url": checked_url if checked_url is not None else existing["base_url"],
                "api_protocol": api_protocol if api_protocol is not None
                else existing["api_protocol"],
            }
            validate_api_route_protocol(
                str(new_data["base_url"]), str(new_data["api_protocol"]),
            )
            if encrypted is not None:
                # Explicit Key + Route submission authorizes binding to that
                # target. A route-only change keeps the original binding.
                new_data["key_base_url"] = new_data["base_url"]
            elif self.key_file.exists():
                new_data["key_base_url"] = stored.get(
                    "key_base_url", DEFAULT_API_BASE_URL,
                )
            self.root.mkdir(parents=True, exist_ok=True)
            self._atomic_write(
                self.settings_file,
                json.dumps(new_data, ensure_ascii=False).encode("utf-8"),
            )
        if encrypted is not None:
            self.root.mkdir(parents=True, exist_ok=True)
            self._atomic_write(self.key_file, encrypted)
        if clear_key:
            self.key_file.unlink(missing_ok=True)
        return self.get_settings()

    @staticmethod
    def _atomic_write(path: Path, content: bytes) -> None:
        temporary = path.with_name(path.name + "." + uuid4().hex + ".tmp")
        try:
            with temporary.open("xb") as handle:
                os.chmod(temporary, 0o600)
                handle.write(content)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temporary, path)
        finally:
            temporary.unlink(missing_ok=True)
