from __future__ import annotations

from fastapi.testclient import TestClient

from roagent.api import create_app
from roagent.runtime_core.runtime import RuntimeCore
from roagent.supervisor.fake_adapter import FakeAgentAdapter


def test_fastapi_adapter_builds_objects_and_returns_structured_state(tmp_path):
    app = create_app(tmp_path / "runtime.sqlite3")
    with TestClient(app) as client:
        health = client.get("/health")
        assert health.status_code == 200
        assert health.json()["ready"] is True
        assert health.json()["schema_version"] == 3

        agent = client.post("/agents", json={"name": "worker"})
        assert agent.status_code == 200
        agent_id = agent.json()["result"]["agent_id"]

        configured = client.post(f"/agents/{agent_id}/configure", json={})
        assert configured.status_code == 200
        assert configured.json()["result"]["state"] == "configured"

        activated = client.post(f"/agents/{agent_id}/activate", json={})
        assert activated.status_code == 200
        assert activated.json()["result"]["state"] == "active"

        task = client.post(
            "/tasks",
            json={"agent_id": agent_id, "title": "api task"},
        )
        assert task.status_code == 200
        task_id = task.json()["result"]["task_id"]

        shown = client.get(f"/tasks/{task_id}")
        assert shown.status_code == 200
        assert shown.json()["task_id"] == task_id
        assert shown.json()["state"] == "pending"
        assert shown.json()["title"] == "api task"


def test_fastapi_task_evidence_exposes_bound_terminal_observation(tmp_path):
    db_path = tmp_path / "runtime.sqlite3"
    worktree = tmp_path / "evidence-worktree"
    worktree.mkdir()

    with RuntimeCore(db_path) as runtime:
        agent_id = runtime.create_agent(
            command_id="evidence-api-agent-create",
            name="evidence worker",
        ).result["agent_id"]
        runtime.configure_agent(
            command_id="evidence-api-agent-configure",
            agent_id=agent_id,
        )
        runtime.activate_agent(
            command_id="evidence-api-agent-activate",
            agent_id=agent_id,
        )
        task_id = runtime.create_task(
            command_id="evidence-api-task-create",
            agent_id=agent_id,
            title="evidence task",
        ).result["task_id"]

    app = create_app(db_path)
    with TestClient(app) as client:
        pending = client.get(f"/tasks/{task_id}/evidence")
        assert pending.status_code == 200
        assert pending.json() is None

    with RuntimeCore(db_path) as runtime:
        resource_id = runtime.create_resource(
            command_id="evidence-api-resource-create",
            kind="worktree",
            locator=str(worktree),
        ).result["resource_id"]
        runtime.claim_resource(
            command_id="evidence-api-resource-claim",
            resource_id=resource_id,
            owner_task_id=task_id,
        )
        runtime.start_task(
            command_id="evidence-api-task-start",
            task_id=task_id,
        )
        running = runtime.get_task(task_id)
        assert running.incarnation_id is not None
        observed = runtime._record_adapter_result(
            command_id="evidence-api-result-observation",
            task_id=task_id,
            incarnation_id=running.incarnation_id,
            value={"summary": "done"},
        )
        runtime.succeed_task(
            command_id="evidence-api-task-succeed",
            task_id=task_id,
            evidence_observation_id=observed.result["observation_id"],
        )

    app = create_app(db_path)
    with TestClient(app) as client:
        response = client.get(f"/tasks/{task_id}/evidence")
        assert response.status_code == 200
        assert response.json()["observation_id"] == observed.result["observation_id"]
        assert response.json()["classification"] == "observed"
        assert response.json()["source"] == "agent-adapter"
        assert response.json()["kind"] == "adapter.result"
        assert response.json()["subject_id"] == task_id
        assert response.json()["value"] == {"summary": "done"}

        missing = client.get("/tasks/task_missing/evidence")
        assert missing.status_code == 404
        assert missing.json()["detail"]["code"] == "TaskNotFoundError"


