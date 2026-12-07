"""Use an existing Windows loopback HTTP proxy for Codex subprocesses.

Codex's native Rust HTTP client does not reliably inherit Windows WinINET
proxy settings when launched from RoAgent. Passing only a validated local
proxy to its *owned child* avoids changing system/global Codex configuration.

Explicit HTTP(S)_PROXY or ALL_PROXY environment variables always win.
No credential files or proxy passwords are read or copied.
"""
from __future__ import annotations

import os
import re
from collections.abc import Mapping


def _parse_loopback_proxy(value: str) -> str | None:
    if not isinstance(value, str) or len(value) > 1024:
        return None
    candidates: dict[str, str] = {}
    for item in value.split(";"):
        item = item.strip()
        if not item:
            continue
        if "=" in item:
            kind, address = item.split("=", 1)
            if kind.lower() in {"http", "https"}:
                candidates[kind.lower()] = address.strip()
        else:
            candidates.setdefault("default", item)
    raw = candidates.get("https") or candidates.get("http") or candidates.get("default", "")
    match = re.fullmatch(r"(127\.0\.0\.1|localhost|\[::1\]):([0-9]{1,5})", raw, re.I)
    if not match:
        return None
    port = int(match.group(2))
    if not 1 <= port <= 65535:
        return None
    return "http://" + match.group(1).lower() + ":" + str(port)


def _wininet_proxy() -> str | None:
    if os.name != "nt":
        return None
    try:
        import winreg

        with winreg.OpenKey(
            winreg.HKEY_CURRENT_USER,
            r"Software\Microsoft\Windows\CurrentVersion\Internet Settings",
        ) as key:
            enabled, _ = winreg.QueryValueEx(key, "ProxyEnable")
            if enabled != 1:
                return None
            configured, _ = winreg.QueryValueEx(key, "ProxyServer")
            return _parse_loopback_proxy(configured)
    except (OSError, TypeError, ValueError):
        return None


def codex_child_environment(
    environ: Mapping[str, str] | None = None,
    *,
    proxy: str | None = None,
) -> dict[str, str]:
    """Build the environment of an owned Codex child, never mutate os.environ."""
    result = dict(os.environ if environ is None else environ)
    if any(key.lower() in {"https_proxy", "http_proxy", "all_proxy"} for key in result):
        return result
    selected = _wininet_proxy() if proxy is None else _parse_loopback_proxy(
        proxy.removeprefix("http://")
    )
    if not selected:
        return result
    result["HTTPS_PROXY"] = selected
    result["HTTP_PROXY"] = selected
    if not any(key.lower() == "no_proxy" for key in result):
        result["NO_PROXY"] = "localhost,127.0.0.1,::1"
    return result
