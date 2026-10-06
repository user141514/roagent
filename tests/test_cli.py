from __future__ import annotations

import json

from roagent.cli import main
from roagent.runtime_core.runtime import RuntimeCore


def _run_cli(capsys, *args: str) -> dict:
    code = main(list(args))
    captured = capsys.readouterr()
    assert code == 0, captured.err
    return json.loads(captured.out)


def test_cli_can_build_minimal_runtime_objects_and_inspect_task(tmp_path, capsys):
    db = str(tmp_path / "runtime.sqlite3")

    agent = _run_cli(capsys, "--db", db, "agent", "create", "--name", "worker")
    agent_id = agent["result"]["agent_id"]

    configured = _run_cli(
        capsys,
        "--db",
        db,
        "agent",
        "configure",
        "--agent-id",
        agent_id,
    )
    assert configured["result"]["state"] == "configured"

    activated = _run_cli(
        capsys,
        "--db",
        db,
        "agent",
        "activate",
        "--agent-id",
        agent_id,
    )
    assert activated["result"]["state"] == "active"

    task = _run_cli(
        capsys,
        "--db",
        db,
        "task",
        "create",
        "--agent-id",
        agent_id,
        "--title",
        "inspect me",
    )
    task_id = task["result"]["task_id"]

    shown = _run_cli(capsys, "--db", db, "task", "show", "--task-id", task_id)
    assert shown["task_id"] == task_id
    assert shown["agent_id"] == agent_id
    assert shown["state"] == "pending"
    assert shown["title"] == "inspect me"


def test_cli_resource_claim_and_events_are_runtime_core_backed(tmp_path, capsys):
    db = str(tmp_path / "runtime.sqlite3")

    agent_id = _run_cli(
        capsys,
        "--db",
        db,
        "agent",
        "create",
        "--name",
        "worker",
    )["result"]["agent_id"]
    _run_cli(capsys, "--db", db, "agent", "configure", "--agent-id", agent_id)
    _run_cli(capsys, "--db", db, "agent", "activate", "--agent-id", agent_id)
    task_id = _run_cli(
        capsys,
        "--db",
        db,
        "task",
        "create",
        "--agent-id",
        agent_id,
        "--title",
        "claim",
    )["result"]["task_id"]
    resource_id = _run_cli(
        capsys,
        "--db",
        db,
        "resource",
        "create",
        "--kind",
        "worktree",
        "--locator",
        "E:/roagent/example",
    )["result"]["resource_id"]
    claim = _run_cli(
        capsys,
        "--db",
        db,
        "resource",
        "claim",
        "--resource-id",
        resource_id,
        "--task-id",
        task_id,
    )
    assert claim["result"]["owner_task_id"] == task_id

    events = _run_cli(
        capsys,
        "--db",
        db,
        "events",
        "--aggregate-id",
        resource_id,
    )
    event_types = [event["event_type"] for event in events]
    assert "resource.created" in event_types
    assert "resource.claim.acquired" in event_types


def test_cli_topic_operator_flow_is_runtime_core_backed(tmp_path, capsys):
    db = str(tmp_path / "runtime.sqlite3")
    agent_id = _run_cli(
        capsys,
        "--db",
        db,
        "agent",
        "create",
        "--name",
        "subscriber",
    )["result"]["agent_id"]

    topic = _run_cli(
        capsys,
        "--db",
        db,
        "topic",
        "create",
        "--name",
        "review.verdict",
        "--payload-schema",
        "review.verdict/v1",
        "--reliability",
        "reliable",
        "--durability",
        "retained",
        "--history",
        "keep_all",
        "--depth",
        "10",
    )
    topic_id = topic["result"]["topic_id"]

    shown = _run_cli(
        capsys,
        "--db",
        db,
        "topic",
        "show",
        "--topic-id",
        topic_id,
    )
    assert shown["topic_id"] == topic_id
    assert shown["policy"]["reliability"] == "reliable"

    subscription = _run_cli(
        capsys,
        "--db",
        db,
        "topic",
        "subscribe",
        "--topic-id",
        topic_id,
        "--agent-id",
        agent_id,
    )
    subscription_id = subscription["result"]["subscription_id"]

    published = _run_cli(
        capsys,
        "--db",
        db,
        "topic",
        "publish",
        "--topic-id",
        topic_id,
        "--payload-json",
        '{"decision":"PASS"}',
    )
    delivery_id = published["result"]["delivery_ids"][0]

    pending = _run_cli(
        capsys,
        "--db",
        db,
        "delivery",
        "pending",
        "--agent-id",
        agent_id,
    )
    assert [item["delivery_id"] for item in pending] == [delivery_id]

    acknowledged = _run_cli(
        capsys,
        "--db",
        db,
        "delivery",
        "ack",
        "--delivery-id",
        delivery_id,
        "--agent-id",
        agent_id,
    )
    assert acknowledged["result"]["already_acknowledged"] is False

    assert _run_cli(
        capsys,
        "--db",
        db,
        "delivery",
        "pending",
        "--agent-id",
        agent_id,
    ) == []

    retained = _run_cli(
        capsys,
        "--db",
        db,
        "topic",
        "retained",
        "--topic-id",
        topic_id,
    )
    assert retained[0]["payload"] == {"decision": "PASS"}

    deadline = _run_cli(
        capsys,
        "--db",
        db,
        "topic",
        "deadline",
        "--topic-id",
        topic_id,
    )
    assert deadline == {"missed": False, "topic_id": topic_id}

    removed = _run_cli(
        capsys,
        "--db",
        db,
        "topic",
        "unsubscribe",
        "--subscription-id",
        subscription_id,
    )
    assert removed["result"]["removed"] is True


def test_cli_serve_delegates_to_uvicorn_without_owning_runtime_state(
    tmp_path,
    monkeypatch,
):
    calls = []

    def fake_run(app, *, host, port):
        calls.append((app, host, port))

    monkeypatch.setattr("uvicorn.run", fake_run)

    code = main([
        "--db",
        str(tmp_path / "runtime.sqlite3"),
        "serve",
        "--host",
        "127.0.0.1",
        "--port",
        "8765",
    ])

    assert code == 0
    assert len(calls) == 1
    app, host, port = calls[0]
    assert app.title == "RoAgent Runtime API"
    assert host == "127.0.0.1"
    assert port == 8765


def test_cli_does_not_expose_task_execution_or_terminal_evidence_commands(tmp_path):
    db = str(tmp_path / "runtime.sqlite3")

    with RuntimeCore(db):
        pass

    for forbidden in (
        ["task", "start"],
        ["task", "succeed"],
        ["task", "fail"],
        ["task", "cancel-confirm"],
    ):
        try:
            main(["--db", db, *forbidden])
        except SystemExit as error:
            assert error.code != 0
        else:
            raise AssertionError(f"forbidden CLI path unexpectedly accepted: {forbidden}")