def test_fastapi_task_feedback_exposes_durable_projection_and_missing_task_404(
    tmp_path,
):
    db_path = tmp_path / "runtime.sqlite3"
    worktree = tmp_path / "feedback-worktree"
    worktree.mkdir()

    with RuntimeCore(db_path) as runtime:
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

    app = create_app(db_path)
    with TestClient(app) as client:
        response = client.get(f"/tasks/{task_id}/feedback")
        assert response.status_code == 200
        assert [item["sequence"] for item in response.json()] == [1, 2]
        assert [item["message"] for item in response.json()] == ["first", "second"]
        assert response.json()[0]["payload"] == {"step": 1}

        missing = client.get("/tasks/task_missing/feedback")
        assert missing.status_code == 404
        assert missing.json()["detail"]["code"] == "TaskNotFoundError"


def test_fastapi_known_worktrees_exposes_reusable_runtime_projection(tmp_path):
    db_path = tmp_path / "runtime.sqlite3"
    worktree = tmp_path / "known-worktree"
    worktree.mkdir()

    with RuntimeCore(db_path) as runtime:
        agent_id = runtime.create_agent(
            command_id="known-worktree-api-agent-create",
            name="worker",
        ).result["agent_id"]
        runtime.configure_agent(
            command_id="known-worktree-api-agent-configure",
            agent_id=agent_id,
        )
        runtime.activate_agent(
            command_id="known-worktree-api-agent-activate",
            agent_id=agent_id,
        )
        goal_id = runtime.create_goal(
            command_id="known-worktree-api-goal-create",
            title="Known worktree API",
            acceptance_criteria="The operator can reuse a durable worktree locator.",
        ).result["goal_id"]
        provisioned = runtime.provision_task(
            command_id="known-worktree-api-provision",
            goal_id=goal_id,
            title="active",
            worktree_locator=str(worktree),
            agent_id=agent_id,
        )
        task_id = provisioned.result["task_id"]

    app = create_app(db_path)
    with TestClient(app) as client:
        response = client.get("/worktrees")
        assert response.status_code == 200
        assert response.json() == [
            {
                "resource_id": provisioned.result["resource_id"],
                "locator": str(worktree.resolve()),
                "created_at": response.json()[0]["created_at"],
                "last_used_at": response.json()[0]["last_used_at"],
                "active_task_id": task_id,
            }
        ]


def test_fastapi_inventory_routes_expose_runtime_core_projections(tmp_path):
    app = create_app(tmp_path / "runtime.sqlite3")
    with TestClient(app) as client:
        agent_id = client.post(
            "/agents",
            json={"name": "inventory worker"},
        ).json()["result"]["agent_id"]
        client.post(f"/agents/{agent_id}/configure", json={})
        client.post(f"/agents/{agent_id}/activate", json={})

        task_id = client.post(
            "/tasks",
            json={"agent_id": agent_id, "title": "inventory task"},
        ).json()["result"]["task_id"]

        artifact_id = client.post(
            "/artifacts",
            json={
                "task_id": task_id,
                "name": "inventory.txt",
                "kind": "file",
                "locator": "E:/outputs/inventory.txt",
            },
        ).json()["result"]["artifact_id"]

        topic_id = client.post(
            "/topics",
            json={
                "name": "inventory.topic",
                "payload_schema": "inventory.topic/v1",
                "reliability": "reliable",
                "durability": "retained",
                "history": "keep_all",
                "depth": 10,
            },
        ).json()["result"]["topic_id"]

        agents = client.get("/agents")
        assert agents.status_code == 200
        assert [item["agent_id"] for item in agents.json()] == [agent_id]

        agent = client.get(f"/agents/{agent_id}")
        assert agent.status_code == 200
        assert agent.json()["name"] == "inventory worker"
        assert agent.json()["state"] == "active"

        tasks = client.get("/tasks")
        assert tasks.status_code == 200
        assert [item["task_id"] for item in tasks.json()] == [task_id]

        artifacts = client.get("/artifacts")
        assert artifacts.status_code == 200
        assert [item["artifact_id"] for item in artifacts.json()] == [artifact_id]

        topics = client.get("/topics")
        assert topics.status_code == 200
        assert [item["topic_id"] for item in topics.json()] == [topic_id]


