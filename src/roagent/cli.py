"""Thin command-line adapter over the authoritative Runtime Core."""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import asdict
from pathlib import Path
from typing import Any
from uuid import uuid4

from .runtime_core.runtime import RuntimeCore


def _command_id(value: str | None) -> str:
    return value or f"cli:{uuid4().hex}"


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

    task = sub.add_parser("task")
    task_sub = task.add_subparsers(dest="action", required=True)

    create_task = task_sub.add_parser("create")
    create_task.add_argument("--agent-id", required=True)
    create_task.add_argument("--title", required=True)
    create_task.add_argument("--command-id")

    show_task = task_sub.add_parser("show")
    show_task.add_argument("--task-id", required=True)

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

    lease = sub.add_parser("lease")
    lease_sub = lease.add_subparsers(dest="action", required=True)
    show_lease = lease_sub.add_parser("show")
    show_lease.add_argument("--lease-id", required=True)

    events = sub.add_parser("events")
    events.add_argument("--aggregate-id")

    serve = sub.add_parser("serve")
    serve.add_argument("--host", default="127.0.0.1")
    serve.add_argument("--port", type=int, default=8000)

    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)

    if args.group == "serve":
        import uvicorn

        from .api import create_app

        uvicorn.run(
            create_app(args.db),
            host=args.host,
            port=args.port,
        )
        return 0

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
            else:
                result = runtime.activate_agent(
                    command_id=_command_id(args.command_id),
                    agent_id=args.agent_id,
                )
            _emit(result)
            return 0

        if args.group == "task":
            if args.action == "create":
                result = runtime.create_task(
                    command_id=_command_id(args.command_id),
                    agent_id=args.agent_id,
                    title=args.title,
                )
            else:
                result = runtime.get_task(args.task_id)
            _emit(result)
            return 0

        if args.group == "resource":
            if args.action == "create":
                result = runtime.create_resource(
                    command_id=_command_id(args.command_id),
                    kind=args.kind,
                    locator=args.locator,
                )
            else:
                result = runtime.claim_resource(
                    command_id=_command_id(args.command_id),
                    resource_id=args.resource_id,
                    owner_task_id=args.task_id,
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
