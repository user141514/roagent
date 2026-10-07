"""FastAPI transport adapter over the authoritative Runtime Core."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated, Any, Literal
from uuid import uuid4

from fastapi import FastAPI, HTTPException, Request
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, StringConstraints

from .runtime_core.errors import (
    AgentNotFoundError,
    ArtifactNotFoundError,
    GoalNotFoundError,
    LeaseNotFoundError,
    ObservationNotFoundError,
    ResourceNotFoundError,
    RuntimeCoreError,
    RuntimeInvariantError,
    SubscriptionNotFoundError,
    TaskNotFoundError,
    TopicDeliveryNotFoundError,
    TopicMessageNotFoundError,
    TopicNotFoundError,
)
from .runtime_core.models import (
    ActionTask,
    Artifact,
    ChannelDurability,
    ChannelHistory,
    ChannelPolicy,
    ChannelReliability,
    CommandReceipt,
    Event,
    Goal,
    KnownWorktree,
    LivelinessLease,
    ManagedAgent,
    Observation,
    TaskFeedback,
    Topic,
    TopicDelivery,
    TopicMessage,
    TopicSubscription,
)
from .runtime_core.runtime import RuntimeCore
from .supervisor.adapter import AgentAdapter
from .supervisor.codex_adapter import CodexExecAdapter
from .supervisor.supervisor import Supervisor


class CommandRequest(BaseModel):
    command_id: str | None = None


class AgentCreateRequest(CommandRequest):
    name: str


class GoalCreateRequest(CommandRequest):
    title: str
    acceptance_criteria: str


class ArtifactCreateRequest(CommandRequest):
    task_id: str
    name: str
    kind: str
    locator: str


class TaskCreateRequest(CommandRequest):
    agent_id: str
    title: str
    goal_id: str | None = None


class TaskProvisionRequest(CommandRequest):
    goal_id: str
    title: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
    worktree_locator: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
    agent_id: str | None = None


class TaskReconcileRequest(CommandRequest):
    incarnation_id: Annotated[str, StringConstraints(min_length=1)]
    external_effect_quiescent: Literal[True]
    reason: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


class ResourceCreateRequest(CommandRequest):
    kind: str
    locator: str


class ResourceClaimRequest(CommandRequest):
    task_id: str


class TopicCreateRequest(CommandRequest):
    name: str
    payload_schema: str
    reliability: ChannelReliability
    durability: ChannelDurability
    history: ChannelHistory
    depth: int
    ttl_seconds: float | None = None
    deadline_seconds: float | None = None


class TopicSubscriptionCreateRequest(CommandRequest):
    subscriber_agent_id: str


class TopicPublishRequest(CommandRequest):
    payload: dict[str, Any]


class TopicDeliveryAckRequest(CommandRequest):
    subscriber_agent_id: str


class CommandReceiptView(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    command_id: str
    status: str
    replayed: bool
    result: dict[str, Any]


class AgentView(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    agent_id: str
    name: str
    state: str
    created_at: str
    updated_at: str


class GoalView(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    goal_id: str
    title: str
    acceptance_criteria: str
    created_at: str


class ArtifactView(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    artifact_id: str
    task_id: str
    name: str
    kind: str
    locator: str
    created_at: str


class TaskView(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    task_id: str
    agent_id: str
    goal_id: str | None
    title: str
    state: str
    incarnation_id: str | None
    result: dict[str, Any] | None
    evidence_observation_id: str | None
    created_at: str
    updated_at: str


class TaskFeedbackView(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    feedback_id: str
    task_id: str
    sequence: int
    message: str
    payload: dict[str, Any]
    created_at: str


class TaskEvidenceView(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    observation_id: str
    classification: str
    source: str
    kind: str
    subject_id: str
    incarnation_id: str | None
    value: dict[str, Any]
    observed_at: str


class ChannelPolicyView(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    reliability: ChannelReliability
    durability: ChannelDurability
    history: ChannelHistory
    depth: int
    ttl_seconds: float | None
    deadline_seconds: float | None


class KnownWorktreeView(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    resource_id: str
    locator: str
    created_at: str
    last_used_at: str
    active_task_id: str | None


class ResourceBindingView(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    claim_id: str
    resource_id: str
    task_id: str
    generation: int
    kind: str
    locator: str
    acquired_at: str


class TopicView(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    topic_id: str
    name: str
    payload_schema: str
    policy: ChannelPolicyView
    created_at: str


class TopicSubscriptionView(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    subscription_id: str
    topic_id: str
    subscriber_agent_id: str
    created_at: str
    removed_at: str | None


class TopicMessageView(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    message_id: str
    topic_id: str
    payload: dict[str, Any]
    published_at: str


class TopicDeliveryView(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    delivery_id: str
    message_id: str
    subscriber_agent_id: str
    created_at: str
    acknowledged_at: str | None


class TopicDeadlineView(BaseModel):
    topic_id: str
    missed: bool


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
    ArtifactNotFoundError,
    GoalNotFoundError,
    TaskNotFoundError,
    ResourceNotFoundError,
    LeaseNotFoundError,
    ObservationNotFoundError,
    SubscriptionNotFoundError,
    TopicDeliveryNotFoundError,
    TopicMessageNotFoundError,
    TopicNotFoundError,
)


def _command_id(value: str | None) -> str:
    return value or f"api:{uuid4().hex}"


def _runtime(request: Request) -> RuntimeCore:
    return request.app.state.runtime


def _receipt(value: CommandReceipt) -> CommandReceiptView:
    return CommandReceiptView.model_validate(value)


def _agent(value: ManagedAgent) -> AgentView:
    return AgentView.model_validate(value)


def _goal(value: Goal) -> GoalView:
    return GoalView.model_validate(value)


def _artifact(value: Artifact) -> ArtifactView:
    return ArtifactView.model_validate(value)


def _task(value: ActionTask) -> TaskView:
    return TaskView.model_validate(value)


def _task_feedback(value: TaskFeedback) -> TaskFeedbackView:
    return TaskFeedbackView.model_validate(value)


def _task_evidence(value: Observation) -> TaskEvidenceView:
    return TaskEvidenceView.model_validate(value)


def _known_worktree(value: KnownWorktree) -> KnownWorktreeView:
    return KnownWorktreeView.model_validate(value)


def _topic(value: Topic) -> TopicView:
    return TopicView.model_validate(value)


def _subscription(value: TopicSubscription) -> TopicSubscriptionView:
    return TopicSubscriptionView.model_validate(value)


def _message(value: TopicMessage) -> TopicMessageView:
    return TopicMessageView.model_validate(value)


def _delivery(value: TopicDelivery) -> TopicDeliveryView:
    return TopicDeliveryView.model_validate(value)


def _lease(value: LivelinessLease) -> LeaseView:
    return LeaseView.model_validate(value)


def _event(value: Event) -> EventView:
    return EventView.model_validate(value)


def create_app(
    db_path: str | Path,
    *,
    adapter: AgentAdapter | None = None,
    ui_dir: str | Path | None = None,
) -> FastAPI:
    db_path = Path(db_path)
    ui_path = Path(ui_dir) if ui_dir is not None else None

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        runtime = RuntimeCore(db_path)
        execution_adapter = adapter if adapter is not None else CodexExecAdapter()
        app.state.runtime = runtime
        app.state.supervisor = Supervisor(
            runtime=runtime,
            adapter=execution_adapter,
        )
        try:
            yield
        finally:
            runtime.close()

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

    @app.get("/agents", response_model=list[AgentView])
    async def list_agents(request: Request) -> list[AgentView]:
        return [_agent(item) for item in _runtime(request).list_agents()]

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

    @app.get("/agents/{agent_id}", response_model=AgentView)
    async def get_agent(agent_id: str, request: Request) -> AgentView:
        return _agent(_runtime(request).get_agent(agent_id))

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

    @app.post("/goals", response_model=CommandReceiptView)
    async def create_goal(
        body: GoalCreateRequest,
        request: Request,
    ) -> CommandReceiptView:
        return _receipt(
            _runtime(request).create_goal(
                command_id=_command_id(body.command_id),
                title=body.title,
                acceptance_criteria=body.acceptance_criteria,
            )
        )

    @app.get("/goals", response_model=list[GoalView])
    async def list_goals(request: Request) -> list[GoalView]:
        return [_goal(item) for item in _runtime(request).list_goals()]

    @app.get("/goals/{goal_id}", response_model=GoalView)
    async def get_goal(goal_id: str, request: Request) -> GoalView:
        return _goal(_runtime(request).get_goal(goal_id))

    @app.get("/goals/{goal_id}/tasks", response_model=list[TaskView])
    async def list_goal_tasks(goal_id: str, request: Request) -> list[TaskView]:
        return [_task(item) for item in _runtime(request).list_goal_tasks(goal_id)]

    @app.get("/worktrees", response_model=list[KnownWorktreeView])
    async def list_known_worktrees(request: Request) -> list[KnownWorktreeView]:
        return [_known_worktree(item) for item in _runtime(request).list_known_worktrees()]

    @app.get("/artifacts", response_model=list[ArtifactView])
    async def list_artifacts(request: Request) -> list[ArtifactView]:
        return [_artifact(item) for item in _runtime(request).list_artifacts()]

    @app.post("/artifacts", response_model=CommandReceiptView)
    async def create_artifact(
        body: ArtifactCreateRequest,
        request: Request,
    ) -> CommandReceiptView:
        return _receipt(
            _runtime(request).create_artifact(
                command_id=_command_id(body.command_id),
                task_id=body.task_id,
                name=body.name,
                kind=body.kind,
                locator=body.locator,
            )
        )

    @app.get("/artifacts/{artifact_id}", response_model=ArtifactView)
    async def get_artifact(artifact_id: str, request: Request) -> ArtifactView:
        return _artifact(_runtime(request).get_artifact(artifact_id))

    @app.get("/tasks/{task_id}/artifacts", response_model=list[ArtifactView])
    async def list_task_artifacts(task_id: str, request: Request) -> list[ArtifactView]:
        return [_artifact(item) for item in _runtime(request).list_task_artifacts(task_id)]

    @app.get("/tasks", response_model=list[TaskView])
    async def list_tasks(request: Request) -> list[TaskView]:
        return [_task(item) for item in _runtime(request).list_tasks()]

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
                goal_id=body.goal_id,
            )
        )

    @app.post("/tasks/provision", response_model=CommandReceiptView)
    async def provision_task(
        body: TaskProvisionRequest,
        request: Request,
    ) -> CommandReceiptView:
        return _receipt(
            _runtime(request).provision_task(
                command_id=_command_id(body.command_id),
                goal_id=body.goal_id,
                title=body.title,
                worktree_locator=body.worktree_locator,
                agent_id=body.agent_id,
            )
        )

    @app.get("/tasks/{task_id}", response_model=TaskView)
    async def get_task(task_id: str, request: Request) -> TaskView:
        return _task(_runtime(request).get_task(task_id))

    @app.get("/tasks/{task_id}/worktree", response_model=ResourceBindingView)
    async def get_task_worktree(task_id: str, request: Request) -> ResourceBindingView:
        return ResourceBindingView.model_validate(
            _runtime(request).get_task_worktree_binding(task_id)
        )

    @app.get("/tasks/{task_id}/feedback", response_model=list[TaskFeedbackView])
    async def list_task_feedback(
        task_id: str,
        request: Request,
    ) -> list[TaskFeedbackView]:
        return [
            _task_feedback(item)
            for item in _runtime(request).list_task_feedback(task_id)
        ]

    @app.get(
        "/tasks/{task_id}/evidence",
        response_model=TaskEvidenceView | None,
    )
    async def get_task_evidence(
        task_id: str,
        request: Request,
    ) -> TaskEvidenceView | None:
        evidence = _runtime(request).get_task_evidence(task_id)
        return _task_evidence(evidence) if evidence is not None else None

    @app.post("/tasks/{task_id}/abandon", response_model=TaskView)
    async def abandon_task(
        task_id: str,
        body: CommandRequest,
        request: Request,
    ) -> TaskView:
        runtime = _runtime(request)
        runtime.abandon_pending_task(
            command_id=_command_id(body.command_id),
            task_id=task_id,
        )
        return _task(runtime.get_task(task_id))

    @app.post("/tasks/{task_id}/run", response_model=TaskView)
    async def run_task(task_id: str, request: Request) -> TaskView:
        supervisor: Supervisor = request.app.state.supervisor
        await supervisor.run_task(task_id)
        return _task(_runtime(request).get_task(task_id))

    @app.post("/tasks/{task_id}/cancel", response_model=TaskView)
    async def cancel_task(task_id: str, request: Request) -> TaskView:
        supervisor: Supervisor = request.app.state.supervisor
        await supervisor.cancel_task(task_id)
        return _task(_runtime(request).get_task(task_id))

    @app.post("/tasks/{task_id}/reconcile", response_model=TaskView)
    async def reconcile_task(
        task_id: str,
        body: TaskReconcileRequest,
        request: Request,
    ) -> TaskView:
        runtime = _runtime(request)
        runtime.reconcile_stranded_task(
            command_id=_command_id(body.command_id),
            task_id=task_id,
            incarnation_id=body.incarnation_id,
            external_effect_quiescent=body.external_effect_quiescent,
            reason=body.reason,
        )
        return _task(runtime.get_task(task_id))

    @app.get("/topics", response_model=list[TopicView])
    async def list_topics(request: Request) -> list[TopicView]:
        return [_topic(item) for item in _runtime(request).list_topics()]

    @app.post("/topics", response_model=CommandReceiptView)
    async def create_topic(
        body: TopicCreateRequest,
        request: Request,
    ) -> CommandReceiptView:
        policy = ChannelPolicy(
            reliability=body.reliability,
            durability=body.durability,
            history=body.history,
            depth=body.depth,
            ttl_seconds=body.ttl_seconds,
            deadline_seconds=body.deadline_seconds,
        )
        return _receipt(
            _runtime(request).create_topic(
                command_id=_command_id(body.command_id),
                name=body.name,
                payload_schema=body.payload_schema,
                policy=policy,
            )
        )

    @app.get("/topics/{topic_id}", response_model=TopicView)
    async def get_topic(topic_id: str, request: Request) -> TopicView:
        return _topic(_runtime(request).get_topic(topic_id))

    @app.post("/topics/{topic_id}/subscriptions", response_model=CommandReceiptView)
    async def subscribe_topic(
        topic_id: str,
        body: TopicSubscriptionCreateRequest,
        request: Request,
    ) -> CommandReceiptView:
        return _receipt(
            _runtime(request).subscribe_topic(
                command_id=_command_id(body.command_id),
                topic_id=topic_id,
                subscriber_agent_id=body.subscriber_agent_id,
            )
        )

    @app.get(
        "/topics/{topic_id}/subscriptions",
        response_model=list[TopicSubscriptionView],
    )
    async def list_topic_subscriptions(
        topic_id: str,
        request: Request,
        active_only: bool = True,
    ) -> list[TopicSubscriptionView]:
        return [
            _subscription(item)
            for item in _runtime(request).list_topic_subscriptions(
                topic_id,
                active_only=active_only,
            )
        ]

    @app.post(
        "/subscriptions/{subscription_id}/remove",
        response_model=CommandReceiptView,
    )
    async def unsubscribe_topic(
        subscription_id: str,
        body: CommandRequest,
        request: Request,
    ) -> CommandReceiptView:
        return _receipt(
            _runtime(request).unsubscribe_topic(
                command_id=_command_id(body.command_id),
                subscription_id=subscription_id,
            )
        )

    @app.post("/topics/{topic_id}/messages", response_model=CommandReceiptView)
    async def publish_topic(
        topic_id: str,
        body: TopicPublishRequest,
        request: Request,
    ) -> CommandReceiptView:
        return _receipt(
            _runtime(request).publish_topic(
                command_id=_command_id(body.command_id),
                topic_id=topic_id,
                payload=body.payload,
            )
        )

    @app.get("/topics/{topic_id}/retained", response_model=list[TopicMessageView])
    async def retained_topic_messages(
        topic_id: str,
        request: Request,
    ) -> list[TopicMessageView]:
        return [
            _message(item)
            for item in _runtime(request).list_retained_topic_messages(topic_id)
        ]

    @app.get("/topics/{topic_id}/deadline", response_model=TopicDeadlineView)
    async def topic_deadline(
        topic_id: str,
        request: Request,
    ) -> TopicDeadlineView:
        return TopicDeadlineView(
            topic_id=topic_id,
            missed=_runtime(request).is_topic_deadline_missed(topic_id),
        )

    @app.get(
        "/agents/{agent_id}/pending-topic-deliveries",
        response_model=list[TopicDeliveryView],
    )
    async def pending_topic_deliveries(
        agent_id: str,
        request: Request,
    ) -> list[TopicDeliveryView]:
        return [
            _delivery(item)
            for item in _runtime(request).list_pending_topic_deliveries(agent_id)
        ]

    @app.post(
        "/topic-deliveries/{delivery_id}/acknowledge",
        response_model=CommandReceiptView,
    )
    async def acknowledge_topic_delivery(
        delivery_id: str,
        body: TopicDeliveryAckRequest,
        request: Request,
    ) -> CommandReceiptView:
        return _receipt(
            _runtime(request).acknowledge_topic_delivery(
                command_id=_command_id(body.command_id),
                delivery_id=delivery_id,
                subscriber_agent_id=body.subscriber_agent_id,
            )
        )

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

    if ui_path is not None:
        app.mount("/", StaticFiles(directory=ui_path, html=True), name="mission-control")

    return app
