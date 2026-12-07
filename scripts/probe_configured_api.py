"""One authorized, bounded OpenAI API connectivity check.

Reads the Key from RoAgent's Windows credential owner without printing,
copying to env, or touching saved Chat conversations. Does not follow redirects.
No model inference unless invoked with --one-short-inference. Even in that mode,
at most ONE short, text-only turn is sent. No tools or retries.
"""
from __future__ import annotations

import argparse
import asyncio
import time
from urllib.parse import urlsplit

import httpx

from roagent.api_chat_model import ApiChatModel, check_api_connection, model_api_proxy
from roagent.chat_credentials import ChatCredentials
from roagent.chat_providers import ProviderCancelled, ProviderError, ProviderOutcomeUnknown


async def authorized_model_catalog(settings: dict, key: str) -> set[str] | None:
    base = str(settings["base_url"])
    proxy = model_api_proxy(base)
    print("ROAGENT_API_KEY_PRESENT", bool(key), flush=True)
    print("ROAGENT_API_PROTOCOL", settings["api_protocol"], flush=True)
    print("WINDOWS_PROXY_USED", bool(proxy), flush=True)
    started = time.monotonic()
    async with httpx.AsyncClient(
        proxy=proxy, timeout=httpx.Timeout(14), follow_redirects=False,
    ) as client:
        try:
            response = await client.get(
                base + "/models", headers={"Authorization": "Bearer " + key},
            )
        except httpx.HTTPError as error:
            print("AUTHENTICATED_MODELS_NETWORK_ERROR", type(error).__name__, flush=True)
            return None
    print("AUTHENTICATED_MODELS_HTTP", response.status_code, flush=True)
    print("REQUEST_SECONDS", round(time.monotonic() - started, 2), flush=True)
    if response.status_code != 200:
        return None
    try:
        data = response.json()
        model_ids = {
            entry.get("id") for entry in data.get("data", [])
            if isinstance(entry, dict) and isinstance(entry.get("id"), str)
        }
    except (ValueError, AttributeError):
        print("MODEL_CATALOG_PARSE_FAILED", flush=True)
        return None
    match = settings["model"] in model_ids
    print("CONFIGURED_MODEL_IN_CATALOG", match, flush=True)
    print("RETURNED_MODEL_COUNT", len(model_ids), flush=True)
    if not match:
        print("MODEL_CATALOG_SUGGESTIONS", sorted(
            value for value in model_ids if value.startswith(("gpt-6", "gpt-5.6", "gpt-5.5"))
        )[:12], flush=True)
    return model_ids


def one_short_inference(settings: dict, key: str) -> None:
    provider = ApiChatModel(settings=settings, api_key=key, timeout=65)
    chunks: list[int] = []
    started = time.monotonic()
    try:
        result = provider.generate(
            workspace=".", model="api/" + str(settings["model"]),
            system="Connection check. Respond with exactly one short word: OK.",
            messages=[{"role": "user", "content": "Ping. Reply OK only."}],
            tools=[], on_delta=lambda value: chunks.append(len(value)),
        )
        content = result.get("content")
        print("MODEL_INFERENCE_TERMINAL", result.get("stopReason"), flush=True)
        print("MODEL_OUTPUT_BLOCKS", len(content) if isinstance(content, list) else 0, flush=True)
        print("MODEL_STREAM_CHARACTERS", sum(chunks), flush=True)
    except ProviderCancelled:
        print("MODEL_INFERENCE_TERMINAL", "cancelled", flush=True)
    except ProviderOutcomeUnknown:
        print("MODEL_INFERENCE_TERMINAL", "unknown", flush=True)
    except ProviderError as error:
        print("MODEL_INFERENCE_TERMINAL", "failed", flush=True)
        print("MODEL_FAILURE_CODE", error.code, flush=True)
        # The connector contains a sanitized status code, never upstream text.
        message = str(error)
        if message.startswith("API 请求未成功"):
            print("MODEL_FAILURE_HTTP_STATUS", message, flush=True)
    finally:
        provider.close()
    print("INFERENCE_SECONDS", round(time.monotonic() - started, 2), flush=True)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--one-short-inference", action="store_true")
    parser.add_argument("--model-override", default="")
    parser.add_argument("--connection-check", action="store_true")
    args = parser.parse_args()
    settings, key = ChatCredentials().api_snapshot()
    if not key:
        print("API_KEY_MISSING_IN_ROAGENT", flush=True)
        return
    route = urlsplit(str(settings["base_url"]))
    if route.scheme != "https" or route.hostname != "api.openai.com" or route.path != "/v1":
        print("OFFICIAL_ROUTE_MISMATCH_ABORTED", flush=True)
        return
    if args.connection_check:
        status = check_api_connection(settings=settings, api_key=key)
        print("NEW_BACKEND_AUTHENTICATED_CHECK", {
            "status": status["status"],
            "key_accepted": status["key_accepted"],
            "model_listed": status["model_listed"],
        }, flush=True)
        return
    available = asyncio.run(authorized_model_catalog(settings, key))
    if args.one_short_inference:
        candidate = args.model_override or str(settings["model"])
        if available is None or candidate not in available:
            print("INFERENCE_BLOCKED_UNAVAILABLE_MODEL", flush=True)
            return
        actual_settings = {**settings, "model": candidate}
        print("TEST_INFERENCE_MODEL", candidate, flush=True)
        one_short_inference(actual_settings, key)


if __name__ == "__main__":
    main()
