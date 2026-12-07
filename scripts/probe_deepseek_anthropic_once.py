"""One explicit real DeepSeek inference against the locally SAVED Key.

Zero retry, zero tools, zero changes to saved credentials, Chat sessions or UI.
Only known DeepSeek Anthropic route. Never print bearer key, raw upstream body,
user history, proxy credentials or private model content.
"""
from __future__ import annotations

import time
from urllib.parse import urlsplit

from roagent.api_chat_model import ApiChatModel
from roagent.chat_credentials import ChatCredentials
from roagent.chat_providers import ProviderCancelled, ProviderError, ProviderOutcomeUnknown


def main() -> None:
    settings, key = ChatCredentials().api_snapshot()
    route = urlsplit(str(settings["base_url"]))
    if (
        not key
        or route.scheme != "https"
        or route.hostname != "api.deepseek.com"
        or route.path.rstrip("/") != "/anthropic"
        or settings["model"] != "deepseek-v4-flash"
    ):
        print("ABORT_CONFIGURATION_CHANGED_OR_MISSING", flush=True)
        return
    # Never alter the credential store or existing user-owned conversation.
    fixed = dict(settings)
    fixed["api_protocol"] = "anthropic_messages"
    stream_bytes = []
    started = time.monotonic()
    transport = ApiChatModel(settings=fixed, api_key=key, timeout=80)
    try:
        result = transport.generate(
            workspace=".", model="api/deepseek-v4-flash",
            system="Return exactly the word READY with no other text.",
            messages=[{"role": "user", "content": "Say READY."}],
            tools=[], on_delta=lambda text: stream_bytes.append(len(text)),
        )
        output = "".join(
            str(piece.get("text", ""))
            for piece in result.get("content", [])
            if piece.get("type") == "text"
        )
        print("REAL_MODEL_TERMINAL", result.get("stopReason"), flush=True)
        print("REAL_MODEL_OUTPUT_CHARS", len(output), flush=True)
        print("STREAMED_CHARS", sum(stream_bytes), flush=True)
        print("EXPECTED_REPLY_MATCH", output.strip() == "READY", flush=True)
    except ProviderCancelled:
        print("REAL_MODEL_TERMINAL cancelled", flush=True)
    except ProviderOutcomeUnknown:
        print("REAL_MODEL_TERMINAL unknown", flush=True)
    except ProviderError as error:
        print("REAL_MODEL_TERMINAL failed", flush=True)
        print("SAFE_FAILURE_CODE", error.code, flush=True)
        message = str(error)
        if message.startswith("API 请求未成功"):
            print("SAFE_HTTP_STATUS", message, flush=True)
    finally:
        transport.close()
    print("ELAPSED_SECONDS", round(time.monotonic() - started, 2), flush=True)


if __name__ == "__main__":
    main()