def test_fastapi_adapter_resource_claim_events_and_command_replay(tmp_path):
    app = create_app(tmp_path / "runtime.sqlite3")
    with TestClient(app) as client:
        create_agent = {"name": "worker", "command_id": "api-agent-create"}
        first = client.post("/agents", json=create_agent)
        replay = client.post("/agents", json=create_agent)
        assert first.status_code == 200
        assert replay.status_code == 200
        assert replay.json()["replayed"] is True
        assert replay.json()["result"] == first.json()["result"]

        agent_id = first.json()["result"]["agent_id"]
        client.post(f"/agents/{agent_id}/configure", json={})
        client.post(f"/agents/{agent_id}/activate", json={})

        task_id = client.post(
            "/tasks",
            json={"agent_id": agent_id, "title": "claim"},
        ).json()["result"]["task_id"]
        resource_id = client.post(
            "/resources",
            json={"kind": "worktree", "locator": "E:/roagent/api"},
        ).json()["result"]["resource_id"]

        claim = client.post(
            f"/resources/{resource_id}/claims",
            json={"task_id": task_id},
        )
        assert claim.status_code == 200
        assert claim.json()["result"]["owner_task_id"] == task_id

        events = client.get("/events", params={"aggregate_id": resource_id})
        assert events.status_code == 200
        types = [event["event_type"] for event in events.json()]
        assert "resource.created" in types
        assert "resource.claim.acquired" in types


def test_fastapi_adapter_maps_runtime_errors_without_exposing_internal_db(tmp_path):
    app = create_app(tmp_path / "runtime.sqlite3")
    with TestClient(app) as client:
        missing = client.get("/tasks/task_missing")
        assert missing.status_code == 404
        assert missing.json()["detail"]["code"] == "TaskNotFoundError"

        agent = client.post(
            "/agents",
            json={"name": "worker", "command_id": "same-command"},
        )
        assert agent.status_code == 200

        conflict = client.post(
            "/agents",
            json={"name": "different", "command_id": "same-command"},
        )
        assert conflict.status_code == 409
        assert conflict.json()["detail"]["code"] == "CommandConflictError"


def test_fastapi_goal_operator_flow_uses_runtime_core_semantics(tmp_path):
    app = create_app(tmp_path / "runtime.sqlite3")
    with TestClient(app) as client:
        created = client.post(
            "/goals",
            json={
                "title": "  Ship Goal support  ",
                "acceptance_criteria": "  Tasks can belong to user intent.  ",
                "command_id": "api-goal-create",
            },
        )
        assert created.status_code == 200
        goal_id = created.json()["result"]["goal_id"]
        assert created.json()["result"]["title"] == "Ship Goal support"

        goals = client.get("/goals")
        assert goals.status_code == 200
        assert [goal["goal_id"] for goal in goals.json()] == [goal_id]

        shown = client.get(f"/goals/{goal_id}")
        assert shown.status_code == 200
        assert shown.json()["acceptance_criteria"] == "Tasks can belong to user intent."

        agent_id = client.post("/agents", json={"name": "worker"}).json()["result"]["agent_id"]
        client.post(f"/agents/{agent_id}/configure", json={})
        client.post(f"/agents/{agent_id}/activate", json={})

        task = client.post(
            "/tasks",
            json={
                "agent_id": agent_id,
                "goal_id": goal_id,
                "title": "goal-bound task",
                "command_id": "api-goal-task",
            },
        )
        assert task.status_code == 200
        task_id = task.json()["result"]["task_id"]
        assert task.json()["result"]["goal_id"] == goal_id

        task_view = client.get(f"/tasks/{task_id}")
        assert task_view.status_code == 200
        assert task_view.json()["goal_id"] == goal_id

        goal_tasks = client.get(f"/goals/{goal_id}/tasks")
        assert goal_tasks.status_code == 200
        assert [item["task_id"] for item in goal_tasks.json()] == [task_id]

        missing = client.get("/goals/goal_missing")
        assert missing.status_code == 404
        assert missing.json()["detail"]["code"] == "GoalNotFoundError"


