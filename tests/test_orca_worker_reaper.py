"""Orca's own worker-release is the only allowed process cleanup action."""
from __future__ import annotations

from collections import Counter

from roagent.orca_reaper_journal import OrcaReleaseJournal
from roagent.orca_worker_reaper import OrcaUncertain, OrcaWorkerReaper


def row(dispatch, terminal_state="reclaimable", *, worker="succeeded",
        ownership="owned", release="not_requested", resource_id=None):
    return {
        "dispatchId": dispatch,
        "taskId": "task_" + dispatch,
        "runId": "run_example",
        "workerState": worker,
        "dispatchStatus": "completed",
        "agentTerminalHandle": "handle_" + dispatch,
        "terminalState": terminal_state,
        "resource": {
            "id": resource_id or "resource_" + dispatch,
            "ownershipState": ownership,
            "releaseState": release,
            "retainedReason": None,
            "ownerDispatchId": dispatch,
            "originDispatchId": dispatch,
            "terminalHandle": "handle_" + dispatch,
        },
    }


class OrcaFake:
    def __init__(self, workers=None):
        self.workers = workers or []
        self.releases = []
        self.requests = []
        self.online = True
        self.error_on_release = False
        self.runtime_id = "orca-runtime-test-1"

    def __call__(self, *args, timeout=5):
        self.requests.append(args)
        if not self.online:
            raise OrcaUncertain("not_running")
        if args == ("status",):
            return {"runtime": {"reachable": True, "runtimeId": self.runtime_id}}
        if args == ("orchestration", "worker-list"):
            counts = dict(Counter(
                item["terminalState"] for item in self.workers if item["terminalState"]
            ))
            return {"workers": self.workers.copy(), "counts": counts}
        if args[:3] == ("orchestration", "worker-release", "--dispatch"):
            dispatch = args[3]
            self.releases.append(dispatch)
            if self.error_on_release:
                raise OrcaUncertain("transport_timeout")
            return {"dispatchId": dispatch, "state": "released"}
        raise AssertionError("Unexpected Orca RPC: " + repr(args))


def test_only_stable_settled_owned_worker_is_released_after_300_seconds():
    fake = OrcaFake([row("disp_a")])
    now = [1000.]
    reaper = OrcaWorkerReaper(rpc=fake, clock=lambda: now[0])
    assert reaper.tick()["counts"]["reclaimable"] == 1
    now[0] = 1299.
    assert len(reaper.tick()["watching"]) == 1
    assert fake.releases == []
    now[0] = 1300.
    after = reaper.tick()
    assert fake.releases == ["disp_a"]
    assert after["last_release"]["state"] == "released"
    assert reaper.tick()["last_release"]["state"] == "released"
    assert fake.releases == ["disp_a"], "do not double-release the same Dispatch"


def test_active_pinned_unowned_and_uncertain_are_never_killed():
    fake = OrcaFake([
        row("active_a", terminal_state="active", worker="running"),
        row("retained_b", terminal_state="retained"),
        row("unowned_c", ownership="user_owned"),
        row("transfer_d", ownership="transferred"),
        row("stopped_e", terminal_state="retained", worker="stopped"),
        row("pending_f", terminal_state="release_pending"),
        row("unknown_g", terminal_state="release_unknown"),
        row("unsupervised_h", terminal_state="retained", worker="unsupervised"),
    ])
    now = [10.]
    guard = OrcaWorkerReaper(rpc=fake, clock=lambda: now[0])
    guard.tick()
    now[0] += 30_000
    status = guard.tick()
    assert status["watching"] == []
    assert fake.releases == []


def test_fresh_second_native_snapshot_prevents_releasing_taken_over_identity():
    class MutatingOrca(OrcaFake):
        lists = 0

        def __call__(self, *args, timeout=5):
            if args == ("orchestration", "worker-list"):
                self.lists += 1
                if self.lists == 3:
                    self.workers = [row("disp_a", ownership="user_owned")]
            return super().__call__(*args, timeout=timeout)

    fake = MutatingOrca([row("disp_a")])
    now = [0.]
    guard = OrcaWorkerReaper(rpc=fake, clock=lambda: now[0])
    guard.tick()
    now[0] = 301.
    guard.tick()
    assert fake.releases == []


def test_offline_state_forgets_stale_eligibility_without_process_mutation():
    fake = OrcaFake([row("disp_a")])
    now = [0.]
    guard = OrcaWorkerReaper(rpc=fake, clock=lambda: now[0])
    guard.tick()
    fake.online = False
    now[0] = 500.
    output = guard.tick()
    assert output["reachable"] is False
    assert output["watching"] == []
    fake.online = True
    now[0] = 501.
    guard.tick()
    now[0] = 799.
    guard.tick()
    assert fake.releases == []
    now[0] = 801.
    guard.tick()
    assert fake.releases == ["disp_a"]


def test_unknown_release_is_not_retried_by_monitor():
    fake = OrcaFake([row("disp_a")])
    fake.error_on_release = True
    now = [0.]
    guard = OrcaWorkerReaper(rpc=fake, clock=lambda: now[0])
    guard.tick()
    now[0] = 301.
    assert guard.tick()["last_release"]["state"] == "unknown"
    for _ in range(3):
        now[0] += 500
        guard.tick()
    assert fake.releases == ["disp_a"]


