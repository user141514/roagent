"""No-inference API settings probe; exact key owner and loopback guard."""
from __future__ import annotations

import json

import httpx
import pytest


@pytest.fixture
def settings():
    return {
        "api_protocol": "responses",
        "base_url": "https://api.openai.com/v1",
        "model": "gpt-5.6",
    }


def test_auth_check_is_get_only_and_exposes_only_model_availability(settings):
    from roagent.api_chat_model import check_api_connection

    calls = []
    def handler(request):
        calls.append(request)
        assert request.method == "GET"
        assert request.url.path == "/v1/models"
        assert request.headers["authorization"] == "Bearer hidden-test-key"
        return httpx.Response(200, json={"data": [
            {"id": "gpt-5.5"},
            {"id": "gpt-5.6-terra"},
            {"id": "gpt-6-luna"},
        ]})
    result = check_api_connection(
        settings=settings, api_key="hidden-test-key",
        transport=httpx.MockTransport(handler),
    )
    assert result["status"] == "model_not_listed"
    assert result["key_accepted"] is True
    assert result["model_listed"] is False
    assert "gpt-5.6-terra" in result["suggested_models"]
    assert "gpt-6-luna" in result["available_models"]
    assert all(x.startswith("gpt-") for x in result["available_models"])
    assert len(calls) == 1
    assert "hidden-test-key" not in json.dumps(result)


@pytest.mark.parametrize("status,expected", [
    (401, "authentication_failed"),
    (403, "authentication_failed"),
    (429, "rate_limited"),
    (500, "network_unavailable"),
    (302, "provider_unavailable"),
])
def test_api_probe_failures_do_not_retry_or_follow_redirects(settings, status, expected):
    from roagent.api_chat_model import check_api_connection

    calls = []
    def handler(request):
        calls.append(request)
        return httpx.Response(
            status, headers={"location": "https://attacker.example"},
            json={"error": {
                "code": "insufficient_quota" if status == 429 else "generic_error",
                "message": "hidden-test-key",
            }},
        )
    result = check_api_connection(
        settings=settings, api_key="hidden-test-key",
        transport=httpx.MockTransport(handler),
    )
    assert result["status"] == ("quota_exceeded" if status == 429 else expected)
    assert len(calls) == 1
    assert "hidden-test-key" not in json.dumps(result)


def test_model_catalog_filters_non_chat_and_invalid_ids(settings):
    from roagent.api_chat_model import check_api_connection

    def handler(_):
        return httpx.Response(200, json={"data": [
            {"id": "gpt-5.5"}, {"id": "gpt-5.6-terra"},
            {"id": "text-embedding-3-large"},
            {"id": "whisper-1"},
            {"id": "gpt-foo}injected"},
            {"id": "o3"},
            {"id": "gpt-6-luna"},
        ]})
    result = check_api_connection(
        settings=settings, api_key="fake", transport=httpx.MockTransport(handler),
    )
    assert result["available_models"] == [
        "gpt-5.5", "gpt-5.6-terra", "gpt-6-luna", "o3",
    ]


def test_missing_key_and_custom_route_do_not_create_requests(settings):
    from roagent.api_chat_model import check_api_connection

    def forbidden(_):
        raise AssertionError("Unexpected external request")
    transport = httpx.MockTransport(forbidden)
    missing = check_api_connection(settings=settings, api_key=None, transport=transport)
    assert missing["status"] == "not_configured"
    custom = {**settings, "base_url": "https://another.example/v1"}
    assert check_api_connection(
        settings=custom, api_key="hidden-test-key", transport=transport,
    )["status"] == "unsupported_route"


def test_deepseek_anthropic_connection_uses_official_models_path_without_inference():
    from roagent.api_chat_model import check_api_connection

    seen=[]
    def server(request):
        seen.append(request)
        assert str(request.url)=="https://api.deepseek.com/models"
        assert request.method=="GET"
        assert request.headers.get("authorization")=="Bearer sample-only-key"
        assert "x-api-key" not in request.headers
        return httpx.Response(200,json={"object":"list","data":[
            {"id":"deepseek-flash","name":"DeepSeek-V4.1-Flash"},
            {"id":"deepseek-v4-pro","name":"DeepSeek-V4-Pro"},
        ]})

    result=check_api_connection(
        settings={"base_url":"https://api.deepseek.com/anthropic",
                  "api_protocol":"anthropic_messages",
                  "model":"deepseek-v4-flash"},
        api_key="sample-only-key",transport=httpx.MockTransport(server))
    assert result["status"]=="connected"
    assert result["key_accepted"] and result["model_listed"]
    assert "deepseek-flash" in result["available_models"]
    assert "deepseek-v4-pro" in result["available_models"]
    assert len(seen)==1


def test_deepseek_protocol_mismatch_blocks_connection_check_before_network():
    from roagent.api_chat_model import check_api_connection

    seen=[]
    result=check_api_connection(
        settings={"base_url":"https://api.deepseek.com/anthropic",
                  "api_protocol":"responses",
                  "model":"deepseek-v4-flash"},
        api_key="sample-only-key",
        transport=httpx.MockTransport(lambda request:seen.append(request) or httpx.Response(200)))
    assert result["status"]=="protocol_mismatch"
    assert not seen


def test_api_probe_is_key_guarded_read_only(tmp_path, monkeypatch, settings):
    from fastapi.testclient import TestClient

    from roagent.api import create_app

    with TestClient(
        create_app(tmp_path / "runtime.sqlite3"),
        client=("127.0.0.1", 8025),
    ) as client:
        path = "/studio/chat/connection-check"
        assert client.get(path).status_code == 403
        token = client.get("/studio/terminal-access").json()["token"]
        headers = {"X-RoAgent-Terminal-Key": token}
        expected = {
            "status": "model_not_listed",
            "key_accepted": True,
            "model_listed": False,
            "suggested_models": ["gpt-5.6-terra"],
            "available_models": ["gpt-5.6-terra"],
        }
        creds = client.app.state.chat_credentials
        monkeypatch.setattr(creds, "api_snapshot", lambda: (settings, "hidden-test-key"))
        from roagent import api_chat_model
        calls = []
        def fake_probe(**kwargs):
            calls.append(kwargs["settings"]["model"])
            assert kwargs["api_key"] == "hidden-test-key"
            return expected
        monkeypatch.setattr(api_chat_model, "check_api_connection", fake_probe)
        before = client.get("/events").json()
        response = client.get(path, headers=headers)
        assert response.status_code == 200
        assert response.json() == expected
        assert calls == ["gpt-5.6"]
        assert client.get("/events").json() == before
        assert client.get(
            path, headers={**headers, "Origin": "http://attacker.example"},
        ).status_code == 403