def test_fastapi_artifact_operator_flow_uses_runtime_core_semantics(tmp_path):
    app = create_app(tmp_path / "runtime.sqlite3")
    with TestClient(app) as client:
        agent_id = client.post("/agents", json={"name": "worker"}).json()["result"]["agent_id"]
        client.post(f"/agents/{agent_id}/configure", json={})
        client.post(f"/agents/{agent_id}/activate", json={})
        task_id = client.post(
            "/tasks",
            json={"agent_id": agent_id, "title": "produce report"},
        ).json()["result"]["task_id"]

        created = client.post(
            "/artifacts",
            json={
                "task_id": task_id,
                "name": "  report.md  ",
                "kind": "  file  ",
                "locator": "  E:/worktree/report.md  ",
                "command_id": "api-artifact-create",
            },
        )
        assert created.status_code == 200
        artifact_id = created.json()["result"]["artifact_id"]
        assert created.json()["result"]["name"] == "report.md"
        assert created.json()["result"]["kind"] == "file"
        assert created.json()["result"]["locator"] == "E:/worktree/report.md"

        shown = client.get(f"/artifacts/{artifact_id}")
        assert shown.status_code == 200
        assert shown.json()["artifact_id"] == artifact_id
        assert shown.json()["task_id"] == task_id

        task_artifacts = client.get(f"/tasks/{task_id}/artifacts")
        assert task_artifacts.status_code == 200
        assert [item["artifact_id"] for item in task_artifacts.json()] == [artifact_id]

        missing = client.get("/artifacts/artifact_missing")
        assert missing.status_code == 404
        assert missing.json()["detail"]["code"] == "ArtifactNotFoundError"

        missing_task = client.post(
            "/artifacts",
            json={
                "task_id": "task_missing",
                "name": "missing",
                "kind": "file",
                "locator": "E:/missing",
            },
        )
        assert missing_task.status_code == 404
        assert missing_task.json()["detail"]["code"] == "TaskNotFoundError"


def test_fastapi_topic_operator_flow_uses_runtime_core_semantics(tmp_path):
    app = create_app(tmp_path / "runtime.sqlite3")
    with TestClient(app) as client:
        agent_id = client.post("/agents", json={"name": "subscriber"}).json()["result"]["agent_id"]

        topic = client.post(
            "/topics",
            json={
                "name": "review.verdict",
                "payload_schema": "review.verdict/v1",
                "reliability": "reliable",
                "durability": "retained",
                "history": "keep_all",
                "depth": 10,
            },
        )
        assert topic.status_code == 200
        topic_id = topic.json()["result"]["topic_id"]

        shown = client.get(f"/topics/{topic_id}")
        assert shown.status_code == 200
        assert shown.json()["policy"]["reliability"] == "reliable"

        subscription = client.post(
            f"/topics/{topic_id}/subscriptions",
            json={"subscriber_agent_id": agent_id},
        )
        assert subscription.status_code == 200
        subscription_id = subscription.json()["result"]["subscription_id"]

        subscriptions = client.get(f"/topics/{topic_id}/subscriptions")
        assert subscriptions.status_code == 200
        assert [item["subscription_id"] for item in subscriptions.json()] == [subscription_id]

        published = client.post(
            f"/topics/{topic_id}/messages",
            json={"payload": {"decision": "PASS"}},
        )
        assert published.status_code == 200
        delivery_id = published.json()["result"]["delivery_ids"][0]

        pending = client.get(f"/agents/{agent_id}/pending-topic-deliveries")
        assert pending.status_code == 200
        assert [item["delivery_id"] for item in pending.json()] == [delivery_id]

        acknowledged = client.post(
            f"/topic-deliveries/{delivery_id}/acknowledge",
            json={"subscriber_agent_id": agent_id},
        )
        assert acknowledged.status_code == 200
        assert acknowledged.json()["result"]["already_acknowledged"] is False

        pending = client.get(f"/agents/{agent_id}/pending-topic-deliveries")
        assert pending.json() == []

        retained = client.get(f"/topics/{topic_id}/retained")
        assert retained.status_code == 200
        assert retained.json()[0]["payload"] == {"decision": "PASS"}

        deadline = client.get(f"/topics/{topic_id}/deadline")
        assert deadline.status_code == 200
        assert deadline.json() == {"topic_id": topic_id, "missed": False}

        removed = client.post(
            f"/subscriptions/{subscription_id}/remove",
            json={},
        )
        assert removed.status_code == 200
        assert removed.json()["result"]["removed"] is True


def test_fastapi_topic_not_found_errors_are_404(tmp_path):
    app = create_app(tmp_path / "runtime.sqlite3")
    with TestClient(app) as client:
        missing_topic = client.get("/topics/topic_missing")
        assert missing_topic.status_code == 404
        assert missing_topic.json()["detail"]["code"] == "TopicNotFoundError"

        missing_subscription = client.post(
            "/subscriptions/sub_missing/remove",
            json={},
        )
        assert missing_subscription.status_code == 404
        assert missing_subscription.json()["detail"]["code"] == "SubscriptionNotFoundError"


