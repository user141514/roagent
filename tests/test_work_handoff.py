"""Chat -> Work handoff: proposal provenance, terminal ownership and review.

Uses synthetic terminal output and a disposable SQLite. No external shells,
model credentials, Runtime dispatches, or production state are changed.
"""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from roagent.api import create_app
from roagent.local_terminal import _canonical
from roagent.work_handoffs import WorkHandoffs


class FakeTerminal:
    def __init__(self, worktree, terminal_id="term_synthetic"):
        self.worktree = worktree
        self.terminal_id = terminal_id

    def snapshot(self):
        return {"running": True}

    def read(self, cursor, *, limit=200000):
        assert cursor == 0
        return {"output": "PowerShell, tests 311 passed, frontend build complete\n"}


def test_handoff_record_idempotence_and_sqlite_reopen(tmp_path):
    store = WorkHandoffs(tmp_path / "runtime-chat.sqlite3")
    created = store.create(worktree="C:/work", task_text="Run the full test suite",
                           request_id="stable-handoff-0001")
    same = store.create(worktree="C:/work", task_text="Run the full test suite",
                        request_id="stable-handoff-0001")
    assert created == same
    assert created["status"] == "prepared"
    assert store.get(created["id"]) == created
    assert WorkHandoffs(tmp_path / "runtime-chat.sqlite3").list("C:/work") == [created]


def test_handoff_api_requires_local_operator_and_real_worktree(tmp_path, monkeypatch):
    from roagent import local_terminal

    worktree = _canonical(str(tmp_path))
    monkeypatch.setenv("ROAGENT_PRIVATE_STATE_DIR", str(tmp_path / "private"))
    monkeypatch.setattr(local_terminal, "verified_worktree", lambda value: worktree)
    app = create_app(tmp_path / "runtime.sqlite3")
    with TestClient(app, client=("127.0.0.1", 8134)) as client:
        before = client.get("/events").json()
        payload = {
            "request_id": "handoff-api-00001", "worktree": worktree,
            "task_text": "Audit the implementation, run all tests, and record results.",
        }
        assert client.post("/studio/work/handoffs", json=payload).status_code == 403
        token = client.get("/studio/terminal-access").json()["token"]
        headers = {"X-RoAgent-Terminal-Key": token}
        denied = client.post("/studio/work/handoffs", json=payload, headers={
            **headers, "Origin": "https://untrusted.example",
        })
        assert denied.status_code == 403
        created = client.post("/studio/work/handoffs", headers=headers, json=payload)
        assert created.status_code == 200, created.text
        record = created.json()
        assert record["status"] == "prepared"
        assert record["terminal_id"] is None
        assert client.post("/studio/work/handoffs", headers=headers,
                           json=payload).json()["id"] == record["id"]
        changed = client.post("/studio/work/handoffs", headers=headers,
                              json={**payload, "task_text": "different"})
        assert changed.status_code == 409
        listing = client.get("/studio/work/handoffs", headers=headers,
                             params={"worktree": worktree}).json()
        assert [item["id"] for item in listing] == [record["id"]]
        path = "/studio/work/handoffs/" + record["id"]
        assert client.post(path + "/review", headers=headers, json={
            "terminal_id": "term_synthetic", "note": "Command output validated manually.",
        }).status_code == 409
        wrong = FakeTerminal(_canonical(str(tmp_path / "another")))
        client.app.state.terminal_manager.get = lambda identifier: wrong
        assert client.post(path + "/attach", headers=headers, json={
            "terminal_id": "term_synthetic",
        }).status_code == 409
        fake = FakeTerminal(worktree)
        client.app.state.terminal_manager.get = lambda identifier: fake
        attached = client.post(path + "/attach", headers=headers,
                               json={"terminal_id": "term_synthetic"})
        assert attached.status_code == 200
        assert attached.json()["status"] == "attached"
        assert client.post(path + "/attach", headers=headers, json={
            "terminal_id": "term_synthetic",
        }).json()["status"] == "attached"
        note = "Verified the tool output and test gates. No Runtime Task was changed."
        accepted = client.post(path + "/review", headers=headers,
                               json={"terminal_id": "term_synthetic", "note": note})
        assert accepted.status_code == 200, accepted.text
        reviewed = accepted.json()
        assert reviewed["status"] == "reviewed"
        assert reviewed["review_note"] == note
        assert len(reviewed["output_sha256"]) == 64
        # The persisted success must replay even after its PTY disappears.
        def lost_terminal(_terminal_id):
            raise local_terminal.TerminalError("终端已关闭")
        client.app.state.terminal_manager.get = lost_terminal
        replay = client.post(path + "/review", headers=headers,
                             json={"terminal_id": "term_synthetic", "note": note})
        assert replay.status_code == 200, replay.text
        assert replay.json() == reviewed
        assert client.post(
            path + "/review", headers=headers,
            json={
                "terminal_id": "term_synthetic",
                "note": "tamper attempt with a different review",
            },
        ).status_code == 409
        assert client.get("/events").json() == before
    reopened = WorkHandoffs(tmp_path / "runtime-chat.sqlite3")
    assert reopened.get(record["id"])["status"] == "reviewed"




