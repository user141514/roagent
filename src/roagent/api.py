"""FastAPI transport adapter over the authoritative Runtime Core."""

from __future__ import annotations

import hashlib
import hmac
import os
import secrets
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated, Any, Literal
from urllib.parse import urlsplit
from uuid import uuid4

from fastapi import FastAPI, HTTPException, Request
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, StringConstraints

from .chat_credentials import ChatCredentials, CredentialError
from .chat_providers import codex_installed
from .chat_store import ChatError, ChatRuntime
from .codex_auth import CodexAuthError, CodexAuthManager
from .local_agents import discover_local_agents
from .local_git import observe_local_git
from .local_terminal import LocalTerminalManager, TerminalError
from .omp_rpc import OmpAuthManager, OmpRpcError
from .orca_inventory import observe_orca_inventory
from .orca_reaper_service import observe_standalone_heartbeat
from .orca_status import observe_orca_status
from .orca_worker_reaper import OrcaWorkerReaper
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
from .work_handoffs import HandoffError, WorkHandoffs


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


class LocalGitWorktreeView(BaseModel):
    path: str
    branch: str | None
    head: str | None
    bare: bool
    detached: bool


class LocalGitView(BaseModel):
    observed_at: str
    available: bool
    repository_root: str | None
    worktrees: list[LocalGitWorktreeView]
    reason: str | None


class CodexAccountStatusView(BaseModel):
    installed: bool
    status: Literal["logged_in", "not_logged_in", "unknown", "unavailable"]
    auth_mode: Literal["chatgpt", "api_key", "none", "unknown"]
    observed_at: str
    reason: str | None


class CodexLoginStateView(BaseModel):
    status: Literal["idle", "pending", "completed", "failed", "expired", "cancelled"]
    started_at: str | None
    reason: str | None


class CodexLoginStartedView(CodexLoginStateView):
    authorization_url: str


class ChatProviderAuthView(BaseModel):
    codex: CodexAccountStatusView
    login: CodexLoginStateView
    api_key_configured: bool
    api_key_source: str
    api_model: str


class CodexModelView(BaseModel):
    id: str
    display_name: str
    is_default: bool


class CodexModelsView(BaseModel):
    models: list[CodexModelView]
    observed_at: str
    truncated: bool


class OrcaWorkerWatchingView(BaseModel):
    dispatch_id: str
    worker_state: str
    age_seconds: int
    eligible_in_seconds: int
    eligible: bool


class OrcaWorkerReleaseView(BaseModel):
    dispatch_id: str
    state: str
    observed_at: str


class OrcaReaperStandaloneView(BaseModel):
    state: Literal["missing", "recent", "stale"]
    observed_at: str | None
    age_seconds: int | None


class OrcaWorkerReaperView(BaseModel):
    standalone_monitor: OrcaReaperStandaloneView | None = None
    blocked_attempts: int = 0
    needs_review: int = 0
    enabled: bool
    reachable: bool
    reason: str | None
    observed_at: str | None
    counts: dict[str, int]
    watching: list[OrcaWorkerWatchingView]
    last_release: OrcaWorkerReleaseView | None


class OmpProviderView(BaseModel):
    id: str
    name: str
    available: bool
    authenticated: bool


class OmpModelView(BaseModel):
    provider: str
    id: str


class OmpModelsView(BaseModel):
    current: OmpModelView | None
    models: list[OmpModelView]
    truncated: bool
    observed_at: str


class OmpAuthStatusView(BaseModel):
    installed: bool
    reachable: bool
    providers: list[OmpProviderView]
    observed_at: str
    reason: str | None


class OmpLoginStateView(BaseModel):
    status: Literal["idle", "pending", "completed", "failed", "expired", "cancelled"]
    provider_id: str | None
    started_at: str | None
    reason: str | None
    authorization_url: str | None
    input_title: str | None


class OmpLoginRequest(BaseModel):
    provider_id: Annotated[str, StringConstraints(min_length=1, max_length=80)]


class OmpInputRequest(BaseModel):
    value: Annotated[str, StringConstraints(min_length=1, max_length=8192)]


