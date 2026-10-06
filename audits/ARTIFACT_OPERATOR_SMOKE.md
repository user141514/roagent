# Artifact Operator Path Smoke

## Scope

Live localhost browser verification for RoAgent V1.3 first-class Artifact references.

Branch: `feat/artifact-runtime-v1`

## Isolated environment

A disposable SQLite database was created under the Windows temporary directory.

The production FastAPI adapter served that database on `127.0.0.1:8000`.
The Vite Runtime Inspector served on `127.0.0.1:5173`.

A disposable active Agent and one pending Task were created before the browser run.

No production RoAgent database, provider execution or real user output file was used.

## Browser flow

Observed sequence:

1. Runtime Inspector loaded and rendered the Artifact section.
2. The operator entered the pending Task id, Artifact name, kind and locator.
3. `Register artifact` submitted the reference through the generated Runtime API client.
4. The UI displayed the created Artifact projection and Task→Artifact references.
5. `Inspect artifact` re-read the Artifact by id.
6. `Load task artifacts` re-read the Task→Artifact projection.
7. No upload, download or delete control existed.
8. The UI text explicitly stated that Artifact registration does not prove locator existence, own the file, or complete the Task.
9. A direct authoritative Task read after registration still returned `pending`, with no result and no terminal evidence.

Machine-readable browser observations:

```text
LOAD {"artifactSection":true,"title":"RoAgent Inspector"}
CREATED {"artifactId":"artifact_50107931953045348bf6f18990d77768","hasError":false,"hasLocator":true,"hasName":true,"hasProjection":true,"hasTaskReferences":true}
INSPECTED {"hasArtifactId":true,"hasReference":true,"hasTaskId":true,"noDelete":true,"noDownload":true,"noUpload":true,"scopeHint":true}
TASK {"status":200,"state":"pending","result":null,"evidence":null}
```

## Invariants exercised

- browser writes Artifact state only through Runtime API;
- browser re-reads Artifact and Task→Artifact projections from Runtime Core;
- registration does not mutate Task lifecycle;
- registration does not synthesize Task result or terminal evidence;
- Artifact remains a reference rather than a content store;
- no upload/download/delete/existence-truth surface leaked into V1.3.

## Result

**PASS** — the local Artifact operator path supports register, inspect and Task→Artifact projection while preserving Runtime Core authority and lifecycle/evidence separation.