def test_duplicate_dispatch_and_identity_change_are_fail_closed():
    fake = OrcaFake([
        row("disp_a"),
        row("disp_a", resource_id="resource_reincarnated"),
    ])
    now = [0.]
    guard = OrcaWorkerReaper(rpc=fake, clock=lambda: now[0])
    guard.tick()
    now[0] = 500.
    assert guard.tick()["watching"] == []
    assert fake.releases == []
    fake.workers = [row("disp_a")]
    guard.tick()
    now[0] = 1001.
    assert guard.tick()["last_release"]["state"] == "released"


def test_per_scan_mutation_budget_is_two():
    fake = OrcaFake([row("disp_a"), row("disp_b"), row("disp_c")])
    now = [0.]
    guard = OrcaWorkerReaper(rpc=fake, clock=lambda: now[0])
    guard.tick()
    now[0] = 350.
    state = guard.tick()
    assert len(fake.releases) == 2
    assert state["counts"]["reclaimable"] == 3
    assert fake.releases == ["disp_a", "disp_b"]


def test_durable_fence_survives_crash_after_unknown_release(tmp_path):
    path = tmp_path / "reaper-ledger.sqlite3"
    fake = OrcaFake([row("disp_a")])
    fake.error_on_release = True
    clock = [100.]
    first = OrcaWorkerReaper(
        rpc=fake, clock=lambda: clock[0], journal_path=path
    )
    first.tick()
    clock[0] = 402.
    unknown = first.tick()
    assert unknown["last_release"]["state"] == "unknown"
    assert unknown["needs_review"] == 1
    assert fake.releases == ["disp_a"]
    assert OrcaReleaseJournal(path).blocked() == {"disp_a"}

    # A fresh API process must never replay this potentially effective close.
    fake.error_on_release = False
    second = OrcaWorkerReaper(
        rpc=fake, clock=lambda: clock[0], journal_path=path
    )
    assert second.state()["last_release"]["state"] == "unknown"
    second.tick()
    clock[0] += 2000
    assert second.tick()["blocked_attempts"] == 1
    assert fake.releases == ["disp_a"]


def test_two_live_reapers_share_one_durable_external_effect_claim(tmp_path):
    path = tmp_path / "reaper-ledger.sqlite3"
    fake = OrcaFake([row("disp_a")])
    clock = [100.]
    first = OrcaWorkerReaper(rpc=fake, clock=lambda: clock[0], journal_path=path)
    second = OrcaWorkerReaper(rpc=fake, clock=lambda: clock[0], journal_path=path)
    first.tick()
    second.tick()
    clock[0] += 301
    first.tick()
    second.tick()
    assert fake.releases == ["disp_a"]
    assert second.state()["blocked_attempts"] == 1
    assert OrcaReleaseJournal(path).blocked() == {"disp_a"}


def test_durable_claim_committed_before_orca_receives_release(tmp_path):
    path = tmp_path / "reaper-ledger.sqlite3"
    class VerifyFence(OrcaFake):
        def __call__(self, *args, timeout=5):
            if args[:3] == ("orchestration", "worker-release", "--dispatch"):
                assert OrcaReleaseJournal(path).blocked() == {args[3]}
            return super().__call__(*args, timeout=timeout)

    fake = VerifyFence([row("disp_a")])
    clock = [0.]
    reaper = OrcaWorkerReaper(rpc=fake, clock=lambda: clock[0], journal_path=path)
    reaper.tick()
    clock[0] = 330.
    assert reaper.tick()["last_release"]["state"] == "released"
    assert OrcaReleaseJournal(path).latest()["state"] == "released"
    assert OrcaReleaseJournal(path).attention_count() == 0


def test_journal_read_error_blocks_termination_without_fallback(tmp_path):
    import sqlite3
    path = tmp_path / "reaper-ledger.sqlite3"
    fake = OrcaFake([row("disp_a")])
    clock = [0.]
    reaper = OrcaWorkerReaper(rpc=fake, clock=lambda: clock[0], journal_path=path)
    reaper.tick()
    with sqlite3.connect(path) as db:
        db.execute("DROP TABLE orca_worker_release_attempts")
    clock[0] = 330.
    state = reaper.tick()
    assert state["reachable"] is False
    assert state["reason"] == "reaper_journal_read_failed"
    assert fake.releases == []


def test_daemon_restart_resets_reclaimable_grace_even_for_matching_dispatch():
    fake = OrcaFake([row("disp_a")])
    now = [100.]
    guard = OrcaWorkerReaper(rpc=fake, clock=lambda: now[0])
    guard.tick()
    now[0] = 450.
    fake.runtime_id = "orca-runtime-test-2"
    state = guard.tick()
    assert fake.releases == []
    assert state["watching"][0]["age_seconds"] == 0
    now[0] = 751.
    assert guard.tick()["last_release"]["state"] == "released"
    assert fake.releases == ["disp_a"]


def test_missing_orca_runtime_identity_blocks_all_releases():
    fake = OrcaFake([row("disp_a")])
    fake.runtime_id = ""
    clock = [100.]
    guard = OrcaWorkerReaper(rpc=fake, clock=lambda: clock[0])
    assert guard.tick()["reason"] == "orca_runtime_identity_missing"
    clock[0] = 1000.
    assert guard.tick()["watching"] == []
    assert fake.releases == []


def test_no_process_names_or_terminal_closes_are_used():
    fake = OrcaFake([row("disp_a")])
    now = [0.]
    guard = OrcaWorkerReaper(rpc=fake, clock=lambda: now[0])
    guard.tick()
    now[0] = 400.
    guard.tick()
    assert not any(
        "terminal-close" in call or "worker-stop" in call or "taskkill" in call
        for call in fake.requests
    )
