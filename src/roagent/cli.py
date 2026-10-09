"""Thin command-line adapter over the authoritative Runtime Core."""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import asdict
from pathlib import Path
from typing import Any
from uuid import uuid4

from .runtime_core.models import (
    ChannelDurability,
    ChannelHistory,
    ChannelPolicy,
    ChannelReliability,
)
from .runtime_core.runtime import RuntimeCore


def _command_id(value: str | None) -> str:
    return value or f"cli:{uuid4().hex}"


def _parse_json_object(value: str) -> dict[str, Any]:
    parsed = json.loads(value)
    if not isinstance(parsed, dict):
        raise ValueError("JSON payload must be an object")
    return parsed


def _channel_policy(args: argparse.Namespace) -> ChannelPolicy:
    return ChannelPolicy(
        reliability=ChannelReliability(args.reliability),
        durability=ChannelDurability(args.durability),
        history=ChannelHistory(args.history),
        depth=args.depth,
        ttl_seconds=args.ttl_seconds,
        deadline_seconds=args.deadline_seconds,
    )


def _emit(value: Any) -> None:
    if hasattr(value, "__dataclass_fields__"):
        value = asdict(value)
    elif isinstance(value, list):
        value = [asdict(item) if hasattr(item, "__dataclass_fields__") else item for item in value]
    print(json.dumps(value, ensure_ascii=False, sort_keys=True))


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="roagent")
    parser.add_argument(
        "--db",
        type=Path,
        default=Path(".roagent/runtime.sqlite3"),
        help="Runtime Core SQLite path",
    )
    sub = parser.add_subparsers(dest="group", required=True)

    agent = sub.add_parser("agent")
    agent_sub = agent.add_subparsers(dest="action", required=True)

    create_agent = agent_sub.add_parser("create")
    create_agent.add_argument("--name", required=True)
    create_agent.add_argument("--command-id")

    for action in ("configure", "activate"):
        command = agent_sub.add_parser(action)
        command.add_argument("--agent-id", required=True)
        command.add_argument("--command-id")

    show_agent = agent_sub.add_parser("show")
    show_agent.add_argument("--agent-id", required=True)
    agent_sub.add_parser("list")

    task = sub.add_parser("task")
    task_sub = task.add_subparsers(dest="action", required=True)

    create_task = task_sub.add_parser("create")
    create_task.add_argument("--agent-id", required=True)
    create_task.add_argument("--goal-id")
    create_task.add_argument("--title", required=True)
    create_task.add_argument("--command-id")

    provision_task = task_sub.add_parser("provision")
    provision_task.add_argument("--goal-id", required=True)
    provision_task.add_argument("--title", required=True)
    provision_task.add_argument("--worktree-locator", required=True)
    provision_task.add_argument("--agent-id")
    provision_task.add_argument("--command-id")

    abandon_task = task_sub.add_parser("abandon")
    abandon_task.add_argument("--task-id", required=True)
    abandon_task.add_argument("--command-id")

    show_task = task_sub.add_parser("show")
    show_task.add_argument("--task-id", required=True)
    task_sub.add_parser("list")

    task_feedback = task_sub.add_parser("feedback")
    task_feedback.add_argument("--task-id", required=True)

    task_evidence = task_sub.add_parser("evidence")
    task_evidence.add_argument("--task-id", required=True)

    reconcile_task = task_sub.add_parser("reconcile")
    reconcile_task.add_argument("--task-id", required=True)
    reconcile_task.add_argument("--incarnation-id", required=True)
    reconcile_task.add_argument(
        "--confirm-external-quiescent",
        action="store_true",
        required=True,
    )
    reconcile_task.add_argument("--reason", required=True)
    reconcile_task.add_argument("--command-id")

    goal = sub.add_parser("goal")
    goal_sub = goal.add_subparsers(dest="action", required=True)

    create_goal = goal_sub.add_parser("create")
    create_goal.add_argument("--title", required=True)
    create_goal.add_argument("--acceptance-criteria", required=True)
    create_goal.add_argument("--command-id")

    show_goal = goal_sub.add_parser("show")
    show_goal.add_argument("--goal-id", required=True)

    goal_sub.add_parser("list")

    goal_tasks = goal_sub.add_parser("tasks")
    goal_tasks.add_argument("--goal-id", required=True)

    artifact = sub.add_parser("artifact")
    artifact_sub = artifact.add_subparsers(dest="action", required=True)

    create_artifact = artifact_sub.add_parser("create")
    create_artifact.add_argument("--task-id", required=True)
    create_artifact.add_argument("--name", required=True)
    create_artifact.add_argument("--kind", required=True)
    create_artifact.add_argument("--locator", required=True)
    create_artifact.add_argument("--command-id")

    show_artifact = artifact_sub.add_parser("show")
    show_artifact.add_argument("--artifact-id", required=True)
    artifact_sub.add_parser("list")

    task_artifacts = artifact_sub.add_parser("task")
    task_artifacts.add_argument("--task-id", required=True)

    resource = sub.add_parser("resource")
    resource_sub = resource.add_subparsers(dest="action", required=True)

    create_resource = resource_sub.add_parser("create")
    create_resource.add_argument("--kind", required=True)
    create_resource.add_argument("--locator", required=True)
    create_resource.add_argument("--command-id")

    claim_resource = resource_sub.add_parser("claim")
    claim_resource.add_argument("--resource-id", required=True)
    claim_resource.add_argument("--task-id", required=True)
    claim_resource.add_argument("--command-id")
    resource_sub.add_parser("worktrees")

    lease = sub.add_parser("lease")
    lease_sub = lease.add_subparsers(dest="action", required=True)
    show_lease = lease_sub.add_parser("show")
    show_lease.add_argument("--lease-id", required=True)

    topic = sub.add_parser("topic")
    topic_sub = topic.add_subparsers(dest="action", required=True)

    create_topic = topic_sub.add_parser("create")
    create_topic.add_argument("--name", required=True)
    create_topic.add_argument("--payload-schema", required=True)
    create_topic.add_argument(
        "--reliability",
        choices=[item.value for item in ChannelReliability],
        required=True,
    )
    create_topic.add_argument(
        "--durability",
        choices=[item.value for item in ChannelDurability],
        required=True,
    )
    create_topic.add_argument(
        "--history",
        choices=[item.value for item in ChannelHistory],
        required=True,
    )
    create_topic.add_argument("--depth", type=int, required=True)
    create_topic.add_argument("--ttl-seconds", type=float)
    create_topic.add_argument("--deadline-seconds", type=float)
    create_topic.add_argument("--command-id")

    show_topic = topic_sub.add_parser("show")
    show_topic.add_argument("--topic-id", required=True)
    topic_sub.add_parser("list")

    subscribe_topic = topic_sub.add_parser("subscribe")
    subscribe_topic.add_argument("--topic-id", required=True)
    subscribe_topic.add_argument("--agent-id", required=True)
    subscribe_topic.add_argument("--command-id")

    unsubscribe_topic = topic_sub.add_parser("unsubscribe")
    unsubscribe_topic.add_argument("--subscription-id", required=True)
    unsubscribe_topic.add_argument("--command-id")

    subscriptions = topic_sub.add_parser("subscriptions")
    subscriptions.add_argument("--topic-id", required=True)
    subscriptions.add_argument("--include-removed", action="store_true")

    publish_topic = topic_sub.add_parser("publish")
    publish_topic.add_argument("--topic-id", required=True)
    publish_topic.add_argument("--payload-json", required=True)
    publish_topic.add_argument("--command-id")

    retained = topic_sub.add_parser("retained")
    retained.add_argument("--topic-id", required=True)

    deadline = topic_sub.add_parser("deadline")
    deadline.add_argument("--topic-id", required=True)

    delivery = sub.add_parser("delivery")
    delivery_sub = delivery.add_subparsers(dest="action", required=True)

    pending = delivery_sub.add_parser("pending")
    pending.add_argument("--agent-id", required=True)

    ack = delivery_sub.add_parser("ack")
    ack.add_argument("--delivery-id", required=True)
    ack.add_argument("--agent-id", required=True)
    ack.add_argument("--command-id")

    events = sub.add_parser("events")
    events.add_argument("--aggregate-id")

    serve = sub.add_parser("serve")
    serve.add_argument("--host", default="127.0.0.1")
    serve.add_argument("--port", type=int, default=8000)
    serve.add_argument("--ui-dir", type=Path)

    launch = sub.add_parser("launch")
    launch.add_argument("--repo-root", type=Path, default=Path("."))

    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)

    if args.group == "serve":
        import uvicorn

        from .api import create_app

        uvicorn.run(
            create_app(args.db, ui_dir=args.ui_dir),
            host=args.host,
            port=args.port,
        )
        return 0

    if args.group == "launch":
        from .launcher import (
            launch_runtime,
            prepare_local_services,
            probe_mission_control_compatibility,
        )

        result = launch_runtime(
            repo_root=args.repo_root,
            db_path=args.db,
            ui_probe=lambda url: probe_mission_control_compatibility(
                url, repo_root=args.repo_root
            ),
            before_open=prepare_local_services,
        )
        return 0 if result.ok else 2

    with RuntimeCore(args.db) as runtime:
        if args.group == "agent":
            if args.action == "create":
                result = runtime.create_agent(
                    command_id=_command_id(args.command_id),
                    name=args.name,
                )
            elif args.action == "configure":
                result = runtime.configure_agent(
                    command_id=_command_id(args.command_id),
                    agent_id=args.agent_id,
                )
            elif args.action == "activate":
                result = runtime.activate_agent(
                    command_id=_command_id(args.command_id),
                    agent_id=args.agent_id,
                )
            elif args.action == "show":
                result = runtime.get_agent(args.agent_id)
            else:
                result = runtime.list_agents()
            _emit(result)
            return 0

        if args.group == "task":
            if args.action == "create":
                result = runtime.create_task(
                    command_id=_command_id(args.command_id),
                    agent_id=args.agent_id,
                    title=args.title,
                    goal_id=args.goal_id,
                )
            elif args.action == "provision":
                result = runtime.provision_task(
                    command_id=_command_id(args.command_id),
                    goal_id=args.goal_id,
                    title=args.title,
                    worktree_locator=args.worktree_locator,
                    agent_id=args.agent_id,
                )
            elif args.action == "abandon":
                result = runtime.abandon_pending_task(
                    command_id=_command_id(args.command_id),
                    task_id=args.task_id,
                )
            elif args.action == "reconcile":
                result = runtime.reconcile_stranded_task(
                    command_id=_command_id(args.command_id),
                    task_id=args.task_id,
                    incarnation_id=args.incarnation_id,
                    external_effect_quiescent=args.confirm_external_quiescent,
                    reason=args.reason,
                )
            elif args.action == "show":
                result = runtime.get_task(args.task_id)
            elif args.action == "feedback":
                result = runtime.list_task_feedback(args.task_id)
            elif args.action == "evidence":
                result = runtime.get_task_evidence(args.task_id)
            else:
                result = runtime.list_tasks()
            _emit(result)
            return 0

        if args.group == "goal":
            if args.action == "create":
                result = runtime.create_goal(
                    command_id=_command_id(args.command_id),
                    title=args.title,
                    acceptance_criteria=args.acceptance_criteria,
                )
            elif args.action == "show":
                result = runtime.get_goal(args.goal_id)
            elif args.action == "list":
                result = runtime.list_goals()
            else:
                result = runtime.list_goal_tasks(args.goal_id)
            _emit(result)
            return 0

        if args.group == "artifact":
            if args.action == "create":
                result = runtime.create_artifact(
                    command_id=_command_id(args.command_id),
                    task_id=args.task_id,
                    name=args.name,
                    kind=args.kind,
                    locator=args.locator,
                )
            elif args.action == "show":
                result = runtime.get_artifact(args.artifact_id)
            elif args.action == "list":
                result = runtime.list_artifacts()
            else:
                result = runtime.list_task_artifacts(args.task_id)
            _emit(result)
            return 0

        if args.group == "resource":
            if args.action == "create":
                result = runtime.create_resource(
                    command_id=_command_id(args.command_id),
                    kind=args.kind,
                    locator=args.locator,
                )
            elif args.action == "claim":
                result = runtime.claim_resource(
                    command_id=_command_id(args.command_id),
                    resource_id=args.resource_id,
                    owner_task_id=args.task_id,
                )
            else:
                result = runtime.list_known_worktrees()
            _emit(result)
            return 0

        if args.group == "topic":
            if args.action == "create":
                result = runtime.create_topic(
                    command_id=_command_id(args.command_id),
                    name=args.name,
                    payload_schema=args.payload_schema,
                    policy=_channel_policy(args),
                )
            elif args.action == "show":
                result = runtime.get_topic(args.topic_id)
            elif args.action == "list":
                result = runtime.list_topics()
            elif args.action == "subscribe":
                result = runtime.subscribe_topic(
                    command_id=_command_id(args.command_id),
                    topic_id=args.topic_id,
                    subscriber_agent_id=args.agent_id,
                )
            elif args.action == "unsubscribe":
                result = runtime.unsubscribe_topic(
                    command_id=_command_id(args.command_id),
                    subscription_id=args.subscription_id,
                )
            elif args.action == "subscriptions":
                result = runtime.list_topic_subscriptions(
                    args.topic_id,
                    active_only=not args.include_removed,
                )
            elif args.action == "publish":
                result = runtime.publish_topic(
                    command_id=_command_id(args.command_id),
                    topic_id=args.topic_id,
                    payload=_parse_json_object(args.payload_json),
                )
            elif args.action == "retained":
                result = runtime.list_retained_topic_messages(args.topic_id)
            else:
                result = {
                    "topic_id": args.topic_id,
                    "missed": runtime.is_topic_deadline_missed(args.topic_id),
                }
            _emit(result)
            return 0

        if args.group == "delivery":
            if args.action == "pending":
                result = runtime.list_pending_topic_deliveries(args.agent_id)
            else:
                result = runtime.acknowledge_topic_delivery(
                    command_id=_command_id(args.command_id),
                    delivery_id=args.delivery_id,
                    subscriber_agent_id=args.agent_id,
                )
            _emit(result)
            return 0

        if args.group == "lease":
            _emit(runtime.get_liveliness_lease(args.lease_id))
            return 0

        if args.group == "events":
            _emit(runtime.list_events(aggregate_id=args.aggregate_id))
            return 0

    raise AssertionError("unreachable CLI command")


if __name__ == "__main__":
    sys.exit(main())