def test_unreviewed_attached_terminal_is_requeued_after_runtime_restart(tmp_path):
    path = tmp_path / "runtime-chat.sqlite3"
    owner = WorkHandoffs(path)
    proposal = owner.create(
        worktree="C:/work", task_text="Verify a real complex task",
        request_id="recovery-handoff-001",
    )
    attached = owner.attach(
        proposal["id"], terminal_id="term_owner_1", worktree="C:/work",
    )
    assert attached["status"] == "attached"
    assert owner.reconcile_live_terminals({"term_owner_1"}) == 0

    # A new Python Runtime starts without any of the old PTY handles.
    recovered = WorkHandoffs(path)
    value = recovered.get(proposal["id"])
    assert value["status"] == "prepared"
    assert value["terminal_id"] is None
    assert value["previous_terminal_id"] == "term_owner_1"
    assert value["terminal_lost_at"]
    assert recovered.reconcile_live_terminals(set()) == 0

    restored = recovered.attach(
        proposal["id"], terminal_id="term_owner_2", worktree="C:/work",
    )
    assert restored["status"] == "attached"
    assert restored["terminal_id"] == "term_owner_2"
    assert restored["previous_terminal_id"] == "term_owner_1"
    note = "Verified the new terminal performed the required test gates."
    reviewed = recovered.review(
        proposal["id"], terminal_id="term_owner_2", note=note,
        output_sha256="a" * 64,
    )
    assert reviewed["status"] == "reviewed"
    after = WorkHandoffs(path).get(proposal["id"])
    assert after["status"] == "reviewed"
    assert after["terminal_id"] == "term_owner_2"
    assert after["review_note"] == note


def test_api_explicit_terminal_close_requeues_unreviewed_handoff(tmp_path, monkeypatch):
    from roagent import local_terminal

    worktree = _canonical(str(tmp_path))
    monkeypatch.setenv("ROAGENT_PRIVATE_STATE_DIR", str(tmp_path / "private"))
    monkeypatch.setattr(local_terminal, "verified_worktree", lambda _: worktree)

    class OwnedFakeManager:
        def __init__(self):
            self.terminals = {
                "term_first": FakeTerminal(worktree, "term_first"),
            }

        def get(self, terminal_id):
            if terminal_id not in self.terminals:
                raise local_terminal.TerminalError("终端不存在")
            return self.terminals[terminal_id]

        def list(self):
            return [
                {"terminal_id": key, "running": True, "worktree": worktree}
                for key in self.terminals
            ]

        def close(self, terminal_id):
            self.get(terminal_id)
            self.terminals.pop(terminal_id)

        def shutdown(self):
            self.terminals.clear()

    app = create_app(tmp_path / "runtime.sqlite3")
    with TestClient(app, client=("127.0.0.1", 8134)) as client:
        fake = OwnedFakeManager()
        client.app.state.terminal_manager = fake
        prior = client.get("/events").json()
        ticket = client.get("/studio/terminal-access").json()["token"]
        headers = {"X-RoAgent-Terminal-Key": ticket}
        source = client.post("/studio/work/handoffs", headers=headers, json={
            "request_id": "reconcile-close-001",
            "worktree": worktree,
            "task_text": "Complete multiple real checks with the owned PTY.",
        })
        assert source.status_code == 200
        identity = source.json()["id"]
        attach = client.post(f"/studio/work/handoffs/{identity}/attach",
                             headers=headers, json={"terminal_id": "term_first"})
        assert attach.status_code == 200
        assert attach.json()["status"] == "attached"

        close = client.delete("/studio/terminals/term_first", headers=headers)
        assert close.status_code == 204
        recovered = client.get("/studio/work/handoffs", headers=headers,
                               params={"worktree": worktree}).json()[0]
        assert recovered["status"] == "prepared"
        assert recovered["terminal_id"] is None
        assert recovered["previous_terminal_id"] == "term_first"
        assert recovered["terminal_lost_at"]
        assert client.get("/events").json() == prior

