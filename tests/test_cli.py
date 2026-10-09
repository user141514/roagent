from __future__ import annotations

import json

from fastapi.testclient import TestClient

from roagent.cli import main
from roagent.launcher import LaunchResult, ServiceProbe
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


def test_cli_task_evidence_reads_bound_terminal_observation(tmp_path, capsys):
    db = str(tmp_path / "runtime.sqlite3")
    worktree = tmp_path / "evidence-worktree"
    worktree.mkdir()

    with RuntimeCore(db) as runtime:
        agent_id = runtime.create_agent(
            command_id="evidence-cli-agent-create",
            name="evidence worker",
        ).result["agent_id"]
        runtime.configure_agent(
            command_id="evidence-cli-agent-configure",
            agent_id=agent_id,
        )
        runtime.activate_agent(
            command_id="evidence-cli-agent-activate",
            agent_id=agent_id,
        )
        task_id = runtime.create_task(
            command_id="evidence-cli-task-create",
            agent_id=agent_id,
            title="evidence task",
        ).result["task_id"]
        resource_id = runtime.create_resource(
            command_id="evidence-cli-resource-create",
            kind="worktree",
            locator=str(worktree),
        ).result["resource_id"]
        runtime.claim_resource(
            command_id="evidence-cli-resource-claim",
            resource_id=resource_id,
            owner_task_id=task_id,
        )
        runtime.start_task(
            command_id="evidence-cli-task-start",
            task_id=task_id,
        )
        running = runtime.get_task(task_id)
        assert running.incarnation_id is not None
        observed = runtime._record_adapter_result(
            command_id="evidence-cli-result-observation",
            task_id=task_id,
            incarnation_id=running.incarnation_id,
            value={"summary": "done"},
        )
        runtime.succeed_task(
            command_id="evidence-cli-task-succeed",
            task_id=task_id,
            evidence_observation_id=observed.result["observation_id"],
        )

    evidence = _run_cli(
        capsys,
        "--db",
        db,
        "task",
        "evidence",
        "--task-id",
        task_id,
    )

    assert evidence["observation_id"] == observed.result["observation_id"]
    assert evidence["classification"] == "observed"
    assert evidence["source"] == "agent-adapter"
    assert evidence["kind"] == "adapter.result"
    assert evidence["subject_id"] == task_id
    assert evidence["value"] == {"summary": "done"}


def test_cli_task_feedback_reads_durable_projection(tmp_path, capsys):
    db = str(tmp_path / "runtime.sqlite3")
    worktree = tmp_path / "feedback-worktree"
    worktree.mkdir()

    with RuntimeCore(db) as runtime:
        agent_id = runtime.create_agent(
            command_id="feedback-agent-create",
            name="feedback worker",
        ).result["agent_id"]
        runtime.configure_agent(
            command_id="feedback-agent-configure",
            agent_id=agent_id,
        )
        runtime.activate_agent(
            command_id="feedback-agent-activate",
            agent_id=agent_id,
        )
        task_id = runtime.create_task(
            command_id="feedback-task-create",
            agent_id=agent_id,
            title="feedback task",
        ).result["task_id"]
        resource_id = runtime.create_resource(
            command_id="feedback-resource-create",
            kind="worktree",
            locator=str(worktree),
        ).result["resource_id"]
        runtime.claim_resource(
            command_id="feedback-resource-claim",
            resource_id=resource_id,
            owner_task_id=task_id,
        )
        runtime.start_task(command_id="feedback-task-start", task_id=task_id)
        incarnation_id = runtime.get_task(task_id).incarnation_id
        assert incarnation_id is not None
        runtime.record_task_feedback(
            command_id="feedback-one",
            task_id=task_id,
            incarnation_id=incarnation_id,
            message="first",
            payload={"step": 1},
        )
        runtime.record_task_feedback(
            command_id="feedback-two",
            task_id=task_id,
            incarnation_id=incarnation_id,
            message="second",
            payload={"step": 2},
        )

    feedback = _run_cli(
        capsys,
        "--db",
        db,
        "task",
        "feedback",
        "--task-id",
        task_id,
    )

    assert [item["sequence"] for item in feedback] == [1, 2]
    assert [item["message"] for item in feedback] == ["first", "second"]
    assert feedback[1]["payload"] == {"step": 2}


