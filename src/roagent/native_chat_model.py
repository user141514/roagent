"""Stateless model SDK transport; RoAgent, not an external CLI, owns execution."""
from __future__ import annotations

import json
import os
import queue
import shutil
import subprocess
import threading
import time
from collections.abc import Callable
from contextlib import suppress
from pathlib import Path
from typing import Any
from uuid import uuid4

from .chat_providers import ProviderCancelled, ProviderError, ProviderOutcomeUnknown


class ModelUnavailable(ProviderError):
    def __init__(self):
        super().__init__("本机模型 SDK 未就绪", code="provider_unavailable")


def sdk_location() -> Path | None:
    candidates = []
    if os.environ.get("ROAGENT_MODEL_SDK_ROOT"):
        candidates.append(Path(os.environ["ROAGENT_MODEL_SDK_ROOT"]))
    if os.environ.get("APPDATA"):
        candidates.append(
            Path(os.environ["APPDATA"]) / "npm/node_modules/@oh-my-pi/pi-coding-agent"
        )
    candidates.extend([
        Path.home() / ".local/lib/node_modules/@oh-my-pi/pi-coding-agent",
        Path("/usr/local/lib/node_modules/@oh-my-pi/pi-coding-agent"),
    ])
    return next((p.resolve() for p in candidates if (p / "src/sdk.ts").is_file()), None)


def decode_model_frame(line: str) -> dict[str, Any] | None:
    try:
        data = json.loads(line)
    except ValueError:
        return None
    return data if isinstance(data, dict) and data.get("roagent_model") == 1 else None


class ModelSDK:
    def __init__(self, cancel: threading.Event | None = None):
        root = sdk_location()
        bun = shutil.which("bun") or str(Path.home() / ".bun/bin/bun.exe")
        if root is None or not Path(bun).is_file():
            raise ModelUnavailable()
        self.root, self.bun = root, bun
        self.cancel = cancel or threading.Event()
        self._lock = threading.Lock()
        self._process: subprocess.Popen[str] | None = None

    def close(self) -> None:
        with self._lock:
            process = self._process
        if process is not None and process.poll() is None:
            with suppress(OSError):
                process.terminate()
            try:
                process.wait(timeout=3)
            except subprocess.TimeoutExpired:
                with suppress(OSError):
                    process.kill()
                with suppress(subprocess.TimeoutExpired):
                    process.wait(timeout=3)

    def _request(self, payload: dict[str, Any], on_delta: Callable[[str], None],
                 *, timeout: float, workspace: str) -> dict[str, Any]:
        if self.cancel.is_set():
            raise ProviderCancelled()
        args = [self.bun, str(Path(__file__).with_name("model_sdk_worker.ts")), str(self.root)]
        process = subprocess.Popen(
            args, cwd=workspace, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL, text=True, encoding="utf8", errors="replace",
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
        )
        with self._lock:
            self._process = process
        frames: queue.Queue[dict[str, Any]] = queue.Queue(maxsize=1024)
        finished = threading.Event()
        aborted = threading.Event()

        def read() -> None:
            try:
                assert process.stdout is not None
                for line in process.stdout:
                    if len(line) > 3_000_000:
                        break
                    data = decode_model_frame(line)
                    if data is None:
                        continue
                    while not aborted.is_set():
                        try:
                            frames.put(data, timeout=.1)
                            break
                        except queue.Full:
                            continue
            finally:
                finished.set()

        reader = threading.Thread(target=read, daemon=True, name="RoAgentModelSDK")
        reader.start()
        try:
            assert process.stdin is not None
            process.stdin.write(json.dumps(payload, ensure_ascii=False) + "\n")
            process.stdin.flush()
            until = time.monotonic() + timeout
            while time.monotonic() < until:
                if self.cancel.is_set():
                    raise ProviderCancelled()
                try:
                    frame = frames.get(timeout=.1)
                except queue.Empty:
                    if finished.is_set():
                        raise ProviderOutcomeUnknown() from None
                    continue
                kind = frame.get("type")
                if kind == "delta" and isinstance(frame.get("delta"), str):
                    on_delta(frame["delta"])
                elif kind in {"result", "catalog"}:
                    return frame
                elif kind == "error":
                    code = frame.get("code")
                    if code not in {"authentication_failed", "rate_limited", "network_unavailable"}:
                        code = "provider_unavailable"
                    phase = (
                        frame.get("phase")
                        if frame.get("phase") in {"bootstrap", "auth", "stream"} else "unknown"
                    )
                    category = frame.get("category") if frame.get("category") in {
                        "authorization", "request_contract", "transport", "sdk_contract",
                        "unclassified",
                    } else "unknown"
                    status = frame.get("status") if isinstance(frame.get("status"), int) else "none"
                    raise ProviderError(
                        f"模型 SDK 请求未成功 ({code}/{phase}/{category}/{status})", code=code,
                    )
            raise ProviderOutcomeUnknown()
        finally:
            aborted.set()
            self.close()
            with self._lock:
                self._process = None
            reader.join(timeout=.5)
            for pipe in (process.stdin, process.stdout):
                if pipe:
                    with suppress(OSError):
                        pipe.close()

    def catalog(self, workspace: str) -> dict[str, Any]:
        frame = self._request({"op": "catalog"}, lambda _: None, timeout=35, workspace=workspace)
        return {"available": True, "sdk_version": frame.get("sdkVersion"),
                "models": frame.get("models", []), "transport": "native_model_sdk"}

    def generate(self, *, workspace: str, model: str, system: str,
                 messages: list[dict[str, Any]], tools: list[dict[str, Any]],
                 on_delta: Callable[[str], None], session_id: str | None = None) -> dict[str, Any]:
        provider, separator, name = model.partition("/")
        if not separator or not provider or not name:
            raise ModelUnavailable()
        frame = self._request({
            "op": "generate", "provider": provider, "model": name,
            "system": system, "messages": messages, "tools": tools,
            "session_id": session_id or "roagent-" + uuid4().hex,
        }, on_delta, timeout=180, workspace=workspace)
        message = frame.get("message")
        if (not isinstance(message, dict) or message.get("role") != "assistant"
                or not isinstance(message.get("content"), list)
                or message.get("stopReason") not in {"stop", "toolUse", "length"}):
            raise ProviderOutcomeUnknown()
        return message
