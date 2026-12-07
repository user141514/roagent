"""True separate OS processes compete for one Orca release claim."""
from __future__ import annotations

import multiprocessing as mp

from roagent.orca_reaper_journal import OrcaReleaseJournal


def _claim_from_process(path, start, outcomes):
    journal = OrcaReleaseJournal(path)
    if not start.wait(timeout=10):
        outcomes.put("timeout")
        return
    outcomes.put(journal.claim("dispatch-race-001", "resource-001", "terminal-001"))


def test_sqlite_release_claim_is_atomic_across_real_windows_processes(tmp_path):
    context = mp.get_context("spawn")
    start = context.Event()
    outcomes = context.Queue()
    journal_path = tmp_path / "reaper.sqlite3"
    first = context.Process(
        target=_claim_from_process, args=(journal_path, start, outcomes),
    )
    second = context.Process(
        target=_claim_from_process, args=(journal_path, start, outcomes),
    )
    first.start()
    second.start()
    try:
        start.set()
        results = [outcomes.get(timeout=17) for _ in range(2)]
        assert sorted(results) == [False, True]
    finally:
        for child in (first, second):
            child.join(timeout=5)
            if child.is_alive():
                child.terminate()
                child.join(timeout=5)
    assert first.exitcode == 0
    assert second.exitcode == 0
    assert OrcaReleaseJournal(journal_path).blocked() == {"dispatch-race-001"}
    assert OrcaReleaseJournal(journal_path).attention_count() == 1
