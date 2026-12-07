"""Durable Studio Chat conversation/turn/event state, independent of Task authority.

SQLite is the sole local Chat writer. Provider workers cannot change Runtime
Task status or worktree ownership. Every send has a stable idempotency key.
A crash marks unconfirmed turns UNKNOWN rather than silently re-executing them.
"""
from __future__ import annotations

import json
import re
import sqlite3
import threading
from contextlib import closing, contextmanager, suppress
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Protocol
from uuid import uuid4

from .chat_credentials import MODEL_RE, ChatCredentials
from .chat_providers import ProviderCancelled, ProviderError, ProviderOutcomeUnknown

MAX_USER_TEXT = 12000
MAX_ASSISTANT_TEXT = 140000
MAX_EVENTS = 5000
# Cost safety: bound restored history sent to every external API route.
# Character limits approximate, but do not guarantee, billed token usage.
MAX_HISTORY_CHARS = 24000


class ChatError(ValueError):
    pass


class Provider(Protocol):
    def generate(
        self, *, worktree: str, model: str, text: str,
        history: list[dict[str, str]], thread_id: str | None,
        on_delta: Any, on_thread: Any,
    ) -> str: ...


def _now() -> str:
    return datetime.now(UTC).isoformat()


class ChatRuntime:
    def __init__(
        self, db_path: Path, credentials: ChatCredentials,
        provider_factory: Any = None, native_model_factory: Any = None,
    ):
        self.path = str(db_path)
        self.credentials = credentials
        self.provider_factory = provider_factory
        self.native_model_factory = native_model_factory
        self._threads: dict[str, threading.Thread] = {}
        self._providers: dict[str, Any] = {}
        self._stop_requested: set[str] = set()
        self._closed = False
        self._lock = threading.RLock()
        Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        with closing(self._db()) as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS chat_conversations (
                    id TEXT PRIMARY KEY,
                    provider TEXT NOT NULL,
                    worktree TEXT NOT NULL,
                    title TEXT NOT NULL,
                    provider_thread TEXT,
                    create_request_id TEXT,
                    model_provider TEXT,
                    model_id TEXT,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS chat_turns (
                    id TEXT PRIMARY KEY,
                    conversation_id TEXT NOT NULL REFERENCES chat_conversations(id),
                    request_id TEXT NOT NULL,
                    text TEXT NOT NULL,
                    reply TEXT NOT NULL DEFAULT '',
                    status TEXT NOT NULL,
                    error_code TEXT,
                    model_id TEXT,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    UNIQUE (conversation_id, request_id)
                );
                CREATE TABLE IF NOT EXISTS chat_events (
                    seq INTEGER PRIMARY KEY AUTOINCREMENT,
                    conversation_id TEXT NOT NULL REFERENCES chat_conversations(id),
                    turn_id TEXT NOT NULL REFERENCES chat_turns(id),
                    kind TEXT NOT NULL,
                    text TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_chat_conv_updated ON chat_conversations(updated_at);
                CREATE INDEX IF NOT EXISTS idx_chat_turn_conv
                    ON chat_turns(conversation_id, created_at);
                CREATE INDEX IF NOT EXISTS idx_chat_event_conv ON chat_events(conversation_id, seq);
            """)
            # Existing Chat databases were created before per-conversation OMP
            # model selection. Only add the missing columns; preserve history.
            columns = {row["name"] for row in db.execute("PRAGMA table_info(chat_conversations)")}
            for field in (
                "model_provider", "model_id", "create_request_id", "api_base_url", "api_protocol",
            ):
                if field not in columns:
                    db.execute(f"ALTER TABLE chat_conversations ADD COLUMN {field} TEXT")
            db.execute(
                "CREATE UNIQUE INDEX IF NOT EXISTS idx_chat_create_request "
                "ON chat_conversations(worktree,create_request_id)"
            )
            turn_columns = {row["name"] for row in db.execute("PRAGMA table_info(chat_turns)")}
            if "error_code" not in turn_columns:
                db.execute("ALTER TABLE chat_turns ADD COLUMN error_code TEXT")
            if "model_id" not in turn_columns:
                db.execute("ALTER TABLE chat_turns ADD COLUMN model_id TEXT")
            if "allow_delegation" not in turn_columns:
                db.execute(
                    "ALTER TABLE chat_turns ADD COLUMN allow_delegation INTEGER NOT NULL DEFAULT 0"
                )
            if "execution_scope" not in turn_columns:
                db.execute(
                    "ALTER TABLE chat_turns ADD COLUMN execution_scope "
                    "TEXT NOT NULL DEFAULT 'workspace'"
                )
            event_columns = {row["name"] for row in db.execute("PRAGMA table_info(chat_events)")}
            if "data_json" not in event_columns:
                db.execute("ALTER TABLE chat_events ADD COLUMN data_json TEXT")
            from .native_chat_receipts import SCHEMA
            db.executescript(SCHEMA)
            db.execute("UPDATE chat_tool_receipts SET state='unknown' WHERE state='started'")
            # If an API process dies between sending to a provider and receiving
            # completion, the external effect is UNKNOWN. Never retry implicitly.
            rows = db.execute(
                "SELECT id,conversation_id FROM chat_turns "
                "WHERE status IN ('queued','running','cancelling')"
            ).fetchall()
            for row in rows:
                db.execute(
                    "UPDATE chat_turns SET status='unknown',error_code='outcome_unknown',"
                    "updated_at=? WHERE id=?",
                    (_now(), row["id"]),
                )
                db.execute(
                    """INSERT INTO chat_events
                       (conversation_id,turn_id,kind,text,created_at) VALUES (?,?,?,?,?)""",
                    (row["conversation_id"], row["id"], "unknown",
                     "服务重启；上次模型执行状态无法确认", _now()),
                )

    def _db(self) -> sqlite3.Connection:
        db = sqlite3.connect(self.path, timeout=8, isolation_level=None)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("PRAGMA busy_timeout=8000")
        return db

    @contextmanager
    def _tx(self):
        with closing(self._db()) as db:
            db.execute("BEGIN IMMEDIATE")
            try:
                yield db
                db.execute("COMMIT")
            except BaseException:
                db.execute("ROLLBACK")
                raise

    @staticmethod
    def _view(row: sqlite3.Row) -> dict[str, Any]:
        result = dict(row)
        if "data_json" in result:
            raw = result.pop("data_json")
            result["data"] = json.loads(raw) if raw else None
        return result

    def create_conversation(
        self, *, provider: str, worktree: str,
        model_provider: str | None = None, model_id: str | None = None,
        create_request_id: str | None = None,
    ) -> dict[str, Any]:
        if provider not in {
            "codex", "openai_api", "omp_cli", "omp_native", "native_agent", "api_agent",
        }:
            raise ChatError("不支持的 Chat Provider")
        if len(worktree) > 2048 or not worktree.strip():
            raise ChatError("需要选择工作树")
        api_settings = self.credentials.get_settings() if provider == "api_agent" else None
        if api_settings:
            if not api_settings.get("api_key_configured"):
                raise ChatError("请先在 API 设置中填写服务地址、模型与 Key")
            if (model_provider not in (None, "api") or
                    model_id not in (None, api_settings["model"])):
                raise ChatError("新对话必须使用当前 API 设置中的模型")
            model_provider, model_id = "api", str(api_settings["model"])
        if (model_provider is None) != (model_id is None):
            raise ChatError("OMP Provider 和模型必须一起指定")
        if (
            provider not in ("omp_cli", "omp_native", "codex", "native_agent", "api_agent")
            and (model_provider or model_id)
        ):
            raise ChatError("只有 CLI Chat 能绑定模型")
        if provider in ("omp_native", "native_agent", "api_agent") and not model_provider:
            raise ChatError("OMP 原生 Chat 必须明确绑定模型")
        if provider == "codex" and model_provider is not None and model_provider != "codex":
            raise ChatError("Codex Chat 只能绑定 Codex 模型")
        if model_provider is not None:
            safe = re.compile(r"^[a-zA-Z0-9_.:@/+-]{1,160}$")
            if not safe.fullmatch(model_provider) or not safe.fullmatch(model_id or ""):
                raise ChatError("OMP 模型标识无效")
        if create_request_id is not None and not 8 <= len(create_request_id) <= 128:
            raise ChatError("创建对话的幂等请求 ID 无效")
        identifier = "conv_" + uuid4().hex
        timestamp = _now()
        # OMP owns the persisted transcript for this exact RoAgent Chat
        # identity, under this app's private SQLite state root. Its path
        # must never alias the user's global OMP sessions.
        omp_session_dir = (
            str(Path(self.path).resolve().parent / "omp-native-sessions" / identifier)
            if provider == "omp_native" else None
        )
        with self._tx() as db:
            if create_request_id is not None:
                existing = db.execute(
                    """SELECT * FROM chat_conversations
                       WHERE worktree=? AND create_request_id=?""",
                    (worktree, create_request_id),
                ).fetchone()
                if existing is not None:
                    if (
                        existing["provider"] != provider
                        or existing["model_provider"] != model_provider
                        or existing["model_id"] != model_id
                        or (api_settings and (
                            existing["api_base_url"] != api_settings["base_url"]
                            or existing["api_protocol"] != api_settings["api_protocol"]
                        ))
                    ):
                        raise ChatError("创建对话请求 ID 已绑定不同的 Provider 或模型")
                    return self._view(existing)
            db.execute(
                """INSERT INTO chat_conversations
                   (id,provider,worktree,title,provider_thread,create_request_id,
                    model_provider,model_id,created_at,updated_at)
                   VALUES (?,?,?,?,?,?,?,?,?,?)""",
                (identifier, provider, worktree, "新对话", omp_session_dir,
                 create_request_id, model_provider, model_id, timestamp, timestamp),
            )
            if api_settings:
                db.execute(
                    "UPDATE chat_conversations SET api_base_url=?,api_protocol=? WHERE id=?",
                    (api_settings["base_url"], api_settings["api_protocol"], identifier),
                )
            row = db.execute(
                "SELECT * FROM chat_conversations WHERE id=?", (identifier,),
            ).fetchone()
            return self._view(row)

    def conversations(self, *, worktree: str | None = None) -> list[dict[str, Any]]:
        with closing(self._db()) as db:
            if worktree:
                rows = db.execute(
                    """SELECT * FROM chat_conversations WHERE worktree=?
                       ORDER BY updated_at DESC LIMIT 75""", (worktree,),
                ).fetchall()
            else:
                rows = db.execute(
                    "SELECT * FROM chat_conversations ORDER BY updated_at DESC LIMIT 75"
                ).fetchall()
            return [self._view(row) for row in rows]

    def get(self, identifier: str) -> dict[str, Any]:
        with closing(self._db()) as db:
            # Turn text and event cursor must describe one atomic SQLite snapshot.
            db.execute("BEGIN")
            row = db.execute(
                "SELECT * FROM chat_conversations WHERE id=?", (identifier,),
            ).fetchone()
            if row is None:
                raise ChatError("对话不存在")
            turns = db.execute(
                "SELECT * FROM chat_turns WHERE conversation_id=? ORDER BY created_at,id",
                (identifier,),
            ).fetchall()
            cursor = db.execute(
                "SELECT COALESCE(MAX(seq),0) FROM chat_events WHERE conversation_id=?",
                (identifier,),
            ).fetchone()[0]
            activity = db.execute("SELECT * FROM chat_events WHERE conversation_id=? "
                                  "AND data_json IS NOT NULL AND kind != 'agent.delta' "
                                  "ORDER BY seq LIMIT 1000", (identifier,)).fetchall()
            return {"conversation": self._view(row), "turns": [self._view(t) for t in turns],
                    "event_cursor": cursor, "activity": [self._view(e) for e in activity]}

    def events(self, identifier: str, after: int) -> list[dict[str, Any]]:
        if after < 0:
            raise ChatError("事件游标无效")
        with closing(self._db()) as db:
            if not db.execute(
                "SELECT 1 FROM chat_conversations WHERE id=?", (identifier,),
            ).fetchone():
                raise ChatError("对话不存在")
            rows = db.execute(
                """SELECT * FROM chat_events WHERE conversation_id=? AND seq>?
                   ORDER BY seq LIMIT 300""", (identifier, after),
            ).fetchall()
            return [self._view(row) for row in rows]

    def _event(self, db: sqlite3.Connection, conversation: str, turn: str,
               kind: str, text: str = "", data: dict | None = None) -> None:
        db.execute(
            """INSERT INTO chat_events (conversation_id,turn_id,kind,text,created_at,data_json)
               VALUES (?,?,?,?,?,?)""", (conversation, turn, kind, text, _now(),
                                        json.dumps(data, ensure_ascii=False) if data else None),
        )

    def send(self, identifier: str, *, request_id: str, text: str,
             execution_scope: str = "workspace",
             allow_delegation: bool = False,
             model_id: str | None = None) -> dict[str, Any]:
        if self._closed:
            raise ChatError("Chat 服务正在关闭")
        if type(allow_delegation) is not bool:
            raise ChatError("Sub 授权必须是布尔值")
        if execution_scope not in ("workspace", "local_storage"):
            raise ChatError("未知的只读执行范围")
        if not isinstance(text, str) or not 1 <= len(text.strip()) <= MAX_USER_TEXT:
            raise ChatError("消息长度必须为 1–12000 字符")
        if not isinstance(request_id, str) or not 8 <= len(request_id) <= 128:
            raise ChatError("请求 ID 无效")
        with self._tx() as db:
            row = db.execute(
                "SELECT * FROM chat_conversations WHERE id=?", (identifier,),
            ).fetchone()
            if row is None:
                raise ChatError("对话不存在")
            if row["provider"] != "api_agent" and model_id is not None:
                raise ChatError("仅 API Chat 支持逐轮更换模型")
            if row["provider"] == "api_agent":
                if model_id is not None and (
                    not isinstance(model_id, str) or not MODEL_RE.fullmatch(model_id)
                ):
                    raise ChatError("当前 API 模型 ID 无效")
                # A turn owns its choice; the conversation model is only the
                # original/default label and must never rewrite old turns.
                selected_model = model_id if model_id is not None else row["model_id"]
            else:
                selected_model = None
            existing = db.execute(
                "SELECT * FROM chat_turns WHERE conversation_id=? AND request_id=?",
                (identifier, request_id),
            ).fetchone()
            if existing:
                if (existing["text"] != text or existing["execution_scope"] != execution_scope
                        or bool(existing["allow_delegation"]) != allow_delegation
                        or (row["provider"] == "api_agent"
                            and (existing["model_id"] or row["model_id"]) != selected_model)):
                    raise ChatError("重复请求 ID 对应不同内容、权限或模型")
                return self._view(existing)
            if row["provider"] == "api_agent":
                settings = self.credentials.get_settings()
                if (not settings.get("api_key_configured") or
                        row["api_base_url"] != settings["base_url"] or
                        row["api_protocol"] != settings["api_protocol"]):
                    raise ChatError("API 路由或凭据已变化，请新建对话；旧记录完整保留")
            busy = db.execute(
                """SELECT 1 FROM chat_turns WHERE conversation_id=?
                   AND status IN ('queued','running','cancelling') LIMIT 1""", (identifier,),
            ).fetchone()
            if busy:
                raise ChatError("当前对话仍有未完成的模型调用")
            turn_id = "turn_" + uuid4().hex
            timestamp = _now()
            db.execute(
                """INSERT INTO chat_turns
                   (id,conversation_id,request_id,text,reply,status,created_at,updated_at,
                    execution_scope,model_id)
                   VALUES (?,?,?,?,'','queued',?,?,?,?)""",
                (turn_id, identifier, request_id, text, timestamp, timestamp,
                 execution_scope, selected_model),
            )
            db.execute("UPDATE chat_turns SET allow_delegation=? WHERE id=?",
                       (int(allow_delegation), turn_id))
            self._event(db, identifier, turn_id, "user", text,
                        data={"request_id": request_id, "execution_scope": execution_scope,
                              "allow_delegation": allow_delegation,
                              "model_id": selected_model})
            if row["title"] == "新对话":
                db.execute(
                    "UPDATE chat_conversations SET title=?,updated_at=? WHERE id=?",
                    (text.strip()[:70], timestamp, identifier),
                )
            output = db.execute("SELECT * FROM chat_turns WHERE id=?", (turn_id,)).fetchone()
        thread = threading.Thread(
            target=self._work, args=(identifier, turn_id),
            daemon=True, name="RoAgentChat-" + turn_id[-8:],
        )
        with self._lock:
            self._threads[turn_id] = thread
        try:
            thread.start()
        except RuntimeError:
            self._finish(identifier, turn_id, "unknown", "后台执行未能启动")
        return self._view(output)

    def stop(self, conversation_id: str, turn_id: str) -> dict[str, Any]:
        """Idempotent stop of one OMP turn, never a Runtime ActionTask.

        A stop *request* becomes CANCELLING. Only the provider's observed
        terminal abort can settle CANCELLED. Client timeout remains UNKNOWN.
        """
        with self._lock:
            if self._closed:
                raise ChatError("Chat 服务正在关闭")
            with self._tx() as db:
                row = db.execute(
                    """SELECT t.*, c.provider AS conversation_provider
                       FROM chat_turns t JOIN chat_conversations c
                         ON c.id=t.conversation_id
                       WHERE t.id=? AND t.conversation_id=?""",
                    (turn_id, conversation_id),
                ).fetchone()
                if row is None:
                    raise ChatError("Chat Turn 不存在")
                if row["conversation_provider"] not in (
                    "omp_cli", "omp_native", "codex", "native_agent", "api_agent",
                ):
                    raise ChatError("当前 Provider 暂不支持明确停止确认")
                if row["status"] in ("queued", "running"):
                    db.execute(
                        "UPDATE chat_turns SET status='cancelling',updated_at=? WHERE id=?",
                        (_now(), turn_id),
                    )
                    self._event(db, conversation_id, turn_id, "cancelling")
                if row["status"] in ("queued", "running", "cancelling"):
                    self._stop_requested.add(turn_id)
                provider = self._providers.get(turn_id)
            # The lock fences provider registration after the durable request;
            # cancel() only sets the owning provider's Event, not a global CLI.
            if provider is not None and turn_id in self._stop_requested:
                cancel = getattr(provider, "cancel", None)
                if callable(cancel):
                    cancel()
            with closing(self._db()) as db:
                updated = db.execute(
                    "SELECT * FROM chat_turns WHERE id=? AND conversation_id=?",
                    (turn_id, conversation_id),
                ).fetchone()
            return self._view(updated)

    def _history(self, db: sqlite3.Connection, identifier: str, turn_id: str
                 ) -> list[dict[str, str]]:
        rows = db.execute(
            """SELECT text,reply FROM chat_turns WHERE conversation_id=?
               AND status='completed' AND id !=?
               ORDER BY created_at DESC,id DESC LIMIT 12""", (identifier, turn_id),
        ).fetchall()
        recent_pairs: list[tuple[str, str]] = []
        budget = MAX_HISTORY_CHARS
        for row in rows:
            # Include the newest complete turns first; do not silently feed
            # megabytes of old output to a third-party paid API gateway.
            user = row["text"][-4000:]
            assistant = row["reply"][-8000:]
            cost = len(user) + len(assistant)
            if cost > budget:
                break
            recent_pairs.append((user, assistant))
            budget -= cost
        history: list[dict[str, str]] = []
        for user, assistant in reversed(recent_pairs):
            history.extend([
                {"role": "user", "content": user},
                {"role": "assistant", "content": assistant},
            ])
        return history

    def _append(self, identifier: str, turn_id: str, chunk: str) -> None:
        if not chunk:
            return
        if not isinstance(chunk, str):
            return
        with self._tx() as db:
            row = db.execute(
                "SELECT length(reply) as length,status FROM chat_turns WHERE id=?",
                (turn_id,),
            ).fetchone()
            if row is None or row["status"] not in ("running", "cancelling"):
                return  # Late output after shutdown/recovery has no authority.
            if row["length"] + len(chunk) > MAX_ASSISTANT_TEXT:
                raise ChatError("模型输出超过上限")
            db.execute(
                "UPDATE chat_turns SET reply=reply||?,updated_at=? WHERE id=?",
                (chunk, _now(), turn_id),
            )
            self._event(db, identifier, turn_id, "delta", chunk)

    def _finish(
        self, identifier: str, turn_id: str, status: str,
        reason: str = "", error_code: str | None = None,
    ) -> None:
        with self._tx() as db:
            result = db.execute(
                """UPDATE chat_turns SET status=?,error_code=?,updated_at=?
                   WHERE id=? AND status IN ('queued','running','cancelling')""",
                (status, error_code, _now(), turn_id),
            )
            if result.rowcount:
                self._event(
                    db, identifier, turn_id, status, reason, data={"error_code": error_code},
                )

    def _work(self, identifier: str, turn_id: str) -> None:
        try:
            with closing(self._db()) as db:
                conv = db.execute(
                    "SELECT * FROM chat_conversations WHERE id=?", (identifier,),
                ).fetchone()
                turn = db.execute(
                    "SELECT * FROM chat_turns WHERE id=?", (turn_id,),
                ).fetchone()
                history = self._history(db, identifier, turn_id)
                if conv is None or turn is None:
                    raise ChatError("会话数据已不存在")
                if conv["provider"] == "omp_native":
                    root = (Path(self.path).resolve().parent / "omp-native-sessions").resolve()
                    expected = root / conv["id"]
                    bound = conv["provider_thread"]
                    if (
                        not isinstance(bound, str)
                        or Path(bound).resolve() != expected
                        or not Path(bound).resolve().is_relative_to(root)
                    ):
                        raise ChatError("OMP 原生会话路径不属于当前 Chat")
                with self._lock, self._tx() as other:
                        state = other.execute(
                            "SELECT status FROM chat_turns WHERE id=?",
                            (turn_id,),
                        ).fetchone()
                        if state is None:
                            raise ChatError("会话执行记录已经不存在")
                        if state["status"] == "cancelling":
                            other.execute(
                                "UPDATE chat_turns SET status='cancelled',"
                                "error_code='user_cancelled',updated_at=? WHERE id=?",
                                (_now(), turn_id),
                            )
                            self._event(
                                other, identifier, turn_id, "cancelled", "未启动模型，停止已确认"
                            )
                            return
                        if state["status"] != "queued":
                            return
                        if self._closed:
                            other.execute(
                                "UPDATE chat_turns SET status='unknown',"
                                "error_code='outcome_unknown',updated_at=? WHERE id=?",
                                (_now(), turn_id),
                            )
                            self._event(
                                other, identifier, turn_id, "unknown", "服务关闭前未启动模型"
                            )
                            return
                        other.execute(
                            "UPDATE chat_turns SET status='running',updated_at=? WHERE id=?",
                            (_now(), turn_id),
                        )
                        self._event(other, identifier, turn_id, "running")
                if conv["provider"] in ("native_agent", "api_agent"):
                    from .native_chat_loop import NativeChatEngine
                    from .native_chat_receipts import NativeReceipts
                    receipts = NativeReceipts(self, identifier, turn_id)
                    options = (
                        {"model_factory": self.native_model_factory}
                        if self.native_model_factory else {}
                    )
                    if conv["provider"] == "api_agent":
                        from .api_chat_model import ApiChatModel
                        settings, api_key = self.credentials.api_snapshot()
                        if (settings["base_url"] != conv["api_base_url"] or
                                settings["api_protocol"] != conv["api_protocol"]):
                            raise ChatError("执行开始前 API 路由已变化，请新建对话")
                        frozen = dict(settings)
                        frozen["model"] = turn["model_id"] or conv["model_id"]
                        # A parent and its children use one explicit API route;
                        # config edits during execution cannot redirect credentials.
                        def api_factory(**kwargs):
                            return ApiChatModel(settings=frozen, api_key=api_key, **kwargs)
                        options = {"model_factory": api_factory}
                    provider = NativeChatEngine(
                        on_event=receipts.event, perform_action=receipts.perform,
                        disk_metadata=turn["execution_scope"] == "local_storage",
                        allow_delegation=(bool(turn["allow_delegation"])
                                          if conv["provider"] == "api_agent" else True),
                        **options,
                    )
                elif self.provider_factory is not None:
                    provider = self.provider_factory(conv["provider"])
                else:
                    from .chat_providers import provider_for
                    provider = provider_for(conv["provider"], self.credentials)
                with self._lock:
                    if self._closed:
                        closer = getattr(provider, "close", None)
                        if callable(closer):
                            closer()
                        return
                    self._providers[turn_id] = provider
                    if turn_id in self._stop_requested:
                        cancel = getattr(provider, "cancel", None)
                        if callable(cancel):
                            cancel()
                def on_thread(thread_id: str) -> None:
                    with self._tx() as other:
                        other.execute(
                            "UPDATE chat_conversations SET provider_thread=? WHERE id=?",
                            (thread_id, identifier),
                        )
                selected_model = str(self.credentials.get_settings()["model"])
                if conv["provider"] in (
                    "omp_cli", "omp_native", "codex", "native_agent", "api_agent",
                ):
                    assigned = (
                        turn["model_id"] if conv["provider"] == "api_agent" and turn["model_id"]
                        else conv["model_id"]
                    )
                    selected_model = (
                        f'{conv["model_provider"]}/{assigned}'
                        if conv["model_provider"] and assigned else ""
                    )
                result = provider.generate(
                    worktree=conv["worktree"], model=selected_model,
                    text=turn["text"], history=history, thread_id=conv["provider_thread"],
                    on_delta=lambda delta: self._append(identifier, turn_id, delta),
                    on_thread=on_thread,
                )
                with closing(self._db()) as check:
                    reply = check.execute(
                        "SELECT reply FROM chat_turns WHERE id=?", (turn_id,),
                    ).fetchone()["reply"]
                # A provider's terminal result is authoritative. Previously a
                # non-empty partial stream was incorrectly marked completed.
                if not isinstance(result, str) or not result:
                    raise ProviderError("模型已结束但没有有效文本", code="empty_output")
                if not result.startswith(reply):
                    raise ProviderOutcomeUnknown()
                if result != reply:
                    self._append(identifier, turn_id, result[len(reply):])
                self._finish(identifier, turn_id, "completed")
        except ProviderCancelled:
            self._finish(identifier, turn_id, "cancelled",
                         "CLI Provider 已确认停止模型执行", error_code="user_cancelled")
        except ProviderOutcomeUnknown:
            self._finish(identifier, turn_id, "unknown",
                         "模型请求结果未得到权威确认", error_code="outcome_unknown")
        except ProviderError as exc:
            # Only safe, server-defined codes enter durable Chat history.
            self._finish(identifier, turn_id, "failed",
                         "模型执行失败：" + type(exc).__name__, error_code=exc.code)
        except Exception as exc:
            # Never expose upstream errors or exceptions: some include secrets.
            self._finish(identifier, turn_id, "failed",
                         "模型执行失败：" + type(exc).__name__, error_code="internal_error")
        finally:
            with self._lock:
                self._providers.pop(turn_id, None)
                self._stop_requested.discard(turn_id)
                self._threads.pop(turn_id, None)

    def close(self) -> None:
        """Fence durable turns first; terminate only child sessions we own.

        Shutdown does not claim external completion. A late worker cannot
        overwrite UNKNOWN with a post-shutdown "success".
        """
        with self._lock:
            if self._closed:
                return
            self._closed = True
            active = list(self._providers.values())
            threads = list(self._threads.values())
            with self._tx() as db:
                unresolved = db.execute(
                    """SELECT id,conversation_id FROM chat_turns
                       WHERE status IN ('queued','running','cancelling')""",
                ).fetchall()
                for row in unresolved:
                    db.execute(
                        """UPDATE chat_turns SET status='unknown',
                           error_code='outcome_unknown',updated_at=? WHERE id=?""",
                        (_now(), row["id"]),
                    )
                    self._event(db, row["conversation_id"], row["id"], "unknown",
                                "Chat 服务已退出；无法确认模型实际完成状态")
        for provider in active:
            closer = getattr(provider, "close", None)
            if callable(closer):
                with suppress(Exception):
                    closer()
        for thread in threads:
            if thread is not threading.current_thread() and thread.is_alive():
                thread.join(timeout=0.3)