def test_fastapi_supervisor_run_route_executes_through_injected_adapter(tmp_path):
    db_path = tmp_path / "runtime.sqlite3"
    worktree = tmp_path / "worktree"
    worktree.mkdir()
    adapter = FakeAgentAdapter(
        feedback=[("working", {"step": 1})],
        result={"text": "completed"},
    )
    app = create_app(db_path, adapter=adapter)

    with TestClient(app) as client:
        agent_id = client.post("/agents", json={"name": "worker"}).json()["result"]["agent_id"]
        client.post(f"/agents/{agent_id}/configure", json={})
        client.post(f"/agents/{agent_id}/activate", json={})

        task_id = client.post(
            "/tasks",
            json={"agent_id": agent_id, "title": "do the work"},
        ).json()["result"]["task_id"]
        resource_id = client.post(
            "/resources",
            json={"kind": "worktree", "locator": str(worktree)},
        ).json()["result"]["resource_id"]
        client.post(
            f"/resources/{resource_id}/claims",
            json={"task_id": task_id},
        )

        executed = client.post(f"/tasks/{task_id}/run")

        assert executed.status_code == 200
        assert executed.json()["task_id"] == task_id
        assert executed.json()["state"] == "succeeded"
        assert executed.json()["result"] == {"text": "completed"}

        shown = client.get(f"/tasks/{task_id}")
        assert shown.json()["state"] == "succeeded"
        assert shown.json()["result"] == {"text": "completed"}


def test_fastapi_supervisor_cancel_route_commits_cancelled_state(tmp_path):
    db_path = tmp_path / "runtime.sqlite3"
    worktree = tmp_path / "worktree"
    worktree.mkdir()

    with RuntimeCore(db_path) as runtime:
        agent_id = runtime.create_agent(
            command_id="agent-create",
            name="worker",
        ).result["agent_id"]
        runtime.configure_agent(command_id="agent-configure", agent_id=agent_id)
        runtime.activate_agent(command_id="agent-activate", agent_id=agent_id)
        task_id = runtime.create_task(
            command_id="task-create",
            agent_id=agent_id,
            title="cancel me",
        ).result["task_id"]
        resource_id = runtime.create_resource(
            command_id="resource-create",
            kind="worktree",
            locator=str(worktree),
        ).result["resource_id"]
        runtime.claim_resource(
            command_id="claim",
            resource_id=resource_id,
            owner_task_id=task_id,
        )
        runtime.start_task(command_id="prestart", task_id=task_id)

    adapter = FakeAgentAdapter(feedback=[], result={"text": "unused"})
    app = create_app(db_path, adapter=adapter)

    with TestClient(app) as client:
        cancelled = client.post(f"/tasks/{task_id}/cancel")

        assert cancelled.status_code == 200
        assert cancelled.json()["task_id"] == task_id
        assert cancelled.json()["state"] == "cancelled"

        shown = client.get(f"/tasks/{task_id}")
        assert shown.json()["state"] == "cancelled"


def test_fastapi_task_provision_and_abandon_are_runtime_core_backed(tmp_path):
    db_path = tmp_path / "runtime.sqlite3"
    worktree = tmp_path / "provision-worktree"
    worktree.mkdir()

    app = create_app(db_path)
    with TestClient(app) as client:
        goal = client.post(
            "/goals",
            json={
                "title": "Provision from product intent",
                "acceptance_criteria": "Task is runnable without manual runtime wiring.",
            },
        )
        assert goal.status_code == 200
        goal_id = goal.json()["result"]["goal_id"]

        provisioned = client.post(
            "/tasks/provision",
            json={
                "command_id": "api-provision-task",
                "goal_id": goal_id,
                "title": "prepare bounded implementation",
                "worktree_locator": str(worktree),
            },
        )
        assert provisioned.status_code == 200
        result = provisioned.json()["result"]
        task_id = result["task_id"]
        assert result["goal_id"] == goal_id
        assert result["state"] == "pending"
        assert result["default_agent_created"] is True

        agents = client.get("/agents")
        assert agents.status_code == 200
        assert len(agents.json()) == 1
        assert agents.json()[0]["name"] == "Local Agent"
        assert agents.json()[0]["state"] == "active"

        shown = client.get(f"/tasks/{task_id}")
        assert shown.status_code == 200
        assert shown.json()["state"] == "pending"
        assert shown.json()["agent_id"] == result["agent_id"]

        binding = client.get(f"/tasks/{task_id}/worktree")
        assert binding.status_code == 200
        assert binding.json()["task_id"] == task_id
        assert binding.json()["resource_id"] == result["resource_id"]
        assert binding.json()["claim_id"] == result["claim_id"]
        assert binding.json()["locator"] == result["worktree_locator"]

        abandoned = client.post(
            f"/tasks/{task_id}/abandon",
            json={"command_id": "api-abandon-task"},
        )
        assert abandoned.status_code == 200
        assert abandoned.json()["task_id"] == task_id
        assert abandoned.json()["state"] == "cancelled"
        assert abandoned.json()["evidence_observation_id"] is None

        shown = client.get(f"/tasks/{task_id}")
        assert shown.json()["state"] == "cancelled"


