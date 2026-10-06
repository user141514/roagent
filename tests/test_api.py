from __future__ import annotations

from fastapi.testclient import TestClient

from roagent.api import create_app


def test_fastapi_adapter_builds_objects_and_returns_structured_state(tmp_path):
    app = create_app(tmp_path / "runtime.sqlite3")
    with TestClient(app) as client:
        health = client.get("/health")
        assert health.status_code == 200
        assert health.json()["ready"] is True
        assert health.json()["schema_version"] == 1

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


def test_openapi_has_no_direct_execution_or_terminal_evidence_routes(tmp_path):
    app = create_app(tmp_path / "runtime.sqlite3")
    paths = app.openapi()["paths"]

    forbidden_fragments = (
        "/start",
        "/succeed",
        "/fail",
        "/cancel-confirm",
    )
    for path in paths:
        assert not any(fragment in path for fragment in forbidden_fragments)
