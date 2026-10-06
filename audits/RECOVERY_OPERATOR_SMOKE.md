# Recovery Operator Path Smoke

## Scope

Live browser verification for RoAgent V1.1 stranded-execution reconciliation.

Branch: `feat/unknown-reconciliation-v1`

## Isolated test state

A disposable SQLite database and disposable worktree locator were created under the Windows temporary directory.

The smoke Task was prepared through Runtime Core as:

- state: `running`
- durable execution incarnation present
- active worktree claim present

The production FastAPI adapter served that same database on `127.0.0.1:8000`.
The Vite Runtime Inspector served on `127.0.0.1:5173` and proxied Runtime API paths to the daemon.

No production RoAgent database or real provider process was used.

## Browser evidence

The existing local browser relay was used against a dedicated localhost test tab.

Observed sequence:

1. Runtime Inspector loaded successfully.
2. The prepared `running` Task was inspected by id.
3. The UI rendered `Recover stranded execution` with the exact current Task state and incarnation.
4. The reconcile button was disabled while the quiescence confirmation was unchecked.
5. After a non-empty reason was entered and the explicit external-quiescence confirmation was checked, the button became enabled.
6. Submitting reconciliation called the bounded `POST /tasks/{task_id}/reconcile` path.
7. The Runtime Core transitioned the Task to `failed`.
8. The UI issued a fresh Task read and displayed the authoritative terminal state.
9. The reconciliation panel disappeared after the terminal state was refreshed.
10. The UI displayed `Reconciliation completed and authoritative task state refreshed.`

Machine-readable browser observations:

```text
LOAD    {"text":true,"title":"RoAgent Inspector"}
INSPECT {"buttonDisabled":true,"hasPanel":true,"hasRunning":true}
ARMED   {"buttonDisabled":false,"confirmed":true}
AFTER   {"hasFailed":true,"hasPanel":false,"message":true}
```

## Invariants exercised

- browser did not choose an arbitrary terminal state;
- browser submitted the exact current incarnation;
- explicit quiescence confirmation was required before submission;
- reconciliation could not produce `succeeded`;
- displayed terminal state was refreshed from Runtime API rather than inferred locally.

## Result

**PASS** — the supported local browser recovery path preserves Runtime Core authority and closes the stranded `running` operator flow for the tested branch.