def test_handoff_source_conversation_must_match_worktree(tmp_path, monkeypatch):
    from roagent import local_terminal

    canonical = _canonical(str(tmp_path))
    alternate = _canonical(str(tmp_path / "another"))
    monkeypatch.setenv("ROAGENT_PRIVATE_STATE_DIR", str(tmp_path / "private"))
    monkeypatch.setattr(local_terminal, "verified_worktree", lambda p: (
        alternate if "another" in p else canonical
    ))
    app = create_app(tmp_path / "runtime.sqlite3")
    with TestClient(app, client=("127.0.0.1", 8134)) as client:
        token = client.get("/studio/terminal-access").json()["token"]
        headers = {"X-RoAgent-Terminal-Key": token}
        conv = client.post("/studio/chat/conversations", headers=headers,
                           json={"provider": "openai_api", "worktree": canonical})
        assert conv.status_code == 200
        wrong = client.post("/studio/work/handoffs", headers=headers, json={
            "request_id": "source-mismatch-001", "worktree": alternate,
            "task_text": "Do not cross worktrees",
            "source_conversation_id": conv.json()["id"],
        })
        assert wrong.status_code == 409
        assert client.get("/studio/work/handoffs", headers=headers,
                          params={"worktree": alternate}).json() == []


def test_source_turn_is_persisted_and_bound_to_one_chat_turn(tmp_path):
    from roagent.work_handoffs import HandoffError

    path = tmp_path / "runtime-chat.sqlite3"
    store = WorkHandoffs(path)
    data = {
        "worktree": "C:/work", "task_text": "Review the exact Chat result",
        "request_id": "stable-chat-turn-0001",
        "source_conversation_id": "conv_1234",
        "source_turn_id": "turn_5678",
    }
    first = store.create(**data)
    assert first["source_turn_id"] == "turn_5678"
    assert first == store.create(**data)
    assert WorkHandoffs(path).get(first["id"])["source_turn_id"] == "turn_5678"
    with pytest.raises(HandoffError):
        store.create(**{**data, "source_turn_id": "turn_other"})
    with pytest.raises(HandoffError):
        store.create(**{**data, "source_conversation_id": None})


def test_chat_to_work_api_rejects_forged_running_or_wrong_source_turn(tmp_path, monkeypatch):
    from roagent import local_terminal

    worktree = _canonical(str(tmp_path))
    monkeypatch.setenv("ROAGENT_PRIVATE_STATE_DIR", str(tmp_path / "private"))
    monkeypatch.setattr(local_terminal, "verified_worktree", lambda _: worktree)
    app = create_app(tmp_path / "runtime.sqlite3")
    with TestClient(app, client=("127.0.0.1", 8134)) as client:
        access = client.get("/studio/terminal-access").json()["token"]
        headers = {"X-RoAgent-Terminal-Key": access}
        version = client.get("/studio/chat/config", headers=headers).json()
        assert version["work_handoff_protocol_version"] == 1
        def mock_get(conversation):
            return {
                "conversation": {"id": conversation, "worktree": worktree},
                "turns": [
                    {"id": "turn_done", "status": "completed"},
                    {"id": "turn_active", "status": "running"},
                    {"id": "turn_cancelled", "status": "cancelled"},
                    {"id": "turn_failed", "status": "failed"},
                    {"id": "turn_unknown", "status": "unknown"},
                ],
            }
        monkeypatch.setattr(client.app.state.chat_runtime, "get", mock_get)
        payload = {
            "worktree": worktree, "request_id": "chat-result-0000123",
            "task_text": "Inspect the exact prior Chat result; no auto commands.",
            "source_conversation_id": "conv_real",
            "source_turn_id": "turn_done",
        }
        ok = client.post("/studio/work/handoffs", headers=headers, json=payload)
        assert ok.status_code == 200, ok.text
        assert ok.json()["source_turn_id"] == "turn_done"
        assert ok.json()["status"] == "prepared"
        assert ok.json()["terminal_id"] is None
        assert client.post("/studio/work/handoffs", headers=headers,
                           json=payload).json()["id"] == ok.json()["id"]
        bad = [
            {**payload, "request_id": "missing-turn-0000123", "source_turn_id": "wrong"},
            {**payload, "request_id": "active-turn-0000123", "source_turn_id": "turn_active"},
            {**payload, "request_id": "cancelled-turn-0123", "source_turn_id": "turn_cancelled"},
            {**payload, "request_id": "source-missing-001", "source_conversation_id": None},
        ]
        for value in bad:
            result = client.post("/studio/work/handoffs", headers=headers, json=value)
            assert result.status_code in (409, 422), result.text
        # Failed/unknown outcomes remain reviewable; they are not auto-success.
        for state in ("failed", "unknown"):
            result = client.post("/studio/work/handoffs", headers=headers, json={
                **payload, "request_id": f"review-{state}-turn-001",
                "source_turn_id": f"turn_{state}",
            })
            assert result.status_code == 200, result.text
            assert result.json()["status"] == "prepared"
        assert len(client.get("/studio/work/handoffs", headers=headers,
                             params={"worktree": worktree}).json()) == 3