class ChatConfigView(BaseModel):
    # A running Python backend may be older than the dist/ bundle it serves.
    # New UI must check this runtime contract before dispatching OMP Native.
    omp_native_protocol_version: Literal[2] = 2
    native_chat_protocol_version: Literal[1] = 1
    # v2 fences the DeepSeek Anthropic path fix from old Python processes.
    api_chat_protocol_version: Literal[2] = 2
    # Source-turn handoff + idempotent operator-confirmed terminal creation.
    work_handoff_protocol_version: Literal[1] = 1
    model: str
    base_url: str
    api_protocol: Literal["responses", "chat_completions", "anthropic_messages"]
    api_key_configured: bool
    api_key_source: str
    api_key_persistence_supported: bool
    codex_installed: bool


class ChatConnectionCheckView(BaseModel):
    status: Literal[
        "connected", "not_configured", "unsupported_route",
        "authentication_failed", "rate_limited", "quota_exceeded",
        "network_unavailable", "provider_unavailable", "provider_failed",
        "model_not_listed", "protocol_mismatch",
    ]
    key_accepted: bool
    model_listed: bool
    suggested_models: list[str] = []
    available_models: list[str] = []


class ChatConfigUpdate(BaseModel):
    model: str | None = None
    base_url: str | None = None
    api_protocol: Literal["responses", "chat_completions", "anthropic_messages"] | None = None
    api_key: Annotated[str | None, StringConstraints(max_length=512)] = None
    clear_api_key: bool = False


class ChatConversationCreate(BaseModel):
    provider: Literal[
        "codex", "openai_api", "omp_cli", "omp_native", "native_agent", "api_agent"
    ] = "api_agent"
    request_id: Annotated[str | None, StringConstraints(min_length=8, max_length=128)] = None
    worktree: Annotated[str, StringConstraints(min_length=1, max_length=2048)]
    model_provider: Annotated[str | None, StringConstraints(max_length=80)] = None
    model_id: Annotated[str | None, StringConstraints(max_length=160)] = None


class ChatConversationView(BaseModel):
    id: str
    provider: str
    worktree: str
    title: str
    provider_thread: str | None
    model_provider: str | None = None
    model_id: str | None = None
    api_base_url: str | None = None
    api_protocol: str | None = None
    created_at: str
    updated_at: str


class ChatTurnRequest(BaseModel):
    request_id: Annotated[str, StringConstraints(min_length=8, max_length=128)]
    text: Annotated[str, StringConstraints(min_length=1, max_length=12000)]
    model_id: Annotated[str | None, StringConstraints(max_length=96)] = None
    execution_scope: Literal["workspace", "local_storage"] = "workspace"
    allow_delegation: bool = False


class ChatTurnView(BaseModel):
    id: str
    conversation_id: str
    request_id: str
    text: str
    reply: str
    status: str
    error_code: str | None = None
    model_id: str | None = None
    execution_scope: Literal["workspace", "local_storage"] = "workspace"
    allow_delegation: bool = False
    created_at: str
    updated_at: str


class ChatHistoryView(BaseModel):
    conversation: ChatConversationView
    turns: list[ChatTurnView]
    event_cursor: int = 0
    activity: list[dict[str, Any]] = []


class ChatEventView(BaseModel):
    seq: int
    conversation_id: str
    turn_id: str
    kind: str
    text: str
    created_at: str
    data: dict[str, Any] | None = None


class TerminalAccessView(BaseModel):
    token: str


class LocalAgentCLIView(BaseModel):
    name: Literal["codex", "claude", "orca"]
    label: str
    kind: Literal["coding_agent", "orchestrator"]
    detected: bool
    terminal_preset_supported: bool


class LocalAgentDiscoveryView(BaseModel):
    observed_at: str
    agents: list[LocalAgentCLIView]


class LocalRepoInspectRequest(BaseModel):
    path: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2048)]


class LocalTerminalCreate(BaseModel):
    worktree: Annotated[str, StringConstraints(min_length=1, max_length=2048)]
    preset: Literal["powershell", "codex", "claude"] = "powershell"
    cols: int = 100
    rows: int = 30
    # Optional for existing manual terminals, mandatory in Work handoff flow.
    request_id: Annotated[
        str | None, StringConstraints(
            min_length=8, max_length=128, pattern=r"^[A-Za-z0-9][A-Za-z0-9_.:-]*$",
        ),
    ] = None