def test_cli_inventory_commands_are_runtime_core_backed(tmp_path, capsys):
    db = str(tmp_path / "runtime.sqlite3")

    agent_id = _run_cli(
        capsys,
        "--db",
        db,
        "agent",
        "create",
        "--name",
        "inventory worker",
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
        "inventory task",
    )["result"]["task_id"]

    artifact_id = _run_cli(
        capsys,
        "--db",
        db,
        "artifact",
        "create",
        "--task-id",
        task_id,
        "--name",
        "inventory.txt",
        "--kind",
        "file",
        "--locator",
        "E:/outputs/inventory.txt",
    )["result"]["artifact_id"]

    topic_id = _run_cli(
        capsys,
        "--db",
        db,
        "topic",
        "create",
        "--name",
        "inventory.topic",
        "--payload-schema",
        "inventory.topic/v1",
        "--reliability",
        "reliable",
        "--durability",
        "retained",
        "--history",
        "keep_all",
        "--depth",
        "10",
    )["result"]["topic_id"]

    agent = _run_cli(
        capsys,
        "--db",
        db,
        "agent",
        "show",
        "--agent-id",
        agent_id,
    )
    assert agent["name"] == "inventory worker"
    assert agent["state"] == "active"

    agents = _run_cli(capsys, "--db", db, "agent", "list")
    assert [item["agent_id"] for item in agents] == [agent_id]

    tasks = _run_cli(capsys, "--db", db, "task", "list")
    assert [item["task_id"] for item in tasks] == [task_id]

    artifacts = _run_cli(capsys, "--db", db, "artifact", "list")
    assert [item["artifact_id"] for item in artifacts] == [artifact_id]

    topics = _run_cli(capsys, "--db", db, "topic", "list")
    assert [item["topic_id"] for item in topics] == [topic_id]


def test_cli_goal_operator_flow_is_runtime_core_backed(tmp_path, capsys):
    db = str(tmp_path / "runtime.sqlite3")

    created = _run_cli(
        capsys,
        "--db",
        db,
        "goal",
        "create",
        "--title",
        "Ship Goal support",
        "--acceptance-criteria",
        "Tasks can belong to user intent.",
        "--command-id",
        "cli-goal-create",
    )
    goal_id = created["result"]["goal_id"]

    shown = _run_cli(
        capsys,
        "--db",
        db,
        "goal",
        "show",
        "--goal-id",
        goal_id,
    )
    assert shown["goal_id"] == goal_id
    assert shown["acceptance_criteria"] == "Tasks can belong to user intent."

    listed = _run_cli(capsys, "--db", db, "goal", "list")
    assert [goal["goal_id"] for goal in listed] == [goal_id]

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

    task = _run_cli(
        capsys,
        "--db",
        db,
        "task",
        "create",
        "--agent-id",
        agent_id,
        "--goal-id",
        goal_id,
        "--title",
        "goal-bound task",
        "--command-id",
        "cli-goal-task",
    )
    task_id = task["result"]["task_id"]
    assert task["result"]["goal_id"] == goal_id

    goal_tasks = _run_cli(
        capsys,
        "--db",
        db,
        "goal",
        "tasks",
        "--goal-id",
        goal_id,
    )
    assert [item["task_id"] for item in goal_tasks] == [task_id]
    assert goal_tasks[0]["goal_id"] == goal_id