def test_fastapi_reconcile_route_delegates_to_runtime_core_and_rejects_stale_incarnation(
    tmp_path,
):
    db_path = tmp_path / "runtime.sqlite3"
    worktree = tmp_path / "worktree"
    worktree.mkdir()

    with RuntimeCore(db_path) as runtime:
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

    app = create_app(db_path)
    with TestClient(app) as client:
        stale = client.post(
            f"/tasks/{task_id}/reconcile",
            json={
                "incarnation_id": "inc_stale",
                "external_effect_quiescent": True,
                "reason": "stale operator view",
            },
        )
        assert stale.status_code == 409
        assert stale.json()["detail"]["code"] == "EvidenceError"

        rejected = client.post(
            f"/tasks/{task_id}/reconcile",
            json={
                "incarnation_id": incarnation_id,
                "external_effect_quiescent": False,
                "reason": "not safe",
            },
        )
        assert rejected.status_code == 422

        reconciled = client.post(
            f"/tasks/{task_id}/reconcile",
            json={
                "command_id": "api-reconcile",
                "incarnation_id": incarnation_id,
                "external_effect_quiescent": True,
                "reason": "  provider identity lost; external process verified stopped  ",
            },
        )
        assert reconciled.status_code == 200
        assert reconciled.json()["task_id"] == task_id
        assert reconciled.json()["state"] == "failed"

        shown = client.get(f"/tasks/{task_id}")
        assert shown.json()["state"] == "failed"


def test_fastapi_can_mount_built_mission_control_without_shadowing_api(tmp_path):
    ui_dir = tmp_path / "frontend-dist"
    assets = ui_dir / "assets"
    assets.mkdir(parents=True)
    (ui_dir / "index.html").write_text("<h1>Mission Control</h1>", encoding="utf-8")
    (assets / "app.js").write_text("console.log('mission-control')", encoding="utf-8")

    app = create_app(tmp_path / "runtime.sqlite3", ui_dir=ui_dir)

    with TestClient(app) as client:
        health = client.get("/health")
        assert health.status_code == 200
        assert health.json() == {"ready": True, "schema_version": 3}

        root = client.get("/")
        assert root.status_code == 200
        assert "Mission Control" in root.text

        asset = client.get("/assets/app.js")
        assert asset.status_code == 200
        assert "mission-control" in asset.text

    assert "/" not in app.openapi()["paths"]


def test_openapi_has_execution_and_reconciliation_routes_but_no_direct_terminal_routes(
    tmp_path,
):
    app = create_app(tmp_path / "runtime.sqlite3")
    paths = app.openapi()["paths"]

    assert "/tasks/provision" in paths
    assert "/tasks/{task_id}/abandon" in paths
    assert "/tasks/{task_id}/run" in paths
    assert "/tasks/{task_id}/cancel" in paths
    assert "/tasks/{task_id}/reconcile" in paths
    assert "/tasks/{task_id}/feedback" in paths
    assert "get" in paths["/tasks/{task_id}/feedback"]

    reconcile_schema = paths["/tasks/{task_id}/reconcile"]["post"]["requestBody"]["content"][
        "application/json"
    ]["schema"]
    assert "$ref" in reconcile_schema

    forbidden_fragments = (
        "/start",
        "/succeed",
        "/fail",
        "/cancel-confirm",
    )
    for path in paths:
        assert not any(fragment in path for fragment in forbidden_fragments)
