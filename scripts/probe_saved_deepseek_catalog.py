"""Single read-only owner-authenticated DeepSeek model catalog check.

Uses the already saved DPAPI Key. Never prints its value or the raw API body.
No inference, no Chat mutation, no automatic retries.
"""
from __future__ import annotations

from roagent.api_chat_model import check_api_connection
from roagent.chat_credentials import ChatCredentials


def main() -> None:
    settings, key = ChatCredentials().api_snapshot()
    if (
        not key or settings["base_url"] != "https://api.deepseek.com/anthropic"
        or settings["api_protocol"] != "anthropic_messages"
    ):
        print("ABORT_UNEXPECTED_CONFIG")
        return
    result = check_api_connection(settings=settings, api_key=key)
    print("SAVED_DEEPSEEK_STATUS", result["status"])
    print("KEY_ACCEPTED", result["key_accepted"])
    print("MODEL_LISTED", result["model_listed"])
    print("MODEL_CANDIDATE_COUNT", len(result["available_models"]))
    print("FLASH_REPLACEMENT_LISTED", "deepseek-flash" in result["available_models"])


if __name__ == "__main__":
    main()
