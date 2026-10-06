# Goal Operator Path Smoke

## Scope

Live localhost browser verification for RoAgent V1.2 first-class Goal intent.

Branch: `feat/goal-runtime-v1`

## Isolated environment

A disposable SQLite database was created under the Windows temporary directory.

The production FastAPI adapter served the disposable database on `127.0.0.1:8000`.
The Vite Runtime Inspector served on `127.0.0.1:5173` and proxied Runtime API paths to the daemon.

No production RoAgent database or provider execution was used.

## Browser integration finding

The first live attempt rendered the Goal panel but Goal creation did not reach Runtime API.
Direct observation showed:

```text
GET http://127.0.0.1:5173/goals
200 text/html
<Vite index.html>
```

Root cause: `frontend/vite.config.ts` did not proxy `/goals`.

The browser adapter was corrected by adding `/goals` to the existing Runtime API proxy map.
After restart:

```text
GET http://127.0.0.1:5173/goals
200 application/json
[]
```

No Runtime Core or Goal semantics changed for this fix.

## Successful browser flow

Observed sequence:

1. Runtime Inspector loaded and rendered the Goal section.
2. The operator entered a Goal title and acceptance criteria.
3. `Create goal` called the generated Runtime API client.
4. Runtime Core created the Goal and the UI loaded its authoritative projection.
5. The initial Goal→Task projection was empty.
6. A disposable Agent and Goal-bound Task were created through Runtime API.
7. The same Goal was inspected again through the UI.
8. The Goal→Task projection displayed the bound Task id and title.
9. No Goal completion/lifecycle control existed in the browser.

Machine-readable browser observations:

```text
LOAD {"goalSection":true,"title":"RoAgent Inspector"}
CREATED {"goalId":"goal_de4d87a18f74498a99d1bf93c40ba7da","hasError":false,"hasNoTasks":true,"hasProjection":true}
INSPECTED {"hasBoundTask":true,"hasBoundTitle":true,"hasGoalProjection":true,"hasGoalTasks":true,"noCompletionControl":true}
```

## Invariants exercised

- UI uses generated Runtime API routes rather than direct persistence.
- Goal identity and Goal→Task membership are re-read from Runtime Core.
- Browser owns only local display/form state.
- Goal does not gain lifecycle/completion semantics.
- Task binding remains an explicit Runtime Core relation.

## Result

**PASS** — the local Goal operator path supports create, inspect and Goal→Task projection while preserving Runtime Core authority and the V1.2 scope boundary.