class WorkHandoffCreate(BaseModel):
    request_id: Annotated[str, StringConstraints(min_length=8, max_length=128)]
    worktree: Annotated[str, StringConstraints(min_length=1, max_length=2048)]
    task_text: Annotated[str, StringConstraints(min_length=1, max_length=4000)]
    source_conversation_id: str | None = None
    source_turn_id: Annotated[str | None, StringConstraints(max_length=90)] = None


class WorkHandoffView(BaseModel):
    id: str
    request_id: str
    worktree: str
    source_conversation_id: str | None
    source_turn_id: str | None = None
    task_text: str
    status: Literal["prepared", "attached", "reviewed", "abandoned"]
    terminal_id: str | None
    previous_terminal_id: str | None = None
    terminal_lost_at: str | None = None
    review_note: str | None
    output_sha256: str | None
    created_at: str
    updated_at: str


class WorkHandoffAttach(BaseModel):
    terminal_id: Annotated[str, StringConstraints(min_length=1, max_length=80)]


class WorkHandoffReview(BaseModel):
    terminal_id: Annotated[str, StringConstraints(min_length=1, max_length=80)]
    note: Annotated[str, StringConstraints(min_length=15, max_length=1000)]


class TerminalInputRequest(BaseModel):
    data: Annotated[str, StringConstraints(min_length=1, max_length=4096)]


class TerminalResizeRequest(BaseModel):
    cols: int
    rows: int


class TerminalRenameRequest(BaseModel):
    title: Annotated[str, StringConstraints(min_length=1, max_length=75)]


class TerminalView(BaseModel):
    terminal_id: str
    worktree: str
    title: str
    preset: str
    created_at: str
    running: bool
    process_id: int | None


class TerminalOutputView(BaseModel):
    terminal_id: str
    cursor: int
    output: str
    truncated: bool
    running: bool


class OrcaStatusView(BaseModel):
    installed: bool
    reachable: bool
    app_running: bool
    runtime_state: str
    graph_state: str
    observed_at: str
    reason: str | None


class OrcaProjectView(BaseModel):
    external_id: str
    display_name: str
    kind: str


class OrcaWorktreeView(BaseModel):
    external_id: str
    project_id: str | None
    host_id: str
    path: str
    display_name: str
    branch: str | None
    parent_id: str | None
    is_main_worktree: bool
    is_archived: bool


