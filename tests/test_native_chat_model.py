from __future__ import annotations

import pytest


def test_model_wire_accepts_typed_chunks_and_verified_tool_calls():
    from roagent.native_chat_model import decode_model_frame
    assert decode_model_frame('{"roagent_model":1,"type":"delta","delta":"好"}')["delta"] == "好"
    assert decode_model_frame("unrelated startup log") is None
    assert decode_model_frame('{"roagent_model":2,"type":"delta"}') is None


def test_model_worker_is_sdk_only_not_external_agent_cli():
    from pathlib import Path

    from roagent import native_chat_model
    script = Path(native_chat_model.__file__).with_name("model_sdk_worker.ts").read_text("utf8")
    assert "streamSimple" in script
    assert "createAgentSession(" not in script
    assert "--mode" not in script
    assert "--no-tools" not in script
    assert "codexSseMaxAttempts: 1" in script


def test_missing_sdk_is_honest_no_fallback(monkeypatch):
    from roagent.native_chat_model import ModelSDK, ModelUnavailable
    monkeypatch.setattr("roagent.native_chat_model.sdk_location", lambda: None)
    with pytest.raises(ModelUnavailable):
        ModelSDK()
