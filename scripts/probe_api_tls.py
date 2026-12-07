"""Unauthenticated OpenAI connection diagnosis. No API keys or prompt requests."""
from __future__ import annotations

import asyncio
import socket
import ssl
import urllib.error
import urllib.request

import httpx

HOST = "api.openai.com"
PROXY = "http://127.0.0.1:7897"

async def test_httpx() -> None:
    for label, verify in [
        ("CERTIFI", True),
        ("WINDOWS_SSL_CONTEXT", ssl.create_default_context()),
    ]:
        try:
            async with httpx.AsyncClient(
                proxy=PROXY, verify=verify, timeout=httpx.Timeout(9),
                follow_redirects=False,
            ) as client:
                response = await client.get("https://" + HOST + "/v1/models")
            print("HTTPX", label, "STATUS", response.status_code, flush=True)
        except (httpx.HTTPError, ValueError) as error:
            print("HTTPX", label, type(error).__name__, flush=True)

async def main() -> None:
    await test_httpx()
    opener = urllib.request.build_opener(
        urllib.request.ProxyHandler({"https": PROXY}),
    )
    try:
        with opener.open("https://" + HOST + "/v1/models", timeout=9) as response:
            print("URLLIB_STATUS", response.status, flush=True)
    except urllib.error.HTTPError as error:
        print("URLLIB_STATUS", error.code, flush=True)
    except (OSError, ValueError) as error:
        print("URLLIB_EXCEPTION", type(error).__name__, flush=True)
    try:
        conn = socket.create_connection(("127.0.0.1", 7897), timeout=8)
        conn.settimeout(8)
        conn.sendall(
            b"CONNECT api.openai.com:443 HTTP/1.1\r\n"
            b"Host: api.openai.com:443\r\n\r\n"
        )
        data = conn.recv(512)
        first = data.split(b"\r\n", 1)[0].decode("ascii", "replace")
        print("CONNECT_RESPONSE", first[:70], flush=True)
        if "200" in first:
            with ssl.create_default_context().wrap_socket(conn, server_hostname=HOST) as tls:
                print("SSL_VERSION", tls.version(), flush=True)
        else:
            conn.close()
    except (OSError, ValueError) as error:
        print("RAW_TLS_EXCEPTION", type(error).__name__, flush=True)

if __name__ == "__main__":
    asyncio.run(main())