class OrcaInventoryView(BaseModel):
    installed: bool
    reachable: bool
    observed_at: str
    projects: list[OrcaProjectView]
    worktrees: list[OrcaWorktreeView]
    project_count: int | None
    worktree_count: int | None
    terminal_count: int | None
    terminal_host_scope: str | None
    truncated: bool
    problems: list[str]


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
    chat_provider_factory: Any = None,
    native_model_factory: Any = None,
) -> FastAPI:
    db_path = Path(db_path)
    ui_path = Path(ui_dir) if ui_dir is not None else None

    def _local_terminal_guard(request: Request, *, key_required: bool) -> LocalTerminalManager:
        peer = request.client.host if request.client else ""
        origin = request.headers.get("origin")
        try:
            parsed_origin = urlsplit(origin) if origin else None
            hostname = parsed_origin.hostname if parsed_origin else None
        except ValueError as error:
            raise HTTPException(status_code=403, detail="Invalid terminal origin") from error
        if peer not in {"127.0.0.1", "::1"}:
            raise HTTPException(status_code=403, detail="Local terminal API is loopback-only")
        if origin and (hostname not in {"127.0.0.1", "::1", "localhost"}
                       or parsed_origin.scheme != "http"):
            raise HTTPException(status_code=403, detail="Untrusted terminal origin")
        if request.headers.get("sec-fetch-site") not in (None, "same-origin", "none"):
            raise HTTPException(status_code=403, detail="Cross-site terminal requests denied")
        if key_required and not hmac.compare_digest(
            request.headers.get("x-roagent-terminal-key", ""),
            request.app.state.terminal_key,
        ):
            raise HTTPException(status_code=403, detail="Invalid local terminal session")
        return request.app.state.terminal_manager

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        runtime = RuntimeCore(db_path)
        execution_adapter = adapter if adapter is not None else CodexExecAdapter()
        app.state.runtime = runtime
        app.state.terminal_manager = LocalTerminalManager()
        app.state.terminal_key = secrets.token_urlsafe(32)
        app.state.chat_credentials = ChatCredentials()
        app.state.codex_auth = CodexAuthManager()
        app.state.omp_auth = OmpAuthManager()
        app.state.orca_worker_reaper = OrcaWorkerReaper(
            journal_path=db_path.with_name(db_path.stem + "-orca-reaper.sqlite3")
        )
        if os.environ.get("ROAGENT_ORCA_SAFE_REAPER") == "1":
            app.state.orca_worker_reaper.start()
        app.state.work_handoffs = WorkHandoffs(
            db_path.with_name(db_path.stem + "-chat.sqlite3")
        )
        app.state.chat_runtime = ChatRuntime(
            db_path.with_name(db_path.stem + "-chat.sqlite3"),
            app.state.chat_credentials,
            provider_factory=chat_provider_factory,
            native_model_factory=native_model_factory,
        )
        app.state.supervisor = Supervisor(
            runtime=runtime,
            adapter=execution_adapter,
        )
        try:
            yield
        finally:
            app.state.orca_worker_reaper.close()
            # Fence durable Chat turns before disposing UI terminal sessions.
            # Only each manager may terminate the subprocesses it created.
            try:
                app.state.chat_runtime.close()
            finally:
                try:
                    app.state.omp_auth.close()
                    app.state.codex_auth.close()
                finally:
                    app.state.terminal_manager.shutdown()
                    runtime.close()

    app = FastAPI(title="RoAgent Runtime API", version="0.1.0", lifespan=lifespan)
    from .native_chat_api import register_native_chat_routes
    register_native_chat_routes(app, _local_terminal_guard)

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

    def _chat_error(error: ChatError | CredentialError) -> HTTPException:
        return HTTPException(status_code=409, detail=str(error))

    @app.get("/studio/chat/auth", response_model=ChatProviderAuthView)
    def chat_auth(request: Request, refresh: bool = False) -> ChatProviderAuthView:
        _local_terminal_guard(request, key_required=True)
        manager = request.app.state.codex_auth
        settings = request.app.state.chat_credentials.get_settings()
        return ChatProviderAuthView(
            codex=CodexAccountStatusView.model_validate(manager.account(refresh=refresh)),
            login=CodexLoginStateView.model_validate(manager.login_state()),
            api_key_configured=settings["api_key_configured"],
            api_key_source=settings["api_key_source"],
            api_model=settings["model"],
        )

    @app.get("/studio/chat/auth/codex/models", response_model=CodexModelsView)
    def chat_codex_models(request: Request) -> CodexModelsView:
        _local_terminal_guard(request, key_required=True)
        try:
            return CodexModelsView.model_validate(request.app.state.codex_auth.models())
        except CodexAuthError as error:
            raise HTTPException(status_code=503, detail=str(error)) from error

    @app.post("/studio/chat/auth/codex/login", response_model=CodexLoginStartedView)
    def chat_codex_login(request: Request) -> CodexLoginStartedView:
        _local_terminal_guard(request, key_required=True)
        try:
            result = request.app.state.codex_auth.begin_login()
        except CodexAuthError as error:
            raise HTTPException(status_code=409, detail=str(error)) from error
        return CodexLoginStartedView.model_validate(result)

    @app.get("/studio/chat/auth/codex/login", response_model=CodexLoginStateView)
    def chat_codex_login_state(request: Request) -> CodexLoginStateView:
        _local_terminal_guard(request, key_required=True)
        return CodexLoginStateView.model_validate(
            request.app.state.codex_auth.login_state()
        )

    @app.post("/studio/chat/auth/codex/cancel", response_model=CodexLoginStateView)
    def chat_codex_cancel_login(request: Request) -> CodexLoginStateView:
        _local_terminal_guard(request, key_required=True)
        return CodexLoginStateView.model_validate(
            request.app.state.codex_auth.cancel_login()
        )

    @app.get("/studio/chat/auth/omp", response_model=OmpAuthStatusView)
    def chat_omp_auth(request: Request) -> OmpAuthStatusView:
        _local_terminal_guard(request, key_required=True)
        return OmpAuthStatusView.model_validate(request.app.state.omp_auth.providers())

    @app.get("/studio/chat/auth/omp/models", response_model=OmpModelsView)
    def chat_omp_models(request: Request) -> OmpModelsView:
        _local_terminal_guard(request, key_required=True)
        try:
            return OmpModelsView.model_validate(request.app.state.omp_auth.models())
        except OmpRpcError as error:
            raise HTTPException(status_code=503, detail=str(error)) from error

    @app.post("/studio/chat/auth/omp/login", response_model=OmpLoginStateView)
    def chat_omp_login(body: OmpLoginRequest, request: Request) -> OmpLoginStateView:
        _local_terminal_guard(request, key_required=True)
        try:
            return OmpLoginStateView.model_validate(
                request.app.state.omp_auth.start(body.provider_id)
            )
        except OmpRpcError as error:
            raise HTTPException(status_code=409, detail=str(error)) from error

    @app.get("/studio/chat/auth/omp/login", response_model=OmpLoginStateView)
    def chat_omp_login_state(request: Request) -> OmpLoginStateView:
        _local_terminal_guard(request, key_required=True)
        return OmpLoginStateView.model_validate(request.app.state.omp_auth.state())

    @app.post("/studio/chat/auth/omp/code", response_model=OmpLoginStateView)
    def chat_omp_code(body: OmpInputRequest, request: Request) -> OmpLoginStateView:
        _local_terminal_guard(request, key_required=True)
        try:
            return OmpLoginStateView.model_validate(
                request.app.state.omp_auth.submit_code(body.value)
            )
        except OmpRpcError as error:
            raise HTTPException(status_code=409, detail=str(error)) from error

    @app.post("/studio/chat/auth/omp/cancel", response_model=OmpLoginStateView)
    def chat_omp_cancel(request: Request) -> OmpLoginStateView:
        _local_terminal_guard(request, key_required=True)
        return OmpLoginStateView.model_validate(request.app.state.omp_auth.cancel())

    @app.get("/studio/chat/config", response_model=ChatConfigView)
    def chat_config(request: Request) -> ChatConfigView:
        _local_terminal_guard(request, key_required=True)
        return ChatConfigView(
            **request.app.state.chat_credentials.get_settings(),
            codex_installed=codex_installed(),
        )

    @app.get("/studio/chat/connection-check", response_model=ChatConnectionCheckView)
    def chat_connection_check(request: Request) -> ChatConnectionCheckView:
        """Read-only official API auth/model lookup. Never invokes inference."""
        _local_terminal_guard(request, key_required=True)
        from .api_chat_model import check_api_connection

        settings, key = request.app.state.chat_credentials.api_snapshot()
        return ChatConnectionCheckView.model_validate(
            check_api_connection(settings=settings, api_key=key)
        )

    @app.patch("/studio/chat/config", response_model=ChatConfigView)
    def chat_config_update(body: ChatConfigUpdate, request: Request) -> ChatConfigView:
        _local_terminal_guard(request, key_required=True)
        try:
            current = request.app.state.chat_credentials.update(
                model=body.model,
                base_url=body.base_url,
                api_protocol=body.api_protocol,
                api_key=body.api_key,
                clear_key=body.clear_api_key,
            )
        except CredentialError as error:
            raise _chat_error(error) from error
        return ChatConfigView(**current, codex_installed=codex_installed())

    @app.post("/studio/chat/conversations", response_model=ChatConversationView)
    def chat_create(body: ChatConversationCreate, request: Request) -> ChatConversationView:
        _local_terminal_guard(request, key_required=True)
        try:
            # Chat uses a verified local checkout for context only.
            from .local_terminal import verified_worktree
            worktree = verified_worktree(body.worktree)
            record = request.app.state.chat_runtime.create_conversation(
                provider=body.provider, worktree=worktree,
                model_provider=body.model_provider, model_id=body.model_id,
                create_request_id=body.request_id,
            )
        except (ChatError, TerminalError) as error:
            raise HTTPException(status_code=409, detail=str(error)) from error
        return ChatConversationView.model_validate(record)

    @app.get("/studio/chat/conversations", response_model=list[ChatConversationView])
    def chat_list(request: Request, worktree: str | None = None) -> list[ChatConversationView]:
        _local_terminal_guard(request, key_required=True)
        # Conversation creation stores the canonical local Git checkout.
        # Normalize the UI's observed path before filtering saved history;
        # Windows path case and '/' vs '\\' must not hide real conversations.
        from .local_terminal import _canonical
        canonical = _canonical(worktree) if worktree else None
        return [
            ChatConversationView.model_validate(x)
            for x in request.app.state.chat_runtime.conversations(worktree=canonical)
        ]

    @app.get("/studio/chat/conversations/{conversation_id}", response_model=ChatHistoryView)
    def chat_get(conversation_id: str, request: Request) -> ChatHistoryView:
        _local_terminal_guard(request, key_required=True)
        try:
            return ChatHistoryView.model_validate(
                request.app.state.chat_runtime.get(conversation_id)
            )
        except ChatError as error:
            raise HTTPException(status_code=404, detail=str(error)) from error

    @app.post("/studio/chat/conversations/{conversation_id}/turns",
              response_model=ChatTurnView)
    def chat_send(
        conversation_id: str, body: ChatTurnRequest, request: Request,
    ) -> ChatTurnView:
        _local_terminal_guard(request, key_required=True)
        try:
            assigned = {"model_id": body.model_id} if body.model_id is not None else {}
            record = request.app.state.chat_runtime.send(
                conversation_id, request_id=body.request_id, text=body.text,
                execution_scope=body.execution_scope, allow_delegation=body.allow_delegation,
                **assigned,
            )
        except ChatError as error:
            raise _chat_error(error) from error
        return ChatTurnView.model_validate(record)

    @app.post("/studio/chat/conversations/{conversation_id}/turns/{turn_id}/stop",
              response_model=ChatTurnView)
    def chat_stop_turn(
        conversation_id: str, turn_id: str, request: Request,
    ) -> ChatTurnView:
        _local_terminal_guard(request, key_required=True)
        try:
            return ChatTurnView.model_validate(
                request.app.state.chat_runtime.stop(conversation_id, turn_id)
            )
        except ChatError as error:
            raise _chat_error(error) from error

    @app.get("/studio/chat/conversations/{conversation_id}/events",
             response_model=list[ChatEventView])
    def chat_events(
        conversation_id: str, request: Request, after: int = 0,
    ) -> list[ChatEventView]:
        _local_terminal_guard(request, key_required=True)
        try:
            rows = request.app.state.chat_runtime.events(conversation_id, after)
        except ChatError as error:
            raise HTTPException(status_code=404, detail=str(error)) from error
        return [ChatEventView.model_validate(row) for row in rows]

    @app.get("/studio/terminal-access", response_model=TerminalAccessView)
    def terminal_access(request: Request) -> TerminalAccessView:
        _local_terminal_guard(request, key_required=False)
        return TerminalAccessView(token=request.app.state.terminal_key)

    @app.get("/studio/agents", response_model=LocalAgentDiscoveryView)
    def studio_agent_discovery(request: Request) -> LocalAgentDiscoveryView:
        _local_terminal_guard(request, key_required=True)
        return LocalAgentDiscoveryView.model_validate(discover_local_agents())

    @app.post("/studio/projects/inspect", response_model=LocalGitView)
    def inspect_git_project(body: LocalRepoInspectRequest, request: Request) -> LocalGitView:
        _local_terminal_guard(request, key_required=True)
        return LocalGitView.model_validate(observe_local_git(root=Path(body.path)))

    @app.post("/studio/work/handoffs", response_model=WorkHandoffView)
    def prepare_work_handoff(body: WorkHandoffCreate, request: Request) -> WorkHandoffView:
        _local_terminal_guard(request, key_required=True)
        from .local_terminal import verified_worktree

        try:
            worktree = verified_worktree(body.worktree)
            if body.source_turn_id and not body.source_conversation_id:
                raise HandoffError("来源回合必须属于指定 Chat 对话")
            if body.source_conversation_id:
                prior = request.app.state.chat_runtime.get(body.source_conversation_id)
                if prior["conversation"]["worktree"] != worktree:
                    raise HandoffError("来源 Chat 与目标 Work 工作树不一致")
                if body.source_turn_id:
                    source_turn = next(
                        (row for row in prior["turns"] if row["id"] == body.source_turn_id),
                        None,
                    )
                    if source_turn is None:
                        raise HandoffError("来源 Chat 回合不存在")
                    if source_turn["status"] not in ("completed", "failed", "unknown"):
                        raise HandoffError("来源回合尚未结束或已取消，不能交接")
            record = request.app.state.work_handoffs.create(
                worktree=worktree,
                request_id=body.request_id,
                task_text=body.task_text,
                source_conversation_id=body.source_conversation_id,
                source_turn_id=body.source_turn_id,
            )
        except (HandoffError, ChatError, TerminalError) as error:
            raise HTTPException(status_code=409, detail=str(error)) from error
        return WorkHandoffView.model_validate(record)

    @app.get("/studio/observations/handoffs", response_model=list[WorkHandoffView])
    def observe_work_handoffs(request: Request) -> list[WorkHandoffView]:
        """Read existing Work evidence without reconciling or changing ownership."""
        _local_terminal_guard(request, key_required=True)
        return [
            WorkHandoffView.model_validate(item)
            for item in request.app.state.work_handoffs.list_recent()
        ]

    @app.get("/studio/work/handoffs", response_model=list[WorkHandoffView])
    def list_work_handoffs(request: Request, worktree: str) -> list[WorkHandoffView]:
        manager = _local_terminal_guard(request, key_required=True)
        from .local_terminal import _canonical

        request.app.state.work_handoffs.reconcile_live_terminals(
            {item["terminal_id"] for item in manager.list()}
        )
        return [
            WorkHandoffView.model_validate(item)
            for item in request.app.state.work_handoffs.list(_canonical(worktree))
        ]

    @app.post("/studio/work/handoffs/{handoff_id}/attach",
              response_model=WorkHandoffView)
    def attach_work_terminal(
        handoff_id: str, body: WorkHandoffAttach, request: Request,
    ) -> WorkHandoffView:
        manager = _local_terminal_guard(request, key_required=True)
        try:
            session = manager.get(body.terminal_id)
            if not session.snapshot()["running"]:
                raise HandoffError("不能附着已退出的终端")
            result = request.app.state.work_handoffs.attach(
                handoff_id, terminal_id=body.terminal_id, worktree=session.worktree
            )
            return WorkHandoffView.model_validate(result)
        except (HandoffError, TerminalError) as error:
            raise HTTPException(status_code=409, detail=str(error)) from error

    @app.post("/studio/work/handoffs/{handoff_id}/review",
              response_model=WorkHandoffView)
    def review_work_handoff(
        handoff_id: str, body: WorkHandoffReview, request: Request,
    ) -> WorkHandoffView:
        manager = _local_terminal_guard(request, key_required=True)
        try:
            record = request.app.state.work_handoffs.get(handoff_id)
            if record["terminal_id"] != body.terminal_id:
                raise HandoffError("终端与交接单绑定不一致")
            if record["status"] == "reviewed":
                # A committed review is durable: replay its receipt even if
                # the terminal disappeared after the first response was lost.
                replay = request.app.state.work_handoffs.review(
                    handoff_id, terminal_id=body.terminal_id,
                    note=body.note, output_sha256=record["output_sha256"] or "",
                )
                return WorkHandoffView.model_validate(replay)
            output = manager.get(body.terminal_id).read(0, limit=200000)["output"]
            if len(output) < 20:
                raise HandoffError("终端尚未产生足够的可观察输出，不能记录验收")
            digest = hashlib.sha256(output.encode("utf-8")).hexdigest()
            result = request.app.state.work_handoffs.review(
                handoff_id, terminal_id=body.terminal_id,
                note=body.note, output_sha256=digest,
            )
            return WorkHandoffView.model_validate(result)
        except (HandoffError, TerminalError) as error:
            raise HTTPException(status_code=409, detail=str(error)) from error

    @app.get("/studio/terminals", response_model=list[TerminalView])
    def terminal_list(request: Request) -> list[TerminalView]:
        manager = _local_terminal_guard(request, key_required=True)
        return [TerminalView.model_validate(x) for x in manager.list()]

    @app.post("/studio/terminals", response_model=TerminalView)
    def terminal_create(body: LocalTerminalCreate, request: Request) -> TerminalView:
        manager = _local_terminal_guard(request, key_required=True)
        try:
            return TerminalView.model_validate(
                manager.create(
                    worktree=body.worktree, preset=body.preset,
                    cols=body.cols, rows=body.rows, request_id=body.request_id,
                )
            )
        except TerminalError as error:
            raise HTTPException(status_code=409, detail=str(error)) from error

    @app.get("/studio/terminals/{terminal_id}/output", response_model=TerminalOutputView)
    def terminal_output(
        terminal_id: str, request: Request, cursor: int = 0,
    ) -> TerminalOutputView:
        manager = _local_terminal_guard(request, key_required=True)
        try:
            return TerminalOutputView.model_validate(manager.get(terminal_id).read(cursor))
        except TerminalError as error:
            raise HTTPException(status_code=404, detail=str(error)) from error

    @app.post("/studio/terminals/{terminal_id}/input", status_code=204)
    def terminal_input(
        terminal_id: str, body: TerminalInputRequest, request: Request,
    ) -> None:
        manager = _local_terminal_guard(request, key_required=True)
        try:
            manager.get(terminal_id).send(body.data)
        except TerminalError as error:
            raise HTTPException(status_code=409, detail=str(error)) from error

    @app.post("/studio/terminals/{terminal_id}/resize", status_code=204)
    def terminal_resize(
        terminal_id: str, body: TerminalResizeRequest, request: Request,
    ) -> None:
        manager = _local_terminal_guard(request, key_required=True)
        try:
            manager.get(terminal_id).resize(body.cols, body.rows)
        except TerminalError as error:
            raise HTTPException(status_code=409, detail=str(error)) from error

    @app.patch("/studio/terminals/{terminal_id}", response_model=TerminalView)
    def terminal_rename(
        terminal_id: str, body: TerminalRenameRequest, request: Request,
    ) -> TerminalView:
        manager = _local_terminal_guard(request, key_required=True)
        try:
            return TerminalView.model_validate(manager.rename(terminal_id, body.title))
        except TerminalError as error:
            raise HTTPException(status_code=409, detail=str(error)) from error

    @app.delete("/studio/terminals/{terminal_id}", status_code=204)
    def terminal_close(terminal_id: str, request: Request) -> None:
        manager = _local_terminal_guard(request, key_required=True)
        try:
            manager.close(terminal_id)
            request.app.state.work_handoffs.reconcile_live_terminals(
                {item["terminal_id"] for item in manager.list()}
            )
        except TerminalError as error:
            raise HTTPException(status_code=404, detail=str(error)) from error

    @app.get("/integrations/local-git", response_model=LocalGitView)
    def local_git_inventory() -> LocalGitView:
        # External Git checkout facts; no Runtime resource claim is created.
        return LocalGitView.model_validate(observe_local_git())

    @app.get("/integrations/orca/status", response_model=OrcaStatusView)
    def orca_status() -> OrcaStatusView:
        # Read-only external process observation; never a second Runtime authority.
        return OrcaStatusView.model_validate(observe_orca_status())

    def _orca_reaper_view(request: Request, *, scan: bool) -> OrcaWorkerReaperView:
        _local_terminal_guard(request, key_required=True)
        reaper = request.app.state.orca_worker_reaper
        result = reaper.tick() if scan else reaper.state()
        result["standalone_monitor"] = observe_standalone_heartbeat(
            db_path.with_name(db_path.stem + "-orca-reaper-heartbeat.json")
        )
        return OrcaWorkerReaperView.model_validate(result)

    @app.get("/studio/orca/worker-reaper", response_model=OrcaWorkerReaperView)
    def get_orca_worker_reaper(request: Request) -> OrcaWorkerReaperView:
        return _orca_reaper_view(request, scan=False)

    @app.post("/studio/orca/worker-reaper/scan", response_model=OrcaWorkerReaperView)
    def scan_orca_worker_reaper(request: Request) -> OrcaWorkerReaperView:
        return _orca_reaper_view(request, scan=True)

    @app.get("/integrations/orca/inventory", response_model=OrcaInventoryView)
    def orca_inventory() -> OrcaInventoryView:
        # Orca manages its own external records; this never accepts a Task/Claim.
        return OrcaInventoryView.model_validate(observe_orca_inventory())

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
