"""Only owned Codex children inherit the user-selected Windows loopback proxy."""
from __future__ import annotations

from roagent import codex_network


def test_proxy_parser_prefers_https_loopback_and_rejects_unsafe_endpoints():
    assert codex_network._parse_loopback_proxy("127.0.0.1:7897") == (
        "http://127.0.0.1:7897"
    )
    assert codex_network._parse_loopback_proxy(
        "http=127.0.0.1:7000;https=localhost:7897"
    ) == "http://localhost:7897"
    for value in (
        "evil.example:7897", "user:pass@127.0.0.1:7897",
        "http://127.0.0.1:7897", "127.0.0.1:0", "127.0.0.1:99999",
        "https=evil.example:443;http=127.0.0.1:7897",
        "socks=localhost:1080",
    ):
        # An explicitly configured non-loopback HTTPS proxy must not silently
        # fall back to a different HTTP proxy.
        assert codex_network._parse_loopback_proxy(value) is None


def test_codex_child_uses_proxy_without_mutating_parent_env(monkeypatch):
    source = {"PATH": "test-path", "APPDATA": "test"}
    before = source.copy()
    env = codex_network.codex_child_environment(
        source, proxy="http://127.0.0.1:7897",
    )
    assert env["HTTPS_PROXY"] == "http://127.0.0.1:7897"
    assert env["HTTP_PROXY"] == "http://127.0.0.1:7897"
    assert "localhost" in env["NO_PROXY"]
    assert source == before
    assert set(env) - set(source) == {"HTTPS_PROXY", "HTTP_PROXY", "NO_PROXY"}


def test_explicit_codex_proxy_always_has_precedence():
    initial = {"https_proxy": "http://localhost:18200", "OTHER": "value"}
    env = codex_network.codex_child_environment(
        initial, proxy="http://127.0.0.1:7897",
    )
    assert env == initial
    result = codex_network.codex_child_environment({"ALL_PROXY":"socks5://localhost:1080"})
    assert "HTTPS_PROXY" not in result


def test_invalid_proxy_and_direct_only_leave_child_environment_unchanged():
    assert codex_network.codex_child_environment(
        {"X": "y"}, proxy="http://outside.example:7897",
    ) == {"X": "y"}
    assert codex_network.codex_child_environment(
        {"X": "y"}, proxy="http://127.0.0.1:70000",
    ) == {"X": "y"}
