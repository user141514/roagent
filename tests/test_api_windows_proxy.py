"""Windows HTTPS proxy discovery for model API, no Key exposure or fallback."""
from __future__ import annotations

import pytest

from roagent import api_chat_model


@pytest.mark.parametrize("setting,expected", [
    ("127.0.0.1:7897", "http://127.0.0.1:7897"),
    ("http=127.0.0.1:7890;https=127.0.0.1:7897",
     "http://127.0.0.1:7897"),
    ("https=http://127.0.0.1:7897;http=127.0.0.1:7890",
     "http://127.0.0.1:7897"),
    ("http=127.0.0.1:7890", None),
    ("", None),
])
def test_wininet_https_proxy_selection(setting, expected):
    assert api_chat_model.parse_wininet_https_proxy(setting) == expected


@pytest.mark.parametrize("setting", [
    "http://user:password@127.0.0.1:7897",
    "http://127.0.0.1:7897/secret",
    "http://127.0.0.1:7897?token=foo",
    "file:///C:/private",
    "https=http://user:pass@127.0.0.1:7897",
    "socks=127.0.0.1:7891",
])
def test_unsafe_proxy_form_is_never_used(setting):
    from roagent.chat_providers import ProviderError
    with pytest.raises(ProviderError):
        api_chat_model.parse_wininet_https_proxy(setting)


def test_api_httpx_uses_wininet_proxy_when_env_does_not_configure_proxy(
    monkeypatch,
):
    monkeypatch.setattr(
        api_chat_model, "windows_https_proxy",
        lambda: "http://127.0.0.1:7897",
    )
    for key in [
        "HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "http_proxy",
        "https_proxy", "all_proxy", "NO_PROXY", "no_proxy",
    ]:
        monkeypatch.delenv(key, raising=False)
    # A read-only HTTPX client must choose the Windows proxy for HTTPS.
    assert api_chat_model.model_api_proxy("https://api.openai.com/v1") == (
        "http://127.0.0.1:7897"
    )


def test_environment_proxy_wins_and_local_api_never_uses_system_proxy(monkeypatch):
    monkeypatch.setattr(
        api_chat_model, "windows_https_proxy",
        lambda: "http://127.0.0.1:7897",
    )
    monkeypatch.setenv("HTTPS_PROXY", "http://localhost:8989")
    assert api_chat_model.model_api_proxy("https://api.openai.com/v1") is None
    monkeypatch.delenv("HTTPS_PROXY", raising=False)
    assert api_chat_model.model_api_proxy("http://127.0.0.1:8123/v1") is None
    assert api_chat_model.model_api_proxy("http://localhost:8123/v1") is None


def test_model_transport_discovery_preserves_mock_injection_and_no_retransmit(
    monkeypatch,
):
    from roagent.api_chat_model import ApiChatModel
    monkeypatch.setattr(
        api_chat_model, "windows_https_proxy",
        lambda: "http://127.0.0.1:7897",
    )
    monkeypatch.delenv("HTTPS_PROXY", raising=False)
    settings = {
        "base_url": "https://api.openai.com/v1",
        "model": "test-model",
        "api_protocol": "responses",
    }
    model = ApiChatModel(settings=settings, api_key="not-a-real-key", transport="fake")
    assert model._proxy() is None
    direct = ApiChatModel(settings=settings, api_key="not-a-real-key")
    assert direct._proxy() == "http://127.0.0.1:7897"
