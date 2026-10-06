"""SQLite persistence boundary for Runtime Core."""

from __future__ import annotations

import sqlite3
from collections.abc import Iterable, Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from .errors import RuntimeInvariantError

SCHEMA_VERSION = 3

_INITIAL_SCHEMA = """
CREATE TABLE IF NOT EXISTS agents (
    agent_id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    state TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS commands (
    command_id TEXT PRIMARY KEY,
    kind TEXT NOT NULL,
    target_id TEXT NOT NULL,
    payload_hash TEXT NOT NULL,
    issued_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS command_receipts (
    command_id TEXT PRIMARY KEY REFERENCES commands(command_id) ON DELETE CASCADE,
    status TEXT NOT NULL,
    result_json TEXT NOT NULL,
    completed_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS events (
    sequence INTEGER PRIMARY KEY AUTOINCREMENT,
    event_id TEXT NOT NULL UNIQUE,
    event_type TEXT NOT NULL,
    aggregate_type TEXT NOT NULL,
    aggregate_id TEXT NOT NULL,
    command_id TEXT NOT NULL,
    causation_id TEXT,
    correlation_id TEXT,
    occurred_at TEXT NOT NULL,
    payload_json TEXT NOT NULL,
    FOREIGN KEY(command_id) REFERENCES commands(command_id)
);

CREATE INDEX IF NOT EXISTS idx_events_aggregate
    ON events(aggregate_type, aggregate_id, sequence);

CREATE TABLE IF NOT EXISTS observations (
    observation_id TEXT PRIMARY KEY,
    classification TEXT NOT NULL,
    source TEXT NOT NULL,
    kind TEXT NOT NULL,
    subject_id TEXT NOT NULL,
    incarnation_id TEXT,
    value_json TEXT NOT NULL,
    observed_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_observations_task_incarnation
    ON observations(subject_id, incarnation_id, observed_at);

CREATE TABLE IF NOT EXISTS goals (
    goal_id TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    acceptance_criteria TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS tasks (
    task_id TEXT PRIMARY KEY,
    agent_id TEXT NOT NULL REFERENCES agents(agent_id),
    goal_id TEXT REFERENCES goals(goal_id),
    title TEXT NOT NULL,
    state TEXT NOT NULL,
    incarnation_id TEXT,
    result_json TEXT,
    evidence_observation_id TEXT REFERENCES observations(observation_id),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_tasks_agent ON tasks(agent_id, state);
CREATE INDEX IF NOT EXISTS idx_tasks_goal ON tasks(goal_id, state);

CREATE TABLE IF NOT EXISTS artifacts (
    artifact_id TEXT PRIMARY KEY,
    task_id TEXT NOT NULL REFERENCES tasks(task_id),
    name TEXT NOT NULL,
    kind TEXT NOT NULL,
    locator TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_artifacts_task
    ON artifacts(task_id, created_at);

CREATE TABLE IF NOT EXISTS topics (
    topic_id TEXT PRIMARY KEY,
    name TEXT NOT NULL UNIQUE,
    payload_schema TEXT NOT NULL,
    reliability TEXT NOT NULL CHECK(reliability IN ('reliable', 'best_effort')),
    durability TEXT NOT NULL CHECK(durability IN ('retained', 'volatile')),
    history TEXT NOT NULL CHECK(history IN ('keep_last', 'keep_all')),
    depth INTEGER NOT NULL CHECK(depth > 0),
    ttl_seconds REAL CHECK(ttl_seconds IS NULL OR ttl_seconds > 0),
    deadline_seconds REAL CHECK(deadline_seconds IS NULL OR deadline_seconds > 0),
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS topic_subscriptions (
    subscription_id TEXT PRIMARY KEY,
    topic_id TEXT NOT NULL REFERENCES topics(topic_id),
    subscriber_agent_id TEXT NOT NULL REFERENCES agents(agent_id),
    created_at TEXT NOT NULL,
    removed_at TEXT
);

CREATE UNIQUE INDEX IF NOT EXISTS idx_topic_subscriptions_one_active
    ON topic_subscriptions(topic_id, subscriber_agent_id)
    WHERE removed_at IS NULL;

CREATE INDEX IF NOT EXISTS idx_topic_subscriptions_topic
    ON topic_subscriptions(topic_id, created_at);

CREATE TABLE IF NOT EXISTS topic_messages (
    message_id TEXT PRIMARY KEY,
    topic_id TEXT NOT NULL REFERENCES topics(topic_id),
    payload_json TEXT NOT NULL,
    published_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_topic_messages_topic
    ON topic_messages(topic_id, published_at);

CREATE TABLE IF NOT EXISTS topic_deliveries (
    delivery_id TEXT PRIMARY KEY,
    message_id TEXT NOT NULL REFERENCES topic_messages(message_id),
    subscriber_agent_id TEXT NOT NULL REFERENCES agents(agent_id),
    created_at TEXT NOT NULL,
    acknowledged_at TEXT,
    UNIQUE(message_id, subscriber_agent_id)
);

CREATE INDEX IF NOT EXISTS idx_topic_deliveries_message
    ON topic_deliveries(message_id, created_at);

CREATE INDEX IF NOT EXISTS idx_topic_deliveries_subscriber_pending
    ON topic_deliveries(subscriber_agent_id, created_at)
    WHERE acknowledged_at IS NULL;

CREATE TABLE IF NOT EXISTS liveliness_leases (
    lease_id TEXT PRIMARY KEY,
    task_id TEXT NOT NULL REFERENCES tasks(task_id),
    holder_id TEXT NOT NULL,
    incarnation_id TEXT NOT NULL,
    acquired_at TEXT NOT NULL,
    renewed_at TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    released_at TEXT
);

CREATE UNIQUE INDEX IF NOT EXISTS idx_liveliness_leases_one_active_per_task
    ON liveliness_leases(task_id)
    WHERE released_at IS NULL;

CREATE INDEX IF NOT EXISTS idx_liveliness_leases_expiry
    ON liveliness_leases(expires_at)
    WHERE released_at IS NULL;

CREATE TABLE IF NOT EXISTS resources (
    resource_id TEXT PRIMARY KEY,
    kind TEXT NOT NULL,
    locator TEXT NOT NULL,
    created_at TEXT NOT NULL,
    UNIQUE(kind, locator)
);

CREATE TABLE IF NOT EXISTS resource_claims (
    claim_id TEXT PRIMARY KEY,
    resource_id TEXT NOT NULL REFERENCES resources(resource_id),
    owner_task_id TEXT NOT NULL REFERENCES tasks(task_id),
    generation INTEGER NOT NULL,
    acquired_at TEXT NOT NULL,
    released_at TEXT,
    UNIQUE(resource_id, generation)
);

CREATE UNIQUE INDEX IF NOT EXISTS idx_resource_claims_one_active_exclusive
    ON resource_claims(resource_id)
    WHERE released_at IS NULL;

CREATE TABLE IF NOT EXISTS task_feedback (
    feedback_id TEXT PRIMARY KEY,
    task_id TEXT NOT NULL REFERENCES tasks(task_id),
    sequence INTEGER NOT NULL,
    message TEXT NOT NULL,
    payload_json TEXT NOT NULL,
    created_at TEXT NOT NULL,
    UNIQUE(task_id, sequence)
);

CREATE INDEX IF NOT EXISTS idx_task_feedback_order
    ON task_feedback(task_id, sequence);
"""