def test_cli_artifact_operator_flow_is_runtime_core_backed(tmp_path, capsys):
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
        "produce report",
    )["result"]["task_id"]

    created = _run_cli(
        capsys,
        "--db",
        db,
        "artifact",
        "create",
        "--task-id",
        task_id,
        "--name",
        "report.md",
        "--kind",
        "file",
        "--locator",
        "E:/worktree/report.md",
        "--command-id",
        "cli-artifact-create",
    )
    artifact_id = created["result"]["artifact_id"]

    shown = _run_cli(
        capsys,
        "--db",
        db,
        "artifact",
        "show",
        "--artifact-id",
        artifact_id,
    )
    assert shown["artifact_id"] == artifact_id
    assert shown["task_id"] == task_id
    assert shown["locator"] == "E:/worktree/report.md"

    task_artifacts = _run_cli(
        capsys,
        "--db",
        db,
        "artifact",
        "task",
        "--task-id",
        task_id,
    )
    assert [item["artifact_id"] for item in task_artifacts] == [artifact_id]


def test_cli_known_worktrees_reads_runtime_projection(tmp_path, capsys):
    db = str(tmp_path / "runtime.sqlite3")
    worktree = tmp_path / "known-cli-worktree"
    worktree.mkdir()

    with RuntimeCore(db) as runtime:
        agent_id = runtime.create_agent(
            command_id="known-cli-agent-create",
            name="worker",
        ).result["agent_id"]
        runtime.configure_agent(
            command_id="known-cli-agent-configure",
            agent_id=agent_id,
        )
        runtime.activate_agent(
            command_id="known-cli-agent-activate",
            agent_id=agent_id,
        )
        goal_id = runtime.create_goal(
            command_id="known-cli-goal-create",
            title="Known CLI worktree",
            acceptance_criteria="The CLI can list a durable known worktree.",
        ).result["goal_id"]
        provisioned = runtime.provision_task(
            command_id="known-cli-provision",
            goal_id=goal_id,
            title="active",
            worktree_locator=str(worktree),
            agent_id=agent_id,
        )

    known = _run_cli(
        capsys,
        "--db",
        db,
        "resource",
        "worktrees",
    )

    assert len(known) == 1
    assert known[0]["resource_id"] == provisioned.result["resource_id"]
    assert known[0]["locator"] == str(worktree.resolve())
    assert known[0]["active_task_id"] == provisioned.result["task_id"]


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


def test_cli_task_provision_and_abandon_are_runtime_core_backed(tmp_path, capsys):
    db = str(tmp_path / "runtime.sqlite3")
    worktree = tmp_path / "provision-worktree"
    worktree.mkdir()

    goal_id = _run_cli(
        capsys,
        "--db",
        db,
        "goal",
        "create",
        "--title",
        "Provision from CLI",
        "--acceptance-criteria",
        "Task is runnable without manual runtime wiring.",
    )["result"]["goal_id"]

    provisioned = _run_cli(
        capsys,
        "--db",
        db,
        "task",
        "provision",
        "--goal-id",
        goal_id,
        "--title",
        "prepare bounded implementation",
        "--worktree-locator",
        str(worktree),
        "--command-id",
        "cli-provision-task",
    )
    task_id = provisioned["result"]["task_id"]
    assert provisioned["result"]["state"] == "pending"
    assert provisioned["result"]["default_agent_created"] is True

    agents = _run_cli(capsys, "--db", db, "agent", "list")
    assert len(agents) == 1
    assert agents[0]["name"] == "Local Agent"
    assert agents[0]["state"] == "active"

    abandoned = _run_cli(
        capsys,
        "--db",
        db,
        "task",
        "abandon",
        "--task-id",
        task_id,
        "--command-id",
        "cli-abandon-task",
    )
    assert abandoned["result"] == {
        "state": "cancelled",
        "task_id": task_id,
    }

    shown = _run_cli(
        capsys,
        "--db",
        db,
        "task",
        "show",
        "--task-id",
        task_id,
    )
    assert shown["state"] == "cancelled"
    assert shown["evidence_observation_id"] is None


