"""Read-only, credential-free Windows proxy diagnostic for the API transport.

No API Key, no model inference, no Chat/Task mutations, no retries.
Never print proxy credentials, proxy hostname (unless loopback), or response body.
"""
from __future__ import annotations

import asyncio
import time
from urllib.parse import urlsplit
from urllib.request import getproxies

import httpx


async def main() -> None:
    choices = getproxies()
    print("STDLIB_PROXY_SCHEMES", sorted(key for key in choices if key in {"http", "https"}))
    selected = choices.get("https")
    if not selected:
        import winreg
        location = r"Software\Microsoft\Windows\CurrentVersion\Internet Settings"
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, location) as key:
            enabled = winreg.QueryValueEx(key, "ProxyEnable")[0]
            raw = winreg.QueryValueEx(key, "ProxyServer")[0]
        print("WININET_ENABLED", bool(enabled))
        if enabled and isinstance(raw, str):
            if "=" in raw:
                pieces = dict(part.split("=", 1) for part in raw.split(";") if "=" in part)
                selected = pieces.get("https")
            else:
                selected = raw
        if selected and "://" not in selected:
            selected = "http://" + selected
    if not selected:
        print("HTTPS_PROXY_NOT_DISCOVERED")
        return
    uri = urlsplit(selected)
    loopback = uri.hostname in {"localhost", "127.0.0.1", "::1"}
    print("HTTPS_PROXY_LOCAL", loopback, "SCHEME", uri.scheme, "PORT", uri.port)
    if uri.username or uri.password:
        print("HTTPS_PROXY_HAS_CREDENTIALS", True)
    started = time.monotonic()
    try:
        async with httpx.AsyncClient(
            proxy=selected, timeout=httpx.Timeout(15),
            follow_redirects=False,
        ) as client:
            response = await client.get("https://api.openai.com/v1/models")
        print("NO_KEY_OFFICIAL_HTTP_STATUS", response.status_code)
    except (httpx.HTTPError, ValueError) as error:
        print("NO_KEY_OFFICIAL_EXCEPTION", type(error).__name__)
    print("ELAPSED_SECONDS", round(time.monotonic() - started, 2))


if __name__ == "__main__":
    asyncio.run(main())