_MIGRATION_1_TO_2 = """
CREATE TABLE IF NOT EXISTS goals (
    goal_id TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    acceptance_criteria TEXT NOT NULL,
    created_at TEXT NOT NULL
);

ALTER TABLE tasks ADD COLUMN goal_id TEXT REFERENCES goals(goal_id);

CREATE INDEX IF NOT EXISTS idx_tasks_goal ON tasks(goal_id, state);
"""

_MIGRATION_2_TO_3 = """
CREATE TABLE IF NOT EXISTS artifacts (
    artifact_id TEXT PRIMARY KEY,
    task_id TEXT NOT NULL REFERENCES tasks(task_id),
    name TEXT NOT NULL,
    kind TEXT NOT NULL,
    locator TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_artifacts_task
    ON artifacts(task_id, created_at);
"""


class SQLiteStore:
    """Owns the SQLite connection and transaction boundary for Runtime Core."""

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.__connection = sqlite3.connect(self.path, isolation_level=None)
        self.__connection.row_factory = sqlite3.Row
        self.__connection.execute("PRAGMA foreign_keys = ON")
        self.__connection.execute("PRAGMA busy_timeout = 5000")
        self.__connection.execute("PRAGMA journal_mode = WAL")
        self._initialize_schema()

    def _initialize_schema(self) -> None:
        current = int(self.__connection.execute("PRAGMA user_version").fetchone()[0])
        if current > SCHEMA_VERSION:
            raise RuntimeInvariantError(
                f"database schema {current} is newer than runtime schema {SCHEMA_VERSION}"
            )
        if current not in (0, 1, 2, SCHEMA_VERSION):
            raise RuntimeInvariantError(
                f"database schema {current} is unsupported before the first public release"
            )

        if current == 0:
            body = _INITIAL_SCHEMA
        elif current == 1:
            body = (
                f"{_MIGRATION_1_TO_2}\n"
                f"{_MIGRATION_2_TO_3}\n"
                f"{_INITIAL_SCHEMA}"
            )
        elif current == 2:
            body = f"{_MIGRATION_2_TO_3}\n{_INITIAL_SCHEMA}"
        else:
            body = _INITIAL_SCHEMA

        script = (
            "BEGIN IMMEDIATE;\n"
            f"{body}\n"
            f"PRAGMA user_version = {SCHEMA_VERSION};\n"
            "COMMIT;"
        )
        try:
            self.__connection.executescript(script)
        except BaseException:
            if self.__connection.in_transaction:
                self.__connection.rollback()
            raise

    @property
    def schema_version(self) -> int:
        return int(self.__connection.execute("PRAGMA user_version").fetchone()[0])

    def fetchone(
        self,
        query: str,
        parameters: Iterable[Any] = (),
    ) -> sqlite3.Row | None:
        return self.__connection.execute(query, tuple(parameters)).fetchone()

    def fetchall(
        self,
        query: str,
        parameters: Iterable[Any] = (),
    ) -> list[sqlite3.Row]:
        return self.__connection.execute(query, tuple(parameters)).fetchall()

    @contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        self.__connection.execute("BEGIN IMMEDIATE")
        try:
            yield self.__connection
        except BaseException:
            self.__connection.rollback()
            raise
        else:
            self.__connection.commit()

    def close(self) -> None:
        self.__connection.close()
