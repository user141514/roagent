from __future__ import annotations

import pytest

from roagent.runtime_core.errors import TaskNotFoundError
from roagent.runtime_core.runtime import RuntimeCore


def test_list_task_feedback_rejects_missing_task(tmp_path):
    with (
        RuntimeCore(tmp_path / "runtime.sqlite3") as runtime,
        pytest.raises(TaskNotFoundError),
    ):
        runtime.list_task_feedback("task_missing")