def test_cli_reconcile_requires_explicit_quiescence_confirmation_and_uses_runtime_core(
    tmp_path,
    capsys,
):
    db = str(tmp_path / "runtime.sqlite3")
    worktree = tmp_path / "worktree"
    worktree.mkdir()

    with RuntimeCore(db) as runtime:
        agent_id = runtime.create_agent(command_id="reconcile-agent", name="worker").result[
            "agent_id"
        ]
        runtime.configure_agent(command_id="reconcile-configure", agent_id=agent_id)
        runtime.activate_agent(command_id="reconcile-activate", agent_id=agent_id)
        task_id = runtime.create_task(
            command_id="reconcile-task",
            agent_id=agent_id,
            title="stranded",
        ).result["task_id"]
        resource_id = runtime.create_resource(
            command_id="reconcile-resource",
            kind="worktree",
            locator=str(worktree),
        ).result["resource_id"]
        runtime.claim_resource(
            command_id="reconcile-claim",
            resource_id=resource_id,
            owner_task_id=task_id,
        )
        runtime.start_task(command_id="reconcile-start", task_id=task_id)
        incarnation_id = runtime.get_task(task_id).incarnation_id

    try:
        main([
            "--db",
            db,
            "task",
            "reconcile",
            "--task-id",
            task_id,
            "--incarnation-id",
            incarnation_id,
            "--reason",
            "verified stopped",
        ])
    except SystemExit as error:
        assert error.code != 0
    else:
        raise AssertionError(
            "reconcile unexpectedly accepted without explicit quiescence confirmation"
        )

    reconciled = _run_cli(
        capsys,
        "--db",
        db,
        "task",
        "reconcile",
        "--task-id",
        task_id,
        "--incarnation-id",
        incarnation_id,
        "--confirm-external-quiescent",
        "--reason",
        "verified stopped",
        "--command-id",
        "cli-reconcile",
    )
    assert reconciled["result"]["state"] == "failed"

    with RuntimeCore(db) as runtime:
        assert runtime.get_task(task_id).state.value == "failed"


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


def test_cli_serve_can_pass_built_ui_directory_to_fastapi(tmp_path, monkeypatch):
    ui_dir = tmp_path / "frontend-dist"
    ui_dir.mkdir()
    (ui_dir / "index.html").write_text("<h1>Mission Control</h1>", encoding="utf-8")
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
        "--ui-dir",
        str(ui_dir),
    ])

    assert code == 0
    app, host, port = calls[0]
    assert host == "127.0.0.1"
    assert port == 8765
    with TestClient(app) as client:
        assert "Mission Control" in client.get("/").text
        assert client.get("/health").json()["ready"] is True


def test_cli_launch_delegates_to_launcher_without_owning_runtime_state(tmp_path, monkeypatch):
    calls = []
    contract_checks = []

    def fake_ui_probe(url, *, repo_root):
        contract_checks.append((url, repo_root))
        return ServiceProbe(True)

    monkeypatch.setattr("roagent.launcher.probe_mission_control_compatibility", fake_ui_probe)

    def fake_launch_runtime(*, repo_root, db_path, ui_probe, before_open):
        calls.append((repo_root, db_path, ui_probe, before_open))
        return LaunchResult(ok=True, started_runtime=True)

    monkeypatch.setattr("roagent.launcher.launch_runtime", fake_launch_runtime)

    db_path = tmp_path / "runtime.sqlite3"
    code = main([
        "--db",
        str(db_path),
        "launch",
        "--repo-root",
        str(tmp_path),
    ])

    assert code == 0
    assert len(calls) == 1
    repo_root, called_db_path, ui_probe, before_open = calls[0]
    assert repo_root == tmp_path
    assert called_db_path == db_path
    assert ui_probe("http://127.0.0.1:8000/").ready is True
    assert contract_checks == [("http://127.0.0.1:8000/", tmp_path)]
    assert before_open.__name__ == "prepare_local_services"


def test_cli_launch_returns_failure_when_launcher_fails(tmp_path, monkeypatch):
    monkeypatch.setattr(
        "roagent.launcher.launch_runtime",
        lambda **_kwargs: LaunchResult(ok=False, error="blocked"),
    )

    code = main([
        "--db",
        str(tmp_path / "runtime.sqlite3"),
        "launch",
        "--repo-root",
        str(tmp_path),
    ])

    assert code == 2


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
