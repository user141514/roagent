"""No-key, no-cost OpenAI HTTP method probes through RoAgent's selected proxy."""
from __future__ import annotations

import asyncio
import time

import httpx

from roagent.api_chat_model import model_api_proxy


async def main() -> None:
    base = "https://api.openai.com/v1"
    proxy = model_api_proxy(base)
    print("OS_PROXY_DISCOVERED", bool(proxy), flush=True)
    for method, suffix in [("GET", "/models"), ("POST", "/responses")]:
        started = time.monotonic()
        try:
            async with httpx.AsyncClient(
                proxy=proxy, timeout=httpx.Timeout(connect=20, read=15, write=10, pool=10),
                follow_redirects=False,
            ) as client:
                payload = (
                    {"model": "gpt-5.6-terra", "input": "Ping", "stream": True}
                    if method == "POST" else None
                )
                response = await client.request(method, base + suffix, json=payload)
            print(method, "NO_KEY_HTTP", response.status_code, flush=True)
        except httpx.HTTPError as error:
            print(method, "NO_KEY_ERROR_TYPE", type(error).__name__, flush=True)
        print(method, "SECONDS", round(time.monotonic() - started, 2), flush=True)


if __name__ == "__main__":
    asyncio.run(main())
