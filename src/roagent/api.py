"""FastAPI transport adapter over the authoritative Runtime Core."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any
from uuid import uuid4

from fastapi import FastAPI, HTTPException, Request
from pydantic import BaseModel, ConfigDict

from .runtime_core.errors import (
    AgentNotFoundError,
    LeaseNotFoundError,
    ObservationNotFoundError,
    ResourceNotFoundError,
    RuntimeCoreError,
    RuntimeInvariantError,
    TaskNotFoundError,
)
from .runtime_core.models import (
    ActionTask,
    CommandReceipt,
    Event,
    LivelinessLease,
)
from .runtime_core.runtime import RuntimeCore


class CommandRequest(BaseModel):
    command_id: str | None = None


class AgentCreateRequest(CommandRequest):
    name: str


class TaskCreateRequest(CommandRequest):
    agent_id: str
    title: str


class ResourceCreateRequest(CommandRequest):
    kind: str
    locator: str


class ResourceClaimRequest(CommandRequest):
    task_id: str


class CommandReceiptView(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    command_id: str
    status: str
    replayed: bool
    result: dict[str, Any]


class TaskView(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    task_id: str
    agent_id: str
    title: str
    state: str
    incarnation_id: str | None
    result: dict[str, Any] | None
    evidence_observation_id: str | None
    created_at: str
    updated_at: str


class LeaseView(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    lease_id: str
    task_id: str
    holder_id: str
    incarnation_id: str
    acquired_at: str
    renewed_at: str
    expires_at: str
    released_at: str | None


class EventView(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    event_id: str
    event_type: str
    aggregate_type: str
    aggregate_id: str
    command_id: str
    causation_id: str | None
    correlation_id: str | None
    occurred_at: str
    payload: dict[str, Any]


class HealthView(BaseModel):
    ready: bool
    schema_version: int


_NOT_FOUND = (
    AgentNotFoundError,
    TaskNotFoundError,
    ResourceNotFoundError,
    LeaseNotFoundError,
    ObservationNotFoundError,
)


def _command_id(value: str | None) -> str:
    return value or f"api:{uuid4().hex}"


def _runtime(request: Request) -> RuntimeCore:
    return request.app.state.runtime


def _receipt(value: CommandReceipt) -> CommandReceiptView:
    return CommandReceiptView.model_validate(value)


def _task(value: ActionTask) -> TaskView:
    return TaskView.model_validate(value)


def _lease(value: LivelinessLease) -> LeaseView:
    return LeaseView.model_validate(value)


def _event(value: Event) -> EventView:
    return EventView.model_validate(value)


def create_app(db_path: str | Path) -> FastAPI:
    db_path = Path(db_path)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        app.state.runtime = RuntimeCore(db_path)
        try:
            yield
        finally:
            app.state.runtime.close()

    app = FastAPI(title="RoAgent Runtime API", version="0.1.0", lifespan=lifespan)

    @app.exception_handler(RuntimeCoreError)
    async def runtime_error_handler(
        request: Request,
        error: RuntimeCoreError,
    ) -> Any:
        del request
        if isinstance(error, _NOT_FOUND):
            status_code = 404
        elif isinstance(error, RuntimeInvariantError):
            status_code = 500
        else:
            status_code = 409
        raise HTTPException(
            status_code=status_code,
            detail={"code": type(error).__name__, "message": str(error)},
        )

    @app.get("/health", response_model=HealthView)
    async def health(request: Request) -> HealthView:
        runtime = _runtime(request)
        return HealthView(ready=True, schema_version=runtime.schema_version)

    @app.post("/agents", response_model=CommandReceiptView)
    async def create_agent(
        body: AgentCreateRequest,
        request: Request,
    ) -> CommandReceiptView:
        return _receipt(
            _runtime(request).create_agent(
                command_id=_command_id(body.command_id),
                name=body.name,
            )
        )

    @app.post("/agents/{agent_id}/configure", response_model=CommandReceiptView)
    async def configure_agent(
        agent_id: str,
        body: CommandRequest,
        request: Request,
    ) -> CommandReceiptView:
        return _receipt(
            _runtime(request).configure_agent(
                command_id=_command_id(body.command_id),
                agent_id=agent_id,
            )
        )

    @app.post("/agents/{agent_id}/activate", response_model=CommandReceiptView)
    async def activate_agent(
        agent_id: str,
        body: CommandRequest,
        request: Request,
    ) -> CommandReceiptView:
        return _receipt(
            _runtime(request).activate_agent(
                command_id=_command_id(body.command_id),
                agent_id=agent_id,
            )
        )

    @app.post("/tasks", response_model=CommandReceiptView)
    async def create_task(
        body: TaskCreateRequest,
        request: Request,
    ) -> CommandReceiptView:
        return _receipt(
            _runtime(request).create_task(
                command_id=_command_id(body.command_id),
                agent_id=body.agent_id,
                title=body.title,
            )
        )

    @app.get("/tasks/{task_id}", response_model=TaskView)
    async def get_task(task_id: str, request: Request) -> TaskView:
        return _task(_runtime(request).get_task(task_id))

    @app.post("/resources", response_model=CommandReceiptView)
    async def create_resource(
        body: ResourceCreateRequest,
        request: Request,
    ) -> CommandReceiptView:
        return _receipt(
            _runtime(request).create_resource(
                command_id=_command_id(body.command_id),
                kind=body.kind,
                locator=body.locator,
            )
        )

    @app.post("/resources/{resource_id}/claims", response_model=CommandReceiptView)
    async def claim_resource(
        resource_id: str,
        body: ResourceClaimRequest,
        request: Request,
    ) -> CommandReceiptView:
        return _receipt(
            _runtime(request).claim_resource(
                command_id=_command_id(body.command_id),
                resource_id=resource_id,
                owner_task_id=body.task_id,
            )
        )

    @app.get("/leases/{lease_id}", response_model=LeaseView)
    async def get_lease(lease_id: str, request: Request) -> LeaseView:
        return _lease(_runtime(request).get_liveliness_lease(lease_id))

    @app.get("/events", response_model=list[EventView])
    async def get_events(
        request: Request,
        aggregate_id: str | None = None,
    ) -> list[EventView]:
        return [
            _event(event)
            for event in _runtime(request).list_events(aggregate_id=aggregate_id)
        ]

    return app
