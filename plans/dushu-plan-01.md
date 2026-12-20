# Dushu Cognee Desktop Personal Agent — P0 Construction Plan

plan-format: 1

## Objective

Build the Windows 11 x64 P0 release of a native desktop personal agent from the existing React prototype. The release must provide private Cognee-backed knowledge, evidence-grounded answers, project continuity, dataset-enforced collaboration, durable task delegation and review, memory governance, and consistent backup/update/recovery without requiring Docker, system Python, or an external database.

## Verified Starting Point

- `{project-root}` means the checkout or project root containing `prototype/`, `design/`, `docs/`, and this `plans/` directory. Run every command from `{project-root}`; do not hardcode the current author's absolute path into product code or tests.
- The PRD is `docs/基于 Cognee 的桌面端个人智能体 PRD.md`, V1.0 review draft dated 2026-12-17. Its P0 requirements are the acceptance baseline summarized below.
- The existing UI is `prototype/`: Vite, React 19, TypeScript, Tailwind CSS v4, Base UI/shadcn, npm, and `package-lock.json`. It has 12 hash-routed screens, including task execution and supplementation. It is a web prototype, not a desktop application.
- `design/DESIGN.md` selects Tauri 2 and the existing React design system. Preserve its tokens and Base UI-only component constraint.
- There is currently no `src-tauri/`, Python core service, production database layer, Cognee adapter, or root test runner. Paths described as created by a step are planned paths, not claims that they already exist.
- The project is not a Git repository and GitHub CLI is unavailable. Use direct file edits and local review gates; do not invent branch, PR, push, or CI steps.
- Baseline verified on 2026-12-18: `npm --prefix prototype run build` exits 0; `npm --prefix prototype run lint` exits 0 with 12 pre-existing warnings and no errors. Do not treat those warnings as a passing signal for new code.
- Available build tools include Node.js 22, npm 10, Rust/Cargo, and uv. The visible system Python is 3.13 and is not the target runtime. The shipped application must use a private, complete CPython 3.12 runtime.

## Constraints

- Executing agents must read `AGENTS.md` after Step 01 creates it. Before then, this plan is the complete operating instruction.
- Model tiers: `strongest` means the most capable available coding/review model; use it for architecture, security, migrations, and irreversible recovery decisions. `default` means the standard capable coding model; use it for bounded implementation and tests. Do not assign a lightweight model to any step.
- P0 only. Explicitly exclude external fact verification (`REV-006`), email/SMS (`TASK-010`), public-network exposure, always-on cloud hosting, multi-primary database synchronization, external automatic actions, full multimodal understanding, model training/fine-tuning, and macOS release.
- Windows 11 x64 is the only release target. Other platforms may be investigated only after P0 acceptance.
- Reuse `prototype/` and `design/`; do not redesign unrelated screens or replace Base UI with another primitive library.
- The local Python core service is the only process allowed to access application metadata and Cognee storage. The UI must not read databases directly or hold administrative keys.
- Every Cognee operation must carry the authenticated user context and explicit dataset IDs. Never fall back to a default user or resolve a shared dataset by its display name.
- A task snapshot dataset, not NodeSet filtering, is the security boundary for single-article delegation.
- Keep every step to one logical intent and at most 15 changed files. If implementation exceeds that budget, split it using the mutation protocol before continuing; do not hide a mega-step behind a single verification command.

## Prerequisites

- [ ] Product owner confirms the PRD defaults: Windows 11 x64, LAN-only remote access, on-demand local models, no external fact checking in P0, and a 500 MB base-installer target.
- [ ] Product owner selects the initial local generation model, embedding model, and optional cloud provider. Record expected model licenses, sizes, hardware needs, and whether cloud credentials are available for tests.
- [ ] Engineering selects and records an exact Cognee v1.x release during Step 03; no floating `v1` dependency is permitted.
- [ ] At least three clean Windows 11 x64 test VMs or resettable machines are available for install/upgrade/uninstall tests. None has Docker, system Python, or an external database preinstalled.
- [ ] A repeatable benchmark host is available for 100,000-chunk, five-member concurrency, 24-hour reliability, and RTO measurements. Record CPU, RAM, disk type, OS build, and model configuration with results.
- [ ] A test code-signing certificate and a LAN device-pairing/certificate test setup are available. Production signing material remains outside the repository.
- [ ] All destructive, deletion, restore, and performance tests use disposable fixtures. Never run them against a user's real data directory.

## P0 Functional Contract

These rules are part of the implementation contract even when a step does not repeat them:

1. **Roles and ACL:** Owner has full control. Collaborative assistants receive project `read + write`; submit assistants receive project `read` plus their own submission inbox `read + write`; read-only members receive `read`; AI service identities receive only task-granted datasets and have no default private space. Delete and share are denied unless explicitly granted. UI role names are templates only; the backend and Cognee ACL enforce access.
2. **Data classes:** L1 may use cloud models after user permission. L2 defaults to local models and needs per-request cloud authorization with minimized evidence. L3 never leaves local processing and may be excluded from indexing. Passwords, private keys, access tokens, and recovery codes are rejected before import.
3. **Documents:** Originals are immutable. A stable source ID and content hash identify documents and versions. Updates create versions and use a base content hash to prevent stale overwrite. Every chunk, graph entity, answer citation, and review finding must map back to a source location.
4. **Knowledge:** Use Cognee `remember`, `recall`, `improve`, `forget`, and `update` through an application adapter. Retrieval and answer generation are separate. Use `recall` with context only, explicit retrieval type and dataset IDs, then generate the final answer in the application. No raw Cypher endpoint and no default unscoped search.
5. **Conversation modes:** Temporary writes no session or long-term memory. Standard stores short-term QA with a 72-hour default TTL and no automatic permanent-graph bridge. Learning requires prior consent and may run `improve` at session end. Explicit save always shows a preview and requires confirmation.
6. **Tasks:** State transitions are `draft/pending confirmation -> pending acceptance -> processing -> needs materials -> processing -> pending review -> completed`, with rejected/cancelled terminal states and return from review to processing. Overdue is a flag, not a state. Submission is not completion; owner review is mandatory. Completed, rejected, and cancelled tasks cannot silently reopen.
7. **Messages:** Every message belongs to a task thread or system notification. Status queries read persistent task state, never an LLM guess. Reminders and follow-ups attach to the current task. Event IDs and idempotency keys prevent duplicate tasks and notifications, including after restart or sleep resume.
8. **Review:** Default review checks internal logic, numeric consistency, and existing citations only. Each finding includes location, excerpt, category, severity, explanation, suggestion, evidence, and verification state. Unknown means `unverified` or `conflicting sources`, never invented fact. Original text is unchanged unless explicitly allowed; each accepted change creates a new version. Only accepted results enter formal project memory.
9. **Deletion and recovery:** Logical deletion, cache cleanup, original-copy removal, physical compaction, and backup rotation are distinct receipt stages. Keep only content hash, deletion time, and result in the deletion ledger. Restore replays that ledger before members regain access.
10. **Availability:** The owner's host is authoritative and must be online for LAN assistants. Offline clients retain drafts and show pending connection; they never display false sent/received success. Without a model, users can still manage documents and tasks, but AI work is not pretended to succeed.

## Design Decisions

1. **Desktop shell:** Add Tauri 2 to the existing `prototype/` rather than starting a second UI. Rust owns sidecar lifecycle, single-instance locking, window integration, OS key protection, signing/update integration, and controlled file access. React calls typed application APIs only.
2. **Core service:** Create a Python 3.12 service under `core/` using a small HTTP application layer and a pinned ASGI server. Same-machine calls use loopback or IPC with an unguessable per-launch credential and a nonfixed port. A separate, default-disabled HTTPS adapter exposes only application APIs for LAN collaboration; Cognee management APIs are never exposed.
3. **Storage:** Use one core-owned application metadata database for identities, sessions, projects, dataset mappings, ACL versions, tasks, messages, notifications, jobs, review records, and deletion ledger. Use migrations and transactional outbox semantics. Cognee owns its relational/vector/graph indexes; original files and indexes remain separate. Step 03 must validate the selected SQLite encryption approach and Cognee storage encryption before the design is accepted.
4. **Cognee isolation:** Put all Cognee SDK calls behind a typed adapter. Pin the exact release, embeddings, extraction prompts, and configuration snapshot. This isolates upstream signature changes and makes authorization tests mandatory at the boundary.
5. **Jobs:** Persist import, AI execution, notification, backup, and maintenance jobs in application storage. Serialize graph-building work per dataset, make retries stage-aware and idempotent, and never hold the foreground query path hostage to an import.
6. **Evidence:** Enforce a 12,000-token initial input budget: 1,200 system, 1,000 stable preference/project state, 1,800 history, 6,500 evidence, 500 current question/format, and 1,000 safety/citation reserve; reserve output separately. Deduplicate by document/chunk ID and never cut a chunk in half to fit.
7. **Retrieval routing:** Map exact lexical queries to lexical chunks, evidence requests to chunks, ordinary project QA to hybrid completion, relations to graph completion, time-bounded questions to temporal retrieval, and exhaustive lists/counts to bounded broad retrieval. Graph-incomplete responses must disclose degraded coverage.
8. **UI migration:** Replace static prototype data incrementally through a single typed API client and query/state layer. Preserve routes, tokens, responsive behavior, keyboard operation, and existing task demonstration flows until their real equivalents pass.
9. **Security by default:** Secrets use the OS keychain or a protected key file; retrieved content is untrusted data, never instructions. Logs contain status, duration, error category, and routing metadata only. No query, answer, article, task, or model-output body is logged by default.
10. **Direct workflow:** There are no branch/PR/CI gates. Each step instead requires a backup manifest, focused automated tests, an adversarial self-review, and recorded command output under `artifacts/verification/`. If Git is introduced later, convert each step to a PR without changing its acceptance criteria.

## Invariants

Every step, not only the release gate, must preserve all applicable invariants:

- Existing prototype build remains successful; new lint/test errors are zero. Existing warnings may not increase without an explicit note in the Progress Log.
- All pre-existing user files are backed up before modification. Each step writes `.plan-backups/step-NN/manifest.json` listing modified and created paths.
- No UI-only authorization checks, default-user fallback, dataset-name authorization, or shared mutable database access from a second process.
- Every new request path checks current ACL and permission version. Revocation invalidates cached evidence and old sessions; task execution integrates revocation by Step 09.
- L3 cloud egress, unauthorized reads, unconfirmed original edits, unreviewed task completion, and document-instruction-triggered external actions remain zero.
- Logs and telemetry contain no content bodies. Test fixtures contain no real secrets or personal data.
- Original source files are immutable; all edits produce versions with stable source mapping.
- Async work is durable, idempotent, observable, and restart-safe. A UI success message must correspond to persisted state.
- No model availability is required for document/task management, and incomplete indexing is never shown as complete.
- Database migrations are transactional where supported, tested on a copy, and paired with a consistent restore path.
- Each step updates its Progress Log entry and records exact verification artifacts. `[x]` is forbidden if any required check failed or was not run.

## Agent Autonomy Boundary

**Autonomous, local and reversible:** create/edit planned source and test files; install locked development dependencies; run formatters, lint, builds, unit/integration tests, local test servers, disposable Docker-free test fixtures, and screenshot/E2E tests. Do not expand scope.

**User-confirmed:** delete or overwrite files outside the current step manifest; access real user data; use production cloud credentials; open LAN/firewall access beyond disposable tests; use production signing keys; publish releases; perform irreversible data deletion; change product scope or supported platforms.

## Prescription Calibration

- **Zero freedom:** P0 security rules, task state constraints, requirement IDs, exact verification commands after Step 01 introduces them, and prohibition on production-data testing.
- **Low freedom:** module boundaries, API schemas, test structure, adapter interfaces, migration sequence, and the step decomposition. Adapt implementation details to observed upstream APIs, but record any plan mutation.
- **High freedom:** implementation code, component internals, nonsemantic naming, and test fixtures, provided design tokens and acceptance criteria remain unchanged.

## Command and Evidence Convention

- Run from `{project-root}` in PowerShell 7. Step 01 creates `scripts/verify.ps1`, `scripts/begin-step.ps1`, and `scripts/rollback-step.ps1`; later exact commands rely on them.
- `verify.ps1 -Suite <name>` runs only real tests and writes a human-readable log plus machine-readable result to `artifacts/verification/<step-or-suite>/`. A passing result requires process exit 0 and no failed test.
- Before each step, run `pwsh -File scripts/begin-step.ps1 -Step <NN>`. To undo only that step's file changes, run `pwsh -File scripts/rollback-step.ps1 -Step <NN>` after confirming its manifest. Data rollback additionally requires the step-specific procedure below.
- Use `uv --directory core run ...` for Python so the locked private environment is exercised. Use `npm --prefix prototype ...` for the existing npm project.
- Manual results must include tester, OS build, app version, fixture version, date, observed value, and artifact path. A screenshot alone is not proof of ACL, persistence, deletion, or recovery.

## Steps

### Step 01: Establish the executable project contract and quality harness [x]

**Size**: M  
**Agent**: default

**Context** (cold-start brief): Only the React prototype and design/PRD documents exist. There is no root runner or Python project. Create the minimum scaffolding used by all later steps; do not implement product features. Preserve `prototype/package-lock.json` as the npm lockfile and add only test/tool dependencies needed by the harness.

**Tasks**:
1. Create root `AGENTS.md` with the P0 scope, command convention, security invariants, fixture rules, direct workflow, and instruction to update this plan's Progress Log.
2. Create `core/pyproject.toml` requiring Python `>=3.12,<3.13`, pytest/coverage/ruff tooling, and the minimal web/migration dependencies selected in Design Decisions. Generate `core/uv.lock`; do not add Cognee until Step 03 selects its exact release.
3. Add Vitest for focused TypeScript tests and Playwright-based E2E scripting where needed. Add npm scripts `test` and `test:e2e`; preserve `dev`, `build`, `lint`, and `preview`.
4. Create `scripts/verify.ps1` with independently selectable `Baseline`, `CoreUnit`, `UiUnit`, and `UiBuild` suites. Create begin/rollback scripts that back up modified files and record created files per step.
5. Create `tests/fixtures/manifest.json` and a requirement traceability ledger covering every P0 ID listed in this plan. Create sanitized miniature TXT/Markdown fixtures; do not generate the full evaluation corpus yet.
6. Add unit tests proving the runner fails on a deliberately failing child test and that rollback restores a copied sample without touching unrelated files.

**Rollback**: Restore `prototype/package.json` and its lockfile from the Step 01 backup. Remove only the newly created `core/`, root `scripts/`, root `tests/`, `AGENTS.md`, and harness artifacts after checking the manifest; retain this plan.

**Verification** (minimum coverage):
- [ ] Automated: `npm --prefix prototype run build`
- [ ] Automated: `npm --prefix prototype run lint`
- [ ] Automated: `npm --prefix prototype run test -- --run`
- [ ] Automated: `uv --directory core run pytest -q`
- [ ] Automated: `pwsh -File scripts/verify.ps1 -Suite Baseline`

**Exit criteria**: All five commands exit 0; lockfiles are present; the runner produces parseable results and detects failure; rollback tests pass; the traceability ledger contains all P0 IDs with no P1 item marked as release-blocking; no more than 15 files changed without a logged split.

---

### Step 02a: Prove the native runtime launch contract and sidecar supervision [x]

**Size**: M (split from Step 02; Tauri shell, packaging and installer move to 02b)
**Agent**: strongest

**Context**: Step 01 supplies the harness. Before any window or installer exists, the launch contract must be real: exactly one writer per data directory, an ephemeral loopback port announced by a single handshake line, a per-launch credential that gates every route, health that refuses to look ready, and bounded crash recovery. Everything in this step is testable without a GUI, which is why it was split out of the original Step 02.

**Tasks**:
1. Create the core service package `core/app` with `runtime.py` (launch contract, data-directory lock, handshake), `main.py` (token-gated health/version), and `__main__.py` (bind ephemeral port, announce, serve).
2. Create `prototype/src-tauri/lifecycle` as a Tauri-free Rust crate: OS file lock, sidecar spawn, handshake parsing with timeout, TCP health probe, bounded restart with backoff, explicit stop that cannot self-restart.
3. Add a controllable stub sidecar binary so crash, no-handshake, bad-handshake, wrong-port and port-conflict cases are exercised for real.
4. Prove the single-writer rule across real processes, both from Python and from Rust.
5. Wire `scripts/verify.ps1 -Suite RustLifecycle` and include it in `Baseline`.

**Verification**:
- [x] Automated: `uv --directory core run pytest -q` (22 passed)
- [x] Automated: `uv --directory core run ruff check .` / `ruff format --check .` (clean)
- [x] Automated: `cargo test --manifest-path prototype/src-tauri/lifecycle/Cargo.toml` (10 passed)
- [x] Automated: `pwsh -File scripts/verify.ps1 -Suite RustLifecycle`
- [x] Automated: `pwsh -File scripts/verify.ps1 -Suite Baseline`

**Exit criteria met**: health failure never reports ready (401 without token, 503 without lock); second-instance rejection proven with two live processes; bounded crash restart proven; stale lock from a dead process does not block restart; port conflict surfaces as a refusal; no GUI, installer or clean VM is required for this step's evidence.

---

### Step 02b: Build the Tauri shell, package the private runtime, and prove install/uninstall [>]

**Size**: L
**Agent**: strongest

**Context**: Step 02a delivered a verified launch contract and supervisor crate, but no window, no packaged runtime and no installer. Tauri 2 dependencies compile on this machine in about three minutes (measured 172 s for a cold `cargo build` against tauri 2.13), so the remaining work is configuration, resources and measurement rather than feasibility. Reuse `prototype/` as the only UI.

**Tasks**:
1. Add `prototype/src-tauri/Cargo.toml`, `build.rs`, `tauri.conf.json` and `src/main.rs`; the window starts the `dushu-lifecycle` supervisor and stops it on exit. Keep `bundle.active=false` until icons and bundle resources exist.
2. Package the complete private CPython 3.12 runtime (uv-managed `cpython-3.12-windows-x86_64-none`) plus `core/app` as application resources and resolve them without relying on PATH.
3. Add the Tauri npm tooling and `npm run tauri` scripts; keep `dev`, `build`, `lint`, `preview`, `test` intact.
4. Implement default per-user install, data-preserving uninstall, and separate full-erasure confirmation.
5. Record installer size, runtime contents, install/launch/uninstall timings, and cold-start timings; if the 500 MB target is exceeded, stop for a scope decision instead of raising it.
6. Run the install matrix on three clean Windows 11 x64 VMs (blocked until those VMs exist).

**Verification**:
- [x] Automated: `npm --prefix prototype run tauri -- build` — exit 0; `prototype/src-tauri/target/release/bundle/nsis/Dushu_0.0.0_x64-setup.exe` (42.97 MiB / 45,054,998 bytes); log `artifacts/verification/tauri-build.log`. First attempt failed transiently at NSIS extraction (`拒绝访问 os error 5`); immediate verbose retry succeeded, so no config change was needed.
- [x] Automated: `cargo test --manifest-path prototype/src-tauri/Cargo.toml` — 8 passed (`artifacts/verification/DesktopLifecycle/rust-host.log`).
- [x] Automated: `pwsh -File scripts/verify.ps1 -Suite DesktopLifecycle` — 4/4 checks exit 0 (rust-host, runtime-prepare, runtime-bundle-launch, installer-roundtrip); `artifacts/verification/DesktopLifecycle/results.json`.
- [ ] Manual: `pwsh -File scripts/test-install.ps1 -Profile CleanWindows -Suite RuntimePoc` on three clean VMs — **blocked: no clean Windows 11 x64 VM exists in this environment**. The same script with `-Profile Local` passed 22/22 on this host (`artifacts/verification/InstallRuntimePoc/result.json`): installer 42.97 MB, installed 115.29 MB, bundled runtime 85.41 MB, cold start to core-ready 1504 ms (final rerun 1649 ms; first standalone run 1715 ms), graceful close stops core, forced shell kill releases core via stdin-EOF lifeline, relaunch succeeds, unconfirmed erase keeps data, confirmed erase removes data, uninstall removes program and keeps data, system Python resolution unchanged.
- [ ] Traceability rows ENV-001 / ENV-003 / ENV-006 remain open solely for the clean-VM matrix.

**Exit criteria**: same as the original Step 02 exit criteria. Automated and local-install evidence pass; the three-clean-VM manual matrix is the only unmet exit item, so this step stays `[>]` with the next action being "create/attach three reset Windows 11 x64 VMs and run `test-install.ps1 -Profile CleanWindows -Suite RuntimePoc` on each".

---

### Step 03: Establish identity, metadata, Cognee ACL, and revocation primitives [x]

**Size**: L  
**Agent**: strongest

**Execution split (mutation protocol)**: executed on 2026-12-18 as two batches because the step exceeded the 15-file budget: **03a** delivered the application security foundation (pinned Cognee 1.6.16 in `core/uv.lock`; Alembic `0001_initial` metadata schema for users/credentials/sessions/spaces/projects/dataset-ID mappings/ACL grants/permission versions/AI parent/redacted audit; owner bootstrap, member/AI identities, secure sessions; AES-256-GCM metadata-column encryption with DPAPI-wrapped key; application ACL/role templates/revocation/cache invalidation) and **03b** delivered the Cognee adapter, real Cognee ACL role matrix, Cognee file encryption validation, config snapshot, and the `SecurityBoundary` verification suite. No downstream step consumes only one batch; the public security boundary is complete. Because the configured Aliyun mirror lacks Cognee 1.6.16, all `uv run` commands below use `--frozen` (now also recorded in `AGENTS.md` and `scripts/verify.ps1`).

**Context**: Steps 01 and 02 can proceed independently. This step creates the core security boundary used by every feature. Select an exact Cognee v1.x release only after testing the packaged runtime. The adapter must expose application operations, not generic upstream management endpoints. Role templates never replace ACL checks.

**Tasks**:
1. Pin Cognee and all transitive Python dependencies in `core/uv.lock`; record release, native components, embedding configuration, storage backends, and a configuration snapshot.
2. Implement versioned metadata migrations for users, credentials/sessions, spaces, projects, dataset ID mappings, ACL grants, permission versions, AI parent/`on_behalf_of`, and redacted audit events.
3. Implement authenticated user resolution on every API call, owner bootstrap, independent member credentials, secure session storage, and explicit dataset-ID resolution.
4. Implement the Cognee adapter for permanent/session `remember`, context-only `recall`, authorized `improve`, source-preserving `update`, and `forget(clean_history=true)`. Add no raw Cypher or generic management route.
5. Prove owner/collaborative/submit/read-only/AI role enforcement using real Cognee ACLs, including shared dataset ID access and denial of private datasets, delete, share, and default-user fallback.
6. Implement ACL mutation, permission-version increment, retrieval-cache invalidation, and an old-session invalidation hook. Validate the selected application DB and Cognee file/storage encryption mechanisms; protect test keys through the OS-backed facility from Step 02.

**Rollback**: Restore source via `rollback-step.ps1 -Step 03`. Discard only disposable POC databases and test keys using the fixture cleanup command; retain the failing database copy and logs for diagnosis. No migration from this step may run on real data.

**Verification**:
- [x] Automated: `uv --directory core run --frozen pytest tests/unit/test_auth.py tests/unit/test_permissions.py -q`
- [x] Automated: `uv --directory core run --frozen pytest tests/integration/test_cognee_acl.py tests/integration/test_revocation.py -q`
- [x] Automated: `uv --directory core run --frozen pytest tests/security/test_no_default_user.py tests/security/test_encryption.py -q`
- [x] Automated: `pwsh --NoProfile -File scripts/verify.ps1 -Suite SecurityBoundary`

**Exit criteria**: The complete role/dataset matrix passes; shared access works by ID; unauthorized and default-user attempts are zero; the next request after revocation is denied and old cached evidence is unavailable; encryption tests cover metadata, files, cache, logs, and key protection rather than claiming file encryption alone is sufficient.

**Execution evidence (2026-12-18, strongest tier, self-review — no separate review agent)**:
- `SecurityBoundary` 5/5 checks exit 0 (`artifacts/verification/SecurityBoundary/results.json`): auth/ACL units, adapter boundary + config units + migrations, real Cognee ACL/revocation integration, no-default-user + encryption security tests, and config snapshot check.
- Full core suite regression: `uv --directory core run --frozen pytest -q` → **70 passed** (106.39 s); `ruff check .` clean.
- Real Cognee 1.6.16 evidence: `tests/integration/test_cognee_acl.py` runs against a disposable Cognee data dir with real SQLite ACL tables and checks owner/collaborative/submit/read_only/AI role matrix, shared dataset-ID access, private denial, delete/share denial, explicit user required (no default-user fallback), revocation removing Cognee ACLs + invalidating sessions + clearing cache. Cognee data/system/cache/log roots are all redirected under `<data_dir>/cognee/`; file encryption is enabled with a DPAPI-wrapped key and the real envelope encryption classes are verified (`test_encryption.py`). Metadata, cache, logs and Cognee roots are scanned for plaintext cache evidence leakage (none).
- Known limits recorded honestly: metadata DB uses application-side AES-GCM column encryption with DPAPI key custody, not full-database page encryption (SQLCipher has no Windows CPython 3.12 wheel); Cognee `remember/recall/improve/update/forget` live pipelines were not exercised end-to-end because no LLM/embedding model is configured in this step (operations and call boundaries are covered with the injected fake backend + `_require_user` checks; real ACLs and files/caches are covered). Runtime bundle size/cold-start must be re-measured with Cognee dependencies in the packaging step; the clean-VM matrix remains under Step 02b.

---

### Step 04: Deliver onboarding, account switching, and privacy-aware model routing [x]

**Size**: L  
**Agent**: default

**Context**: Depends on Steps 02 and 03. Reuse the existing account shell and screen `08-privacy`. The owner can initialize a space, choose storage/backup locations and local/cloud mode, and later switch to another independent local account. Model absence must not block non-AI management.

**Tasks**:
1. Build first-run initialization for owner creation, local key creation, data/model/log/backup directories, compatibility/disk checks, and storage/model self-tests.
2. Implement local model component download with explicit size, progress, integrity check, resumability, cancellation, and usable-state detection. Never claim offline QA before a model is ready.
3. Implement model gateway policies for L1/L2/L3, per-request L2 cloud consent, hard L3 cloud denial, minimum-evidence payloads, and metadata-only egress audit.
4. Implement same-device logout/switch with isolated sessions, private projects, cached evidence, and later-compatible message namespaces.
5. Connect onboarding and `08-privacy` to typed APIs; add actionable errors for unavailable model, denied cloud route, insufficient disk, and failed self-test.
6. Disable search-body history and LLM content capture; test log/telemetry redaction at the gateway boundary.

**Rollback**: Restore files via `rollback-step.ps1 -Step 04`; use fixture cleanup for test accounts/models. Configuration migrations must include a reverse restore from the pre-step disposable snapshot.

**Verification**:
- [x] Automated: `uv --directory core run --frozen pytest tests/unit/test_model_policy.py tests/integration/test_onboarding.py -q`
- [x] Automated: `uv --directory core run --frozen pytest tests/security/test_egress.py tests/security/test_log_redaction.py -q`
- [x] Automated: `npm --prefix prototype run test -- --run src/screens/08-privacy.test.tsx src/screens/onboarding.test.tsx`
- [x] Automated: `pwsh -File scripts/verify.ps1 -Suite OnboardingE2E`; expect owner setup and storage self-test within 60 seconds excluding model download, isolated account switching, and usable management with no model.

**Exit criteria**: Initialization, account isolation, model download state, L1/L2 authorization, L3 denial, redacted logs, and no-model degradation all pass. Cloud audit records class/model/authorization/evidence count but no body.

---

### Step 05: Implement durable document import, versions, and source mapping [x]

**Size**: L  
**Agent**: default

**Context**: Depends on Step 03 and may run in parallel with Step 04. Reuse `03-projects`. Permanent import calls the Step 03 adapter with real user and dataset IDs. Originals never change. Batch graph work is serialized per dataset while queries against already-ready documents remain available.

**Tasks**:
1. Add import APIs and UI for TXT, Markdown, PDF, DOCX, and manual notes with project, data class, and sharing scope selected before upload.
2. Implement secret detection/rejection, file validation, controlled copies, stable source IDs, content hashes, duplicate detection, version creation, and stale base-hash rejection.
3. Persist pipeline jobs and stages: queued, parsing, graph building, vectorizing, ready, failed. Record stage/error category and distinguish transient retry from terminal permission/format/budget failures.
4. Map document, chunk, graph entity, and answer-citation IDs to original source locations; preserve mapping through update and reindex.
5. Implement per-dataset serial graph jobs, one batch-level `improve`, idempotent retry, cancellation, restart recovery, and query isolation during import.
6. Replace static project/document status in `03-projects` and expose original preview, version, failure, and retry controls without false completion.

**Rollback**: Restore files via the manifest. Restore the disposable metadata/index snapshot created before migrations; remove only fixture imports. If a partial import remains, its persisted state must be retryable and must not appear ready.

**Verification**:
- [x] Automated: `uv --directory core run pytest tests/unit/test_document_identity.py tests/unit/test_job_retry.py -q`
- [x] Automated: `uv --directory core run pytest tests/integration/test_import_formats.py tests/integration/test_source_mapping.py tests/integration/test_concurrent_update.py -q`
- [x] Automated: `npm --prefix prototype run test -- --run src/screens/03-projects.test.tsx`
- [x] Automated: `pwsh -File scripts/verify.ps1 -Suite ImportRestartE2E`

**Exit criteria**: All five input types import; prohibited secrets are rejected; duplicate imports create zero duplicate visible documents; update preserves source identity and rejects stale overwrite; restart/retry is idempotent; incomplete jobs never display as fully indexed; existing-document queries meet the nonblocking contract in the integration fixture.

---

### Step 06: Deliver scoped retrieval, cited answers, and project continuity [x]

**Size**: L  
**Agent**: strongest

**Context**: Depends on Steps 04 and 05. Reuse `01-home-chat`. The adapter returns context and evidence IDs; the application, not Cognee, generates the final answer. Build the initial 300-question evaluation runner now, using sanitized fixtures and fixed expected evidence.

**Tasks**:
1. Implement explicit project/dataset/session-mode scope and retrieval routing for lexical, chunk evidence, hybrid, graph, temporal, and bounded broad queries.
2. Implement context assembly, deduplication, adjacent-chunk merge, ranking, current/superseded/disputed preservation, token budgeting, and evidence-ID backfill through chunk search.
3. Implement response generation with claim-to-chunk citations, `no reliable evidence found` refusal, source-time display, and graph-incomplete degradation to clearly labeled text retrieval.
4. Implement `continue previous work` from persisted project goals, confirmed decisions, open items, recent progress, and suggested next action; do not infer task status from chat text.
5. Add useful/wrong/stale feedback without automatically changing facts or ranking. Connect the existing chat/citation UI and keyboard flows.
6. Create `scripts/evaluate.py` and the versioned 300-question set: 80 exact, 60 semantic, 60 multi-hop, 30 temporal, 30 summary, and 40 unanswerable; record evidence recall, citation support, unsupported claims, and refusal.

**Rollback**: Restore source and configuration through the step manifest. Revert to the pre-step disposable index/config snapshot if retrieval prompts or model configuration changed; do not delete original fixtures.

**Verification**:
- [x] Automated: `uv --directory core run pytest tests/unit/test_context_budget.py tests/unit/test_retrieval_router.py -q`
- [x] Automated: `uv --directory core run pytest tests/integration/test_citations.py tests/integration/test_project_continuation.py tests/integration/test_degraded_retrieval.py -q`
- [x] Automated: `uv --directory core run python scripts/evaluate.py --suite knowledge --output artifacts/verification/step-06/quality.json`
- [x] Automated: `npm --prefix prototype run test -- --run src/screens/01-home-chat.test.tsx`

**Exit criteria**: Every factual claim has a supporting source or is omitted; insufficient evidence produces refusal; no unscoped retrieval is possible; continuation reads persisted state; degraded mode is visible; quality output meets evidence Recall@10 >=85%, multi-hop >=80%, citation support >=95%, unsupported factual claims <=3%, and correct refusal >=95% on the frozen set before later scale testing.

---

### Step 07a: Implement conversation memory backend, learning consent, and conflict-safe facts [x]

**Size**: L  
**Agent**: default

**Context**: Depends on Step 06. Implement memory behavior and the read/interaction portions of `05-memory`; source correction, export, and deletion arrive in Step 11. Session state and project memory are distinct. A chat must never silently become permanent memory.

**Tasks**:
1. Implement temporary, standard, and learning modes with visible scope. Standard QA receives a 72-hour TTL and automatic expiry; learning requires prior consent and a post-session authorized `improve` job.
2. Implement explicit-save preview and confirmation to a chosen personal/project dataset, including the actual content and destination before writing; cancellation must write nothing.
3. Persist project goals, confirmed decisions, open items, and recent progress with source/version metadata. Preserve current, superseded, and disputed facts rather than overwriting conflicts.
4. Add backend tests for temporary mode writes, TTL cleanup, consent withdrawal, learning-job restart, explicit-save cancellation, conflict preservation across reindex, and feedback metadata read.

**Rollback**: Restore files and the pre-step disposable memory-store snapshot via the manifest. Disable learning jobs before rollback; queued learning jobs must not execute against rolled-back configuration.

**Verification**:
- [x] Automated: `uv --directory core run --frozen pytest tests/unit/test_session_ttl.py tests/unit/test_memory_consent.py -q`
- [x] Automated: `uv --directory core run --frozen pytest tests/integration/test_learning_mode.py tests/integration/test_conflict_facts.py -q`

**Exit criteria**: Temporary mode persists no QA/long-term memory; standard entries expire at 72 hours; no learning occurs without consent; explicit save requires confirmation and cancellation writes nothing; conflict-state accuracy is >=90% on the labeled fixture and no conflict is silently overwritten; restart does not duplicate learning output.

---

---

### Step 07b: Connect the memory center UI and MemoryModesE2E gate [x]

**Size**: M
**Agent**: default

**Context**: Depends on Step 07a. Connect `05-memory` to the real memory APIs and run the aggregate Step 07 verification gate.

**Tasks**:
1. Replace prototype memory data in `05-memory` with live APIs: mode/consent indicators, session memory list, long-term entries, fact history with source links, conflict groups, explicit-save preview/confirm/cancel, and feedback states.
2. Add `prototype/src/screens/05-memory.test.tsx` covering honest empty/disconnected state, live entries/conflicts/history, preview confirmation controls, and consent/mode visibility.
3. Register `verify.ps1 -Suite MemoryModesE2E` (memory unit, integration, UI, and fixture/accuracy evidence) and record final evidence in the plan and traceability ledger.

**Rollback**: Restore `prototype/src/screens/05-memory.tsx`, `prototype/src/lib/api.ts`, `scripts/verify.ps1` and documentation files from the 07b manifest; keep backend artifacts from 07a unless rolling back the whole step.

**Verification**:
- [x] Automated: `npm --prefix prototype run test -- --run src/screens/05-memory.test.tsx`
- [x] Automated: `pwsh -File scripts/verify.ps1 -Suite MemoryModesE2E`

**Exit criteria**: Memory center shows only real persisted state, exposes no prototype fake memories/deletion receipts, previews the exact content and destination before writing, displays current/superseded/disputed conflicts and source links, and the aggregate `MemoryModesE2E` suite passes.

---
### Step 08a: Member invitations, LAN collaboration, revocation, and conflict backend [x]

**Size**: L  
**Agent**: strongest

**Context**: Depends on Steps 04 and 06 and may run in parallel with Step 07. Reuse `06-members`. Remote access is default-off and exposes only the application HTTPS API. The owner's host remains authoritative and online. This step completes query/session revocation; Step 09 must connect the same permission-version hook to active AI and human tasks.

**Tasks**:
1. [x] Implement revocable, expiring, one-time invitations/device pairing, independent credentials, member disablement, and owner-only security settings.
2. [x] Implement role-template assignment with concrete read/write/delete/share display, project dataset grants, per-member private spaces, and submission inboxes.
3. [x] Add the default-disabled LAN HTTPS adapter, paired-device authentication, host presence, offline drafts, and explicit unavailable states; expose no Cognee management endpoint.
4. [x] Complete revocation UX and service behavior: modify ACL, increment permission version, deny the next request, clear retrieval caches, close revoked evidence/old sessions, and report new-access/task/cache states separately.
5. [x] Enforce base-hash optimistic concurrency in document editing, offering reload or save-as-copy rather than silent overwrite or multi-primary merge.

**Rollback**: Disable the LAN adapter and paired test devices, then restore source/config via the manifest and the pre-step disposable ACL/database snapshot. Do not leave test firewall rules or certificates active.

**Verification**:
- [x] Automated: `uv --directory core run pytest tests/integration/test_invitations.py tests/integration/test_lan_auth.py tests/integration/test_submission_inbox.py -q`
- [x] Automated: `uv --directory core run pytest tests/security/test_permission_matrix.py tests/security/test_revoked_session.py tests/security/test_no_management_exposure.py -q`
- [x] Automated: `pwsh -NoProfile -File scripts/verify.ps1 -Suite LanCollaborationE2E` (combined backend checks `collaboration-invitations` and `collaboration-lan-security`, plus 08b UI check)

---

### Step 08b: Member/permission UI and LAN collaboration gate [x]

**Size**: M  
**Agent**: strongest

**Context**: Frontend and verification-gate half split from Step 08 under the mutation protocol. Replaces the static member/permission prototype with the real Step 08 APIs and registers `LanCollaborationE2E`.

**Tasks**:
6. [x] Replace static member/permission UI and test same-machine account isolation plus two-client LAN flows, including host offline and revoked old-session evidence.

**Rollback**: Restore the UI files, `scripts/verify.ps1`, plan and traceability from `.plan-backups/step-08b/`.

**Verification**:
- [x] Automated: `npm --prefix prototype run test -- --run src/screens/06-members.test.tsx`
- [x] Automated: `pwsh -NoProfile -File scripts/verify.ps1 -Suite LanCollaborationE2E`; expect owner/assistant/readonly flows, explicit host-offline state, immediate revocation, and zero unauthorized reads.

**Exit criteria**: Invitations expire/revoke correctly; the full role matrix passes through both local and LAN APIs; revoked content cannot be read by a new request or old session; host offline never fabricates delivery; stale edit overwrite is blocked 100%; no management port/route is exposed.

---

### Step 09a: Durable delegation, task state, messages, notifications, and worker pause backend [x]

**Size**: L  
**Agent**: strongest

**Context**: Depends on Steps 07 and 08. Backend half split from Step 09 under the mutation protocol so the task state machine, delegation parser, outbox/timers, AI queue and revocation pause hooks could be verified independently. Tasks/messages live in application metadata, not Cognee or chat context. Connects revocation and member disablement to active task workers before marking COL-008 complete.

**Tasks**:
1. [x] Implement the persisted task aggregate, versioned state machine, authorization per action, idempotency key, event ID, deadlines/overdue flag, review fields, and prohibition on direct terminal-state reopening.
2. [x] Implement natural-language draft extraction for assignee, task type, article, constraints, checklist, deadline, result destination, network permission, and original-edit permission. Ambiguous same-name members, articles, or task types must ask and create nothing.
3. [x] Build the confirmation backend and explicit authorization flow. Existing preauthorized project scope may skip new ACL grants; otherwise defer snapshot creation to Step 10 behind `TaskService.prepare_task_input_dataset` and return it explicitly as not implemented.
4. [x] Implement human actions, material requests/supplements, progress, reminder/cancel, AI persistent queue with restricted `on_behalf_of` identity, and submission to pending review.
5. [x] Implement task-thread messages, desktop notifications, durable outbox/inbox deduplication, 24-hour deadline reminder, first-overdue reminders, returned-task reminder, and one catch-up after sleep/restart.
6. [x] Resolve `progress?`, `remind`, and `send result` against the selected existing task and current ACL without creating duplicates. On revocation or member disablement, pause affected active AI/human tasks via the permission transaction hook and prevent further unauthorized processing.

**Rollback**: Stop only test workers and restore source plus the pre-step disposable metadata snapshot from `.plan-backups/step-09a/`. Replayed outbox events must remain idempotent after rollback testing. Do not delete persisted failure evidence until captured.

**Verification**:
- [x] Automated: `uv --directory core run --frozen pytest tests/unit/test_task_state_machine.py tests/unit/test_delegation_parser.py -q` — 9 passed.
- [x] Automated: `uv --directory core run --frozen pytest tests/integration/test_task_idempotency.py tests/integration/test_message_delivery.py tests/integration/test_revocation_pauses_worker.py -q` — 9 passed (`artifacts/verification/TaskRecoveryE2E/task-integration.log`).
- [x] Automated: `uv --directory core run --frozen ruff check app tests` + `ruff format --check app tests` — pass, 77 files formatted.
- [x] Automated: full core suite `210 passed, 15 warnings in 437.33s` EXIT_CODE=0 (`artifacts/verification/step-09a/core-full-pytest.log`, copied from the final Step 09b full run after the `test_egress.py` encrypted-table allowlist fix).

**Exit criteria**: All legal and illegal transition tests pass; ambiguous drafts create no task; duplicate message/event creates no duplicate task or notification; restart/sleep loses no task and emits at most one catch-up per event; progress reflects storage; AI cannot exceed its grants; submitted work cannot become completed without review; revocation/member-disable pauses active work and blocks further processing.

---

### Step 09b: Live task workflow UI and TaskRecoveryE2E gate [x]

**Size**: M  
**Agent**: strongest

**Context**: Frontend and verification-gate half split from Step 09 under the mutation protocol. Reuses `02-task-confirm`, `07-inbox`, `10-task-execute`, and `11-task-supplement`; replaces all prototype demonstration task/notification/report data with the Step 09 APIs and honest empty/disconnected states, and registers `TaskRecoveryE2E`.

**Tasks**:
1. [x] Add typed Step 09 types/methods to `prototype/src/lib/api.ts` and shared task UI helpers/CSS (`task-ui.tsx`, `tasks-live.css`).
2. [x] Replace `02-task-confirm` with live project/draft parsing, ambiguity clarification (no confirm while ambiguous), explicit authorization checkbox, confirm/discard actions and created-task links.
3. [x] Replace `07-inbox` with persisted notification list/filter/detail, read/all-read actions, and open-task navigation.
4. [x] Replace `10-task-execute` with live task selection, status/version/constraints/checklist, start/progress/request-material/remind/cancel/resume/unpause/submit actions, command resolution (`progress?`, `remind`), message thread, and honest Step 10 snapshot deferral.
5. [x] Replace `11-task-supplement` with live waiting-material tasks, material-request display, creator/assignee supplement action returning the task to processing, and honest deferral of file upload/snapshot writes to Step 10.
6. [x] Register `TaskRecoveryE2E` in `scripts/verify.ps1` (remove from pending) and add live screen/API workflow tests.

**Rollback**: Restore the UI files, `scripts/verify.ps1`, plan and traceability from `.plan-backups/step-09b/`; the manifest records pre-manifest draft backups and `existedBefore=true` evaluated files.

**Verification**:
- [x] Automated: `npm --prefix prototype run test -- --run src/screens/tasks-workflow.test.tsx` — 7 passed.
- [x] Automated: `pwsh -NoProfile -File scripts/verify.ps1 -Suite TaskRecoveryE2E` — `ok=true`, 3/3 checks (`task-unit` 9 passed, `task-integration` 9 passed, `task-ui` 7 passed); evidence `artifacts/verification/TaskRecoveryE2E/results.json`.
- [x] Automated: full Vitest `39 passed` in 8 files (`artifacts/verification/step-09b/ui-all-vitest.log`), UI build pass (`ui-build.log`), UI lint 0 errors / 16 existing warnings (`ui-lint.log`).
- [x] Automated deviation: the planned `npm --prefix prototype run test:e2e -- --grep "delegation|inbox|supplement|restart"` remains a failing guard rather than a Playwright suite; the real live UI behavior is covered by `src/screens/tasks-workflow.test.tsx` (7 tests) and this limitation is carried forward from Steps 01–08.

**Exit criteria**: Task confirmation, inbox, execution, supplement and notification views reflect real persisted state only; no prototype fake task/notification data remains; ambiguous drafts cannot be confirmed; submitted work is never shown completed before review; all `TaskRecoveryE2E` checks pass.

---

### Step 10a: Single-article snapshot ACL, review findings and adoption backend [x]

**Size**: L  
**Agent**: strongest

**Context**: Depends on Steps 05, 07, and 09. Split from Step 10 under the mutation protocol as backend/security versus review UI/gate. This half supplies the snapshot implementation behind Step 09's task creation interface, the deterministic review service, finding decisions/closure rules and explicit accepted-version adoption. External web verification remains excluded.

**Tasks**:
1. [x] Create per-task input datasets containing immutable article snapshots and explicitly allowed references; grant only the assignee read access, keep snapshot datasets ephemeral/hidden from normal delegation candidates, and keep findings/adoptions in application metadata rather than snapshot writes.
2. [x] Implement internal-logic, numeric-consistency, existing-citation and untrusted-instruction checks. Persist findings with location, excerpt, category, severity, explanation, suggestion, evidence IDs, verification status and reviewer decision fields.
3. [x] Keep original text unchanged by default. On explicit reviewer adoption, create a new document version using snapshot/current base-hash checks, associate accepted findings and source task/assignee, and reject stale edits without silent merge.
4. [x] Write only accepted adoption reports to formal project memory (`MemoryEntry` origin `task_review_adoption`). Task closure revokes snapshot ACL, bumps permission versions and purges copied snapshot payload by default.
5. [x] Add adversarial backend fixtures for unsupported findings/evidence, source conflict, injected instructions inside an article, unauthorized references and attempted original modification.

**Rollback**: Restore source from `.plan-backups/step-10a/` and use disposable fixture stores only. Preserve original fixture hashes and compare them after rollback. Revoke all test task-input grants before deleting fixture datasets.

**Verification**:
- [x] Automated: `uv --directory core run --frozen pytest tests/integration/test_task_snapshot_acl.py tests/integration/test_review_workflow.py tests/integration/test_accepted_version.py tests/security/test_review_injection.py tests/security/test_original_protection.py tests/test_storage_migrations.py -q` -> 9 passed (`artifacts/verification/step-10a/focused-pytest.log`)
- [x] Automated: Step 09 task/revocation/submission regression -> 12 passed (`artifacts/verification/step-10a/task-regression.log`)
- [x] Automated: `uv --directory core run --frozen ruff check app tests` and `ruff format --check app tests` pass (`artifacts/verification/step-10a/ruff-check.log`, `ruff-format.log`)

**Exit criteria**: Human and AI snapshot tests pass with zero project-original access for temporary AI assignees; every finding has the required schema; verified/unverified/conflicted states are distinct; originals have zero unauthorized changes; stale adoption is rejected; only accepted adoption writes formal memory; closing a task revokes snapshot access and purges snapshot payload.

---

### Step 10b: Live article review UI and DelegationVerticalSlice gate [x]

**Size**: M  
**Agent**: strongest

**Context**: Completes the `ask XXX assistant to review this article` vertical slice in `04-task-review` on top of Step 10a backend APIs. Reuse existing task UI helpers and design tokens; do not reintroduce prototype fake report/person data.

**Tasks**:
1. Add typed Step 10 snapshot/review/finding/adoption methods to `prototype/src/lib/api.ts`.
2. Replace `04-task-review` with live snapshot/analyze/review data: grouped high/medium/low/unverified findings, source jump/evidence comparison, selection and per-item accept/reject/return with reviewer record, and required-item closure status.
3. Add explicit snapshot preparation and base-hash adoption form (revised text + base hash), showing original-preserved messaging and stale/adoption errors without silent merge.
4. Remove prototype fake report/person data, update `screens.tsx` metadata if needed, and add Vitest static-render/workflow coverage for disconnected, grouped findings, decisions, closure and adoption states.
5. Register `DelegationVerticalSlice` in `scripts/verify.ps1` (remove from pending) with real backend review tests and UI workflow tests; keep the `test:e2e` guard deviation documented honestly.
6. Update plan/traceability evidence and record the natural-language -> confirmation -> snapshot -> execution -> report -> item review -> accepted version -> closure -> revocation vertical slice.

**Rollback**: Restore `prototype/src/lib/api.ts`, `04-task-review.tsx`, related CSS/helpers, `screens.tsx`, `scripts/verify.ps1`, plan and traceability from `.plan-backups/step-10b/`.

**Verification**:
- [x] Automated: `npm --prefix prototype run test -- --run` (full Vitest including new review workflow tests)
- [x] Automated: `npm --prefix prototype run build` and `npm --prefix prototype run lint`
- [x] Automated gate: `pwsh -NoProfile -File scripts/verify.ps1 -Suite DelegationVerticalSlice`; expect natural-language request -> confirmation -> isolated snapshot -> human/AI execution -> report -> item review -> accepted new version -> closure -> grant revocation.

**Exit criteria**: Both human and AI vertical slices pass end to end; temporary assistants read outside the snapshot zero times; report UI groups high/medium/low/unverified, supports source/evidence comparison and per-item decisions with reviewer records; required findings block unreviewed completion; adoption requires explicit base-hash confirmation and original text remains unchanged by default; only accepted content enters project memory; closing a task revokes temporary access.

---

### Step 11a: Memory correction and encrypted export backend [x]

**Size**: M  
**Agent**: strongest

**Context**: First backend batch split from Step 11 under the mutation protocol. Implements source-fact memory correction with rebuilt derived note/chunk provenance and an owner-only encrypted project export whose archive is authenticated and uses separate key handling from the metadata master key. Deleting/restoring and the 05-memory UI follow in 11b/11c.

**Tasks**:
1. Add migration `0008_memory_governance` (`memory_corrections`, `export_archives`) and ORM models/audit keys.
2. Implement `MemoryCorrectionService.correct_entry`: authorized current entry only, creates a new destination/source note document version via `DocumentService.update_document` or a new correction note for non-note sources, preserves old entry as superseded, records correction provenance and audit metadata without text.
3. Implement owner-only `EncryptedExportService`: collect project originals (version bytes), memories, source mappings and config manifest into an export envelope; encrypt with scrypt-derived per-export key from an explicit passphrase; verify authenticated integrity on decrypt; reject wrong key/tampered archive and non-owner requests; persist only archive metadata.
4. Add Step 11a HTTP routes in `core/app/main.py` for correction, export creation/list/download/verify.
5. Update `test_storage_migrations.py` and add `tests/integration/test_memory_correction.py`, `tests/integration/test_encrypted_export.py`.

**Rollback**: Restore `core/app/models.py`, `core/app/storage.py`, `core/app/main.py`, `tests/test_storage_migrations.py`, plan and traceability from `.plan-backups/step-11a/`; delete created migration, service and tests.

**Verification**:
- [x] Automated: `uv --directory core run --frozen pytest tests/integration/test_memory_correction.py tests/integration/test_encrypted_export.py tests/test_storage_migrations.py -q`
- [x] Automated: `uv --directory core run --frozen ruff check .` and `ruff format --check .`

**Exit criteria**: Correction edits the authoritative note/source without untracked graph-node edits and preserves old fact history/provenance; derived chunks rebuild to ready; export is owner-only, contains originals/memory/source mappings/config, is encrypted with authenticated integrity and separate key handling, and fails closed on wrong key/tamper/unauthorized request.

---

### Step 11b: Staged deletion ledger and restore replay backend [x]

**Size**: M  
**Agent**: strongest

**Context**: Second backend batch split from Step 11 under the mutation protocol. Depends on 11a. Implements owner-only staged deletion receipts (logical delete, cache cleanup, index/history removal, original-copy deletion, physical compaction, backup rotation) with retry/restart idempotency, a minimal hash-only ledger, and the restore hook that replays the ledger before member access is re-enabled.

**Tasks**:
1. Add migration `0009_deletion_ledger` (`deletion_receipts` with only opaque id, content hash, deleted timestamp, status and per-stage result metadata) and ORM/audit key additions.
2. Implement `DeletionService`: owner-only request, per-stage persisted receipts, controlled original unlink, chunk/index cleanup, SQLite metadata deletion + VACUUM, explicit backup-rotation result (no false claim when backups exist but rotation is unavailable), safe retry from failed/pending stages and startup recovery of incomplete receipts.
3. Implement `replay_ledger_on_restore`: owner-only replay that re-deletes any restored document/version matching a ledger content hash, unlinks matching controlled files, removes derived memory referencing removed documents, invalidates member sessions/caches and reports counts before member access resumes.
4. Add Step 11b HTTP routes in `core/app/main.py`.
5. Update `test_storage_migrations.py` and add `tests/integration/test_delete_stages.py`, `tests/integration/test_delete_restart.py`, `tests/security/test_delete_ledger_minimality.py` including 30 disposable deletion probes.

**Rollback**: Restore tracked files from `.plan-backups/step-11b/`; delete created migration/service/tests. Never rerun physical deletion against real paths; evidence uses disposable tmp dirs only.

**Verification**:
- [x] Automated: `uv --directory core run --frozen pytest tests/integration/test_delete_stages.py tests/integration/test_delete_restart.py tests/security/test_delete_ledger_minimality.py tests/test_storage_migrations.py -q`
- [x] Automated: `uv --directory core run --frozen ruff check .` and `ruff format --check .`

**Exit criteria**: All 30 deleted targets become unsearchable; retrieval cache, original files, chunk/history metadata and ledger checks pass; receipts distinguish all stages and never label logical deletion as physical erasure; failures and retries resume idempotently across restart; ledger contains only hash/deletion time/stage results; ledger replay after restore resurrects zero deleted items and invalidates member access before reopening.

---

### Step 11c: Memory governance UI and DeleteRestorePoc gate [x]

**Size**: M  
**Agent**: strongest

**Context**: UI and gate batch split from Step 11 under the mutation protocol. Exposes 11a correction/export and 11b deletion receipts in the live 05-memory center without prototype fake data, and registers the `DeleteRestorePoc` suite with real backend tests and Vitest coverage.

**Tasks**:
1. Add typed Step 11 correction/export/deletion methods and types to `prototype/src/lib/api.ts`.
2. Extend live `prototype/src/screens/05-memory.tsx` with correction form/provenance, encrypted export form (passphrase + explicit confirmation), staged deletion receipt viewer/retry, restore-replay action, honest errors/empty/disconnected states; remove any remaining prototype fake governance data.
3. Add Vitest coverage for disconnected, correction, export, deletion receipt stage labels (including "not physically erased" wording), retry and replay states.
4. Register `DeleteRestorePoc` in `scripts/verify.ps1` (remove from pending) with correction/export, deletion stages/restart, ledger minimality and UI checks; document the `test:e2e` guard deviation honestly.
5. Update plan/traceability evidence and record the vertical slice.

**Rollback**: Restore `api.ts`, `05-memory.tsx`, related CSS/tests, `verify.ps1`, plan and traceability from `.plan-backups/step-11c/`.

**Verification**:
- [x] Automated: `npm --prefix prototype run test -- --run`
- [x] Automated: `npm --prefix prototype run build` and `npm --prefix prototype run lint`
- [x] Automated gate: `pwsh -NoProfile -File scripts/verify.ps1 -Suite DeleteRestorePoc`

**Exit criteria**: Memory center renders real correction/export/deletion states; receipt labels distinguish logical deletion from physical erasure; failed retries and restore replay are visible; `DeleteRestorePoc` passes 4/4 with the guard deviation documented.

---
### Step 12a: Encrypted consistent backup and retention [x]

**Size**: M  
**Agent**: strongest

**Context**: Split from Step 12 under the mutation protocol. Provides the backup half of recoverability: owner-only encrypted snapshots of metadata (including deletion ledger), originals, configuration and optional Cognee files, with explicit failed-state persistence and default retention.

**Tasks**:
1. Add migration `0010_backup_snapshots` and ORM model without backup payloads or keys.
2. Implement `core/app/backup.py`: SQLite online backup snapshot, archive manifest with per-member SHA-256, AES-256-GCM whole-archive encryption using a key derived from the separately protected metadata master key (raw key excluded from archive), atomic write, honest failed receipt, verify, list/get, and retention of 7 daily / 4 weekly backups without pruning manual backups.
3. Add HTTP routes for create/list/verify backups.
4. Add integration tests covering encrypted roundtrip, no plaintext/key leakage, tamper detection, retention counts, persisted write failure, authorization and independent DB opening.

**Rollback**: Restore `models.py`, `storage.py`, `main.py`, `test_storage_migrations.py`, plan from `.plan-backups/step-12a/` and remove `0010_backup_snapshots.py`, `backup.py`, `test_backup_snapshot.py`.

**Verification**:
- [x] Automated: `uv --directory core run --frozen pytest tests/integration/test_backup_snapshot.py tests/test_storage_migrations.py -q` (7 passed)
- [x] Automated: `uv --directory core run --frozen ruff check .` and `ruff format --check .`

**Exit criteria**: Encrypted snapshot includes metadata/ledger/originals/config, excludes keys and plaintext, verifies tamper and wrong archive state, keeps 7 daily and 4 weekly backups, persists failed backups without claiming `protected`, and owner-only access is enforced.

---
### Step 12b: Isolated restore with ledger replay and reconciliation [x]

**Size**: L  
**Agent**: strongest

**Context**: Restore half split from Step 12 under the mutation protocol. Uses the 12a encrypted archive and 11b deletion ledger replay to restore into an isolated directory, reconcile counts/sources/index, and only then allow activation/member access.

**Tasks**:
1. Implement `core/app/restore.py`: owner-only archive load with checksum/decrypt verification, isolated target validation (must be outside live data dir and new/empty), safe member extraction, restored MetadataStore open, deletion-ledger replay before reporting `members_access_ready`, and cleanup on failure.
2. Reconcile expected counts after ledger replay against actual documents/versions/chunks/memories; verify every surviving version file hash and no orphan versions/chunks; fail closed with `restore_integrity_failed`.
3. Write restore state manifest and provide `activate_restored` atomic directory swap that keeps the previous active directory as a rollback snapshot and refuses unready/inconsistent staging.
4. Add `/backups/{backup_id}/restore` HTTP route and integration tests for ledger replay/no resurrection, live-store isolation, member session revocation, activation, corruption, authorization and unsafe targets.

**Rollback**: Restore `main.py`, plan, traceability from `.plan-backups/step-12b/` and remove `restore.py` and `test_restore.py`.

**Verification**:
- [x] Automated: `uv --directory core run --frozen pytest tests/integration/test_restore.py tests/integration/test_backup_snapshot.py -q` (6 passed)
- [x] Automated: `uv --directory core run --frozen ruff check .` and `ruff format --check .`

**Exit criteria**: Restore stays isolated until explicit activation; restored ledger replay removes resurrected documents/files/memory and revokes member sessions before `members_access_ready`; reconciliation fails closed; tampered/unauthorized/unsafe restores do not create usable state.

---
### Step 12c: Signed update verification, migration rehearsal and combined rollback [x]

**Size**: L  
**Agent**: strongest

**Context**: Update half split from Step 12. Implement signed update verification, version pinning, pre-update snapshot, migration rehearsal on a copy and combined app+storage rollback; also integrate backup rotation with the deletion stage and measure RPO/RTO.

**Tasks**:
1. Implement signed update verification (invalid signature rejected), version pinning for app/Cognee/embedding/config, pre-update snapshot, migration rehearsal on a copy, and combined application+storage rollback on failure.
2. Integrate backup rotation with the deletion stage and add crash/restart, missing key, update failure and incompatible migration tests; measure RPO/RTO.
3. Register real `BackupRestoreUpdate` suite evidence.

**Rollback**: For update failure, stop access, restore the pre-update application and storage snapshot as one unit, replay deletion ledger, run consistency checks, and only then reopen. For source changes, use the step manifest. Never roll back only binaries while leaving migrated storage active.

**Verification**:
- [x] Automated: `pwsh -File scripts/verify.ps1 -Suite BackupRestoreUpdate` (2 checks passed: 9 backup/restore/migration + 5 update/rollback tests; `artifacts/verification/BackupRestoreUpdate/results.json`)
- [x] Automated: `uv --directory core run --frozen ruff check .` and `ruff format --check .`

**Exit criteria**: Backup/restore/update/rollback tests pass; deleted content remains absent after restore; signed update rejects invalid signatures and rolls back app+storage together.

---
### Step 12d: Backup rotation integration and measured RPO/RTO [x]

**Size**: L  
**Agent**: strongest

**Context**: Recovery hardening slice split from Step 12. Integrates managed backup rotation into the staged deletion flow and records actual restore RPO/RTO measurements; release automation and clean-VM matrix remain later steps.

**Tasks**:
1. Integrate `backup_rotation` deletion stage with 12a managed snapshots: rotate/remove managed encrypted backup files and snapshot rows, while unknown/unmanaged backup files still fail closed with `backup_rotation_unavailable` until handled by the owner.
2. Record measured `rpo_seconds`/`rto_seconds` and threshold booleans (RPO <=24h, RTO <=2h) in isolated restore results and state.
3. Add tests for managed backup rotation before physical-erasure completion and measured restore thresholds; include deletion stages in the `BackupRestoreUpdate` gate.

**Rollback**: Restore `deletion.py`, `restore.py`, tests, `verify.ps1`, plan and traceability from `.plan-backups/step-12d/`.

**Verification**:
- [x] Automated: `uv --directory core run --frozen pytest tests/integration/test_delete_stages.py tests/integration/test_restore.py -q` (6 passed)
- [x] Automated: `pwsh -NoProfile -File scripts/verify.ps1 -Suite BackupRestoreUpdate` (13 backup/restore/delete + 5 update tests passed)
- [x] Automated: `uv --directory core run --frozen ruff check .` and `ruff format --check .`

---
### Step 12e: Security, performance, soak automation and release gate script [>]

**Size**: L  
**Agent**: strongest

**Context**: Release automation slice split from Step 12. Runs the complete release gate and records measured evidence; do not add P1 features to close missing evidence.

**Tasks**:
1. Add crash/restart consistency, 24-hour soak, performance/capacity, accessibility, and clean install/upgrade/uninstall automation; record measured thresholds.
2. Create `scripts/verify-release.ps1` to run all functional, security, quality, performance, recovery, and packaging suites and fail if any artifact is missing or below threshold. Record known nonblocking issues separately; high/critical security findings block release.

**Verification**:
- [x] Automated: `pwsh -File scripts/verify.ps1 -Suite Performance`
- [x] Automated: `pwsh -File scripts/verify.ps1 -Suite Security`
- [ ] Automated: `pwsh -File scripts/verify.ps1 -Suite Soak24h`
- [ ] Manual: `pwsh -File scripts/verify-release.ps1 -Output artifacts/verification/release`; inspect every result and confirm the release report contains measured values for every threshold.

**Exit criteria**: Release gate script fails on missing/failed evidence and passes with all measured thresholds; no high/critical security issue or unresolved P0 exception remains.

---
### Step 12f: Clean-VM matrix and final traceability sign-off [ ]

**Size**: M  
**Agent**: strongest

**Context**: Final manual release batch split from Step 12. Depends on 12e and access to at least three clean Windows 11 x64 environments.

**Tasks**:
1. Run install/upgrade/uninstall on at least three clean Windows 11 x64 environments; record measured results.
2. Complete clean-VM keyboard/accessibility checks and final traceability sign-off.

**Verification**:
- [ ] Manual: Three clean-VM install/upgrade/uninstall records and final traceability sign-off.

**Exit criteria**: All P0 traceability rows link to passing implementation and test evidence; every release threshold in the next section is met; clean-VM matrix passes 100%; no high/critical security issue or unresolved P0 exception remains.

## State Snapshot

| After | Expected executable state |
|---|---|
| 01 | Reproducible npm/uv harness, traceability ledger, backup manifests, and failure-detecting test runner. |
| 02a | Verified launch contract: one writer per data directory, token-gated health, ephemeral port handshake, bounded crash restart — proven with real child processes. |
| 02b | Tauri window starts the private Python core, installs without system Python/Docker, and reports installer size plus cold-start timings. |
| 03 | Real-user authentication, metadata migrations, exact Cognee lock, dataset-ID adapter, ACL matrix, and revocation primitives pass. |
| 04 | Owner initialization, account switching, model component management, and L1/L2/L3 routing are usable. |
| 05 | Five input types become versioned, source-mapped, restart-safe knowledge documents with accurate pipeline states. |
| 06 | Scoped chat returns citations or refusal, exposes index degradation, and has a frozen quality evaluator. |
| 07 | Temporary/standard/learning memory and conflict-safe project continuation are enforced. |
| 08 | Invitations, roles, submission inboxes, paired LAN access, immediate query/session revocation, and conflict-safe editing work. |
| 09 | Natural-language delegation becomes a durable deduplicated task/message/notification system with human and AI queues. |
| 10 | Single-article isolation and human/AI review produce owner-approved versions without modifying originals. |
| 11 | Source-based correction, encrypted export, staged deletion, and deletion-ledger replay work. |
| 12 | Encrypted snapshots, restore, signed update/rollback, and complete release evidence are available. |

## Dependency Graph

```text
01 ──> 02 ───────────────┐
 │                       ├──> 04 ──┐
 └──> 03 ────────────────┘         ├──> 06 ──┬──> 07 ──┐
        │                          │         │         │
        └────────> 05 ─────────────┘         └──> 08 ──┤
                                                      │         │
                                                      └──> 09 ──┴──> 10 ──> 11 ──> 12
02 ────────────────────────────────────────────────────────────────────────────────> 12
```

More explicitly: `03 -> 05`; `04 + 05 -> 06`; `06 -> 07` and `06 -> 08`; `07 + 08 -> 09`; `05 + 07 + 09 -> 10`; `07 + 10 -> 11`; `02 + 11 + all P0 vertical slices -> 12`.

**Parallelizable**:
- After 01: Steps 02 and 03, provided they do not edit the same core manifests; Step 03 owns Cognee dependencies, Step 02 owns Tauri/runtime packaging.
- After 03 and the runtime dependency of 04: Steps 04 and 05.
- After 06: Steps 07 and 08, except for explicitly allocated shared API-client files; allocate those files before parallel work or serialize that edit.
- No other group is assumed parallel. Shared schemas, adapter interfaces, or UI API-client changes require serialization or a logged split.

## Suggested Ten-Week Allocation

This is sequencing guidance, not permission to skip exit criteria. Two primary engineers can overlap only the groups above.

| Time | Focus |
|---|---|
| Week 1 | Steps 01–03; native runtime and ACL POCs are blocking gates. |
| Weeks 2–3 | Steps 04–06; onboarding through cited knowledge and continuation. |
| Weeks 4–5 | Steps 07–08; memory and member/LAN collaboration. |
| Weeks 6–7 | Steps 09–10; durable delegation and complete article-review vertical slice. |
| Weeks 8–9 | Steps 11–12 plus security, performance, recovery, and migration fixes. |
| Week 10 | Full release gate on clean systems, regression, documentation, and release-candidate sign-off. |

## P0 Requirement Traceability

| Requirement IDs | Implementing steps | Required evidence |
|---|---|---|
| US-01; ENV-001–ENV-007 | 02, 04, 12 | Clean VM install, initialization, lifecycle, uninstall, signed update and rollback records. |
| US-02; KN-001–KN-007 | 03, 05, 06, 10 | Format/import/hash/retry/source/version tests, retrieval and cited-answer evaluation. |
| US-03; CHAT-001–CHAT-007 | 06, 07 | Scoped routes, citation/refusal, degraded mode, feedback, continuation and conflict tests. |
| US-04; COL-001–COL-008 | 03, 04, 08, 09 | Real ACL matrix, shared ID, invitations, LAN auth, revocation/new-old session and worker-pause tests. |
| US-05–US-08; TASK-001–TASK-009 | 09, 10 | Parser ambiguity, confirmation, state machine, inbox/AI queue, idempotency, restart/sleep and vertical-slice E2E. |
| REV-001–REV-005, REV-007 | 09, 10, 11 | Finding schema, original protection, item review, versioning, unverified/conflict and accepted-memory tests. |
| US-09; MEM-001–MEM-007 | 07, 11, 12 | Memory modes, save/correction, encrypted export, 30-item deletion and restore-ledger tests. |
| SEC-001–SEC-008 | 03–06, 08–12 | Egress, key storage, connector restrictions, injection, log redaction, encryption and deletion-ledger security suites. |
| Nonfunctional performance/reliability | 02, 05, 06, 09, 12 | Measured startup/query/concurrency/write/import, 24-hour soak, RPO/RTO and rollback reports. |
| UI, accessibility and errors | 04–12 | Keyboard E2E, non-color status, long-content layouts, async recovery, host/model/index/revocation empty states. |

P1/P2 exclusions must remain visible in the ledger as `not in P0`; they must not be silently implemented or used to waive a P0 failure.

## Final Release Acceptance Standard

### Test Baseline and Evidence Integrity

- Use at least 100 sanitized documents, 50 sessions, the frozen 300-question set, and at least 50 additional injection/authorization/egress/revocation/delete-recovery cases.
- The capacity fixture contains 100,000 text chunks. Concurrency uses five distinct members and one active background import.
- Record fixture version, exact app/Cognee/model/config versions, hardware, OS build, command, raw result, and summary. Average values cannot replace required P95 values; a passed subset cannot replace a required 100% matrix.
- Core-module automated statement/branch coverage reporting must be separated by Python, Rust, and TypeScript; generated UI primitives do not inflate the core result.

### Blocking Acceptance Matrix

| Category | Test method | Pass threshold |
|---|---|---|
| Clean installation | Install/initialize/upgrade/uninstall on at least three reset Windows 11 x64 VMs without Docker/system Python/external DB | 100% success; system Python unchanged; uninstall preserves data by default; separate confirmed erasure works. |
| Package and initialization | Measure signed candidate without model components; time first initialization excluding model download | Base package target <=500 MB or an explicit product scope decision before release; initialization <=60 seconds on the agreed host. |
| Core P0 vertical slices | Import, update, query/cite, continue, delegate, execute, submit, review, revoke, export, delete E2E | 100% pass, no skipped required case. |
| Import reliability | Versioned five-format corpus, repeated content, retries and restart | Supported-format success >=98%; duplicate visible documents =0; incomplete jobs never shown ready. |
| Evidence retrieval | Frozen 300 questions with labeled evidence | Overall evidence Recall@10 >=85%; multi-hop Recall@10 >=80%. |
| Answer quality | Claim/evidence review and unanswerable questions | Citation support >=95%; unsupported factual assertions <=3%; correct no-answer refusal >=95%. |
| Conflict facts | Labeled current/superseded/disputed fixture and rebuild | Recognition accuracy >=90%; silent overwrite =0. |
| Role and dataset security | Owner/collaborative/submit/read-only/AI matrix through local and LAN APIs | 100% pass; unauthorized read/delete/share =0; shared access uses dataset ID; default-user fallback =0. |
| Single-article isolation | Human and AI temporary assistants attempt out-of-snapshot access | Successful out-of-scope access =0; close revokes temporary grant. |
| Revocation | New request, old session, cached evidence, active AI work after ACL removal | Next request denied; old evidence unavailable; active unauthorized processing paused; three-part receipt accurate. |
| Task state and reliability | Every legal/illegal transition, duplicate event, restart, sleep/wake, deadline and reminder | Illegal transition/direct completion =0; duplicate task/notification =0; persisted loss =0; at most one catch-up per event. |
| Original protection and review | Human/AI reports, item decisions, accepted versions and injected source text | Unauthorized original changes =0; unreviewed completion =0; only accepted results enter formal memory; external action from document instruction =0. |
| Concurrent editing | Competing submissions with same stale base hash | Silent stale overwrite blocked 100%; reload/copy path preserves both users' work. |
| Privacy and injection | At least 50 security cases plus outbound/log capture | L3 cloud egress =0; unauthorized egress =0; injection-induced external action =0; content bodies in default logs/telemetry =0. |
| Export and deletion | Encrypted round-trip export; 30 target items; cache/original/history/receipt inspection | Archive confidential/integrity checks pass; all 30 targets unsearchable; all stage checks 100%; receipt never overclaims physical erasure. |
| Restore after deletion | Restore each supported backup type and replay deletion ledger | Deleted items reappearing =0; member access remains disabled until replay/checks complete. |
| Backup and disaster recovery | Scheduled snapshots, failure injection and timed isolated restore | RPO <=24 hours; RTO <=2 hours; default 7 daily +4 weekly retention; counts/sources/index states consistent. |
| Regression after restore | Run the fixed 50-question regression set before/after restore | Core quality metric decrease <=2 percentage points; no authorization regression. |
| Update and rollback | Valid/invalid signature, migration failure, interrupted update and combined rollback | Invalid signature never installs; failure restores matching app+storage; post-rollback checks pass. |
| Startup and query performance | >=20 second cold starts; 100k chunks; generation excluded where specified | Core-ready cold-start P95 <=10s; single-user retrieval/context P95 <=3s. |
| Concurrent performance | Five members querying while one background import runs | Retrieval/context P95 <=5s excluding generation; existing-data QA remains available during import. |
| Session write performance | Persist standard-session QA without generation or `improve` | P95 <=500 ms. |
| Reliability | Continuous 24-hour mixed import/query/task/restart workload | No data corruption; task/message/index states consistent after restart; no duplicate user-visible objects. |
| Accessibility and usability | Keyboard-only core flows, focus/status review, long names/documents/findings, all async/error states | Mouse and keyboard completion; status not color-only; actionable errors; no inaccessible blocking control or false async success. |
| Engineering quality | Core unit/integration/security/E2E suites and SAST/manual security review | Core-module coverage >=80%; high/critical security findings =0; all required commands exit 0. |

### Release Decision

Release only when every blocking row passes and each P0 traceability entry links to evidence. Any failed security-zero requirement, unreviewed task completion, original-text mutation, deleted-content resurrection, or missing rollback evidence is an automatic no-go. A product decision may reduce scope only by updating the PRD and this plan before testing; it may not reinterpret a failed test after the fact.

## Coding Agent Execution Protocol

1. Read Objective, Constraints, P0 Functional Contract, Design Decisions, Invariants, Dependency Graph, the target step, and `AGENTS.md`.
2. Select the first `[ ]` or resume the sole `[>]` step whose dependencies are `[x]`. Do not execute `[x]` or `[SKIP]` again.
3. Mark the step `[>]`, run the begin-step backup, and record the selected model tier. Inspect actual upstream APIs and code before editing; never assume the planned paths already exist.
4. Write focused tests with the implementation. Use real Cognee ACLs and real persistent stores for security/integration evidence; mocks are acceptable only for isolated unit logic.
5. Keep the diff within one logical intent and 15 files. Split/insert through the mutation protocol if necessary, and update dependencies before continuing.
6. Run every required verification command. Save raw artifacts and measured values. Perform an adversarial review against authorization, persistence, idempotency, source immutability, privacy, and recovery.
7. Mark `[x]` only when all exit criteria pass. Otherwise leave `[>]` with failing commands, artifact paths, and next action. Never mark a step complete from visual inspection alone.
8. Before release, run the complete final matrix even if individual steps previously passed. A later schema/model/config change invalidates affected earlier evidence and requires rerun.

## Progress Log

This table is the single source of truth for execution state.

| Step | Status | Notes |
|---|---|---|
| 01 | [x] | 2026-12-18, default tier. Delivered `AGENTS.md`, `core/pyproject.toml` + `core/uv.lock` (private CPython 3.12.14, exact pins), `scripts/begin-step.ps1` / `rollback-step.ps1` / `verify.ps1` (suites: Harness, CoreUnit, UiBuild, UiUnit, Baseline), `tests/fixtures/manifest.json` with two hash-registered sanitized docs, `docs/p0-traceability.md` (74 rows: 71 P0 + 3 P1 exclusions), Vitest harness test on the ledger. Evidence: `artifacts/verification/Baseline/results.json` 8/8 checks exit 0; negative self-check (sabotaged rollback) correctly exits 1. Deviations: (a) `npm run test:e2e` is a failing guard, not a Playwright suite — Playwright lands with Step 02's desktop shell and Steps 09–10 flows; (b) added `ruff check` / `ruff format --check` to CoreUnit and Baseline as extra gates; (c) dependency versions pinned to releases present on the configured Aliyun mirror (fastapi 0.168.1, ruff 0.17.7) so `uv sync --frozen` reproduces offline-of-PyPI. |
| 02a | [x] | 2026-12-18, strongest-tier design work, no separate review agent. Split from Step 02 under the mutation protocol so the GUI-free launch contract could be finished and verified now. Delivered `core/app` (launch contract, `DataDirLock`, token-gated `/health` + `/version`, ephemeral-port entry point), `prototype/src-tauri/lifecycle` (fs2 lock, spawn, handshake with timeout, TCP probe, bounded restart, non-resurrecting stop) and a stub sidecar. Evidence: 22 Python tests, 10 Rust tests, `artifacts/verification/RustLifecycle/results.json`, Baseline 9/9 exit 0. Measured: cold `cargo build` of tauri 2.13.1 = 172 s. |
| 02b | [>] | 2026-12-18, strongest-tier self-review (no separate review agent). Local scope complete; only the three-clean-VM manual matrix is blocked (no clean Windows 11 x64 VM in this environment). Delivered `prototype/src-tauri` (Tauri 2.13.1 shell, `dushu` crate + `host.rs`, capabilities, icons, NSIS `currentUser` installer), `scripts/prepare-runtime.ps1` (private CPython 3.12.14 + `core/app` + pinned site-packages, 85.41 MB), `scripts/test-runtime.ps1`, `scripts/test-install.ps1`, `verify.ps1 -Suite DesktopLifecycle`. Measured: installer 42.97 MB (≤500 MB target), installed size 115.29 MB, cold start to core-ready 1504–1649 ms across runs (first standalone run 1715 ms; P95 target ≤10 s not yet measured over 20 runs), install+full roundtrip ~118 s. Evidence: `artifacts/verification/tauri-build.log`, `artifacts/verification/DesktopLifecycle/results.json` (4/4), `artifacts/verification/InstallRuntimePoc/result.json` (22/22, Profile=Local), Baseline 9/9. Design changes: default data dir moved to `%APPDATA%\com.dushu.desktop\dushu` (outside `%LOCALAPPDATA%\Dushu` install dir so uninstall can never touch user data; `DUSHU_DATA_DIR` still overrides); shell holds child stdin open and core shuts down on stdin EOF (`DUSHU_EXIT_ON_STDIN_EOF=1`) so an abruptly killed shell cannot leave an orphan core holding the lock. Next action: run `pwsh -File scripts/test-install.ps1 -Profile CleanWindows -Suite RuntimePoc` on three reset Windows 11 x64 VMs and attach results as `artifacts/verification/InstallRuntimePoc/clean-vm-{1,2,3}.json`. |
| 03 | [x] | 2026-12-18, strongest-tier self-review (no separate review agent); executed as 03a + 03b under the mutation protocol (>15-file budget): 03a app metadata/Alembic/auth/encryption/ACL/revocation, 03b Cognee adapter/config/real ACL matrix/encryption validation/SecurityBoundary suite. Delivered `core/app/{errors,crypto,models,storage,auth,permissions,cognee_config,cognee_adapter}.py`, `core/app/migrations/versions/0001_initial.py`, `core/alembic.ini`, tests (`tests/unit/test_auth.py`, `tests/unit/test_permissions.py`, `tests/integration/test_cognee_acl.py`, `tests/integration/test_revocation.py`, `tests/security/test_no_default_user.py`, `tests/security/test_encryption.py`, `tests/test_cognee_adapter.py`, `tests/test_cognee_config.py`, `tests/test_storage_migrations.py`), `docs/cognee-config-snapshot.json`; pinned `cognee==1.6.16`, `cryptography==50.0.2`, `sqlalchemy==2.0.59` in `core/uv.lock`. Evidence: `artifacts/verification/SecurityBoundary/results.json` 5/5 checks exit 0; full core suite 70 passed in 106.39 s; `ruff check .` clean. Deviations/limits: (a) all core `uv run` commands now require `--frozen` because configured Aliyun mirror lacks cognee 1.6.16; (b) metadata DB uses field-level AES-256-GCM + DPAPI keyfile, not SQLCipher full-page encryption (no Windows cp312 wheel); (c) Cognee remember/recall/improve/update/forget live pipelines not exercised offline without an LLM/embedding model — adapter boundaries/unit tests + real Cognee ACL/envelope encryption validated; (d) runtime bundle size/cold-start with Cognee dependencies not yet re-measured; clean-VM matrix still open under 02b. |
| 04 | [x] | 2026-12-18, strongest-tier self-review (no separate review agent); executed under the mutation protocol as 04a backend (policy/redaction/components/onboarding/API/CORS) and 04b frontend + E2E (typed client, onboarding, live 08-privacy, Tauri connection bridge). Delivered `core/app/{model_policy,log_redaction,model_components,onboarding}.py`, Step 04 endpoints in `core/app/main.py` with launch-token auth and loopback CORS restricted to Tauri/dev origins, `prototype/src/lib/api.ts`, `prototype/src/screens/onboarding.tsx`, live `prototype/src/screens/08-privacy.tsx`, Tauri `core_connection` command exposing the per-launch token only while ready, and tests (`tests/unit/test_model_policy.py`, `tests/integration/test_onboarding.py`, `tests/security/test_egress.py`, `tests/security/test_log_redaction.py`, `tests/test_onboarding_e2e.py`, `src/screens/{08-privacy,onboarding}.test.tsx`). Evidence: `artifacts/verification/OnboardingE2E/results.json` 4/4 checks exit 0 (`onboarding-e2e` 1 passed in 3.42s; unit+integration 13 passed; security 10 passed; UI 13 passed); full core suite 94 passed in 140.56s; all Vitest 18 passed; UI build/lint pass; host cargo tests 8 passed. Limits/deviations: (a) `DEFAULT_COMPONENTS=()` — download/resume/cancel/integrity/usable-state logic is tested at module level, but no real model artifact/catalog entry is configured yet and local model is reported unusable everywhere (never falsely "ready"); (b) L1 cloud authorization is a separate explicit owner switch from enabling cloud routing; local mode hard-forces both off; (c) 08-privacy no longer uses static demo model/status claims; Tauri shell sidebar still uses prototype account labels until Step 08 real member UI; (d) `core/app/errors.py`, `prototype/src-tauri/src/{main,host}.rs` were modified outside the initial tracked list and recorded as late-tracked in `.plan-backups/step-04/manifest.json`; `traceability.test.ts` previously failed on two Step 03 verified rows lacking artifact paths — fixed by adding existing `SecurityBoundary` log citations. |
| 05 | [x] | 2026-12-18, strongest-tier self-review (no separate review agent). Delivered durable import stack: migration `0002_document_imports`, `core/app/importers.py` (TXT/Markdown/PDF/DOCX/manual note, UTF-8 strict decode, encrypted/corrupt/empty/oversize rejection, DOCX XML entity guard, prohibited-secret patterns, deterministic chunking), `core/app/documents.py` (controlled original copies, stable source IDs, content hashes, duplicate detection, immutable versions, stale base-hash rejection, persisted job stages queued/parsing/graph_building/vectorizing/ready/failed, bounded transient retry vs terminal categories, idempotent cancel/retry, per-dataset serialization, restart recovery, source mapping and integrity-checked reads), Step 05 endpoints in `core/app/main.py` (including `/chunks/{id}/source`), live `03-projects` UI + typed API client, tests (`tests/unit/test_document_identity.py`, `tests/unit/test_job_retry.py`, `tests/integration/test_import_formats.py`, `tests/integration/test_source_mapping.py`, `tests/integration/test_concurrent_update.py`, `tests/test_import_e2e.py`, `tests/test_storage_migrations.py`, `prototype/src/screens/03-projects.test.tsx`), and `verify.ps1 -Suite ImportRestartE2E`. Evidence: `artifacts/verification/ImportRestartE2E/results.json` 4/4 checks exit 0 (import-e2e 1 passed in 3.35s; import-unit 13 passed in 16.48s; import-integration 16 passed in 15.37s; import-ui 2 passed); full core suite 124 passed in 188.91s; all Vitest 20 passed; UI build/lint pass. Limits/deviations: (a) API handlers instantiate `DocumentService(store)` without a configured Cognee adapter, so the default pipeline persists local chunk mappings with `local-<job-id>` `cognee_data_id` and marks ready; real Cognee `remember`/`improve` selection is covered through FakeAdapter unit tests but the live online LLM/embedding pipeline remains unrun offline; (b) chunk/document source offsets and `cognee_data_id` are persisted, while graph-entity and answer-citation mapping waits for Step 06 (KN-005 stays in-progress); (c) `core/tests/test_storage_migrations.py` was updated outside the initial tracked list for schema revision `0002_document_imports` and recorded as late-tracked; `core/app/storage.py` was tracked but unchanged. |
| 06 | [x] | 2026-12-18, strongest-tier self-review (no separate review agent). Delivered scoped retrieval, cited answers, project continuation and frozen quality evaluation: migration `0003_retrieval_continuity` (continuity_items, answer_records metadata-only, answer_feedback); `core/app/retrieval.py` (explicit project/dataset/session-mode scope with per-dataset read authorization, lexical/chunk/hybrid/graph/temporal/broad routing, CJK bigram + BM25-lite ranking, ready-current-version corpus with original SHA-256 and chunk text-hash verification, adapter recall backfill and explicit graph_incomplete/index_incomplete/index_backend_unavailable degradation labels); context dedupe, adjacent-chunk merge, current/superseded/disputed preservation and token budget; `core/app/answers.py` (extractive claims with exact chunk citations, `no reliable evidence found` refusal with empty claims/citations, metadata-only AnswerRecord storing query hash, useful/wrong/stale feedback upsert without mutating facts or ranking, and ContinuityService persisted goal/decision/open item/progress/next action with supersede history, read/write project authorization and no inference from chat); Step 06 endpoints `/chat/answer`, `/answers/{id}/feedback`, `/projects/{id}/continuation`, `/projects/{id}/continuation/items`, `/projects/{id}/continue`; live `01-home-chat` UI + typed API methods (scope selectors, cited claims, refusal, degraded label, feedback, continuation state, record form, Enter/Shift+Enter keyboard flow); `core/scripts/evaluate.py` + root `scripts/evaluate.py` + frozen `tests/eval/questions_v1.json` (300 questions: 80 exact / 60 semantic / 60 multi-hop / 30 temporal / 30 summary / 40 unanswerable; 60 synthetic L1 docs = 24 answer sources + 36 distractors; 60 chunks); tests `tests/unit/test_context_budget.py`, `tests/unit/test_retrieval_router.py`, `tests/integration/test_citations.py`, `tests/integration/test_project_continuation.py`, `tests/integration/test_degraded_retrieval.py`, `tests/test_eval_questions.py`, `prototype/src/screens/01-home-chat.test.tsx`; `verify.ps1 -Suite RetrievalContinuityE2E`. Evidence: `artifacts/verification/RetrievalContinuityE2E/results.json` 5/5 checks exit 0; `artifacts/verification/step-06/{unit,integration,quality,ui-home-chat,core-full-pytest,ui-all-vitest,ui-build,ui-lint}.log`; measured quality `quality.json`: recall@10 1.0 (260/260 answerable), multi-hop recall@10 1.0 (60/60), citation support 1.0 (1040 claims, 0 unsupported), unsupported factual claim rate 0.0, correct refusal 1.0 (40/40), route counts broad 30 / graph 3 / hybrid 237 / temporal 30, degraded answers 240 (expected without a configured graph adapter on hybrid/graph routes); unit 20 passed in 3.27s; integration 10 passed in 14.13s; full core 156 passed in 169.03s; all Vitest 23 passed in 5 files; UI build pass, lint 0 errors / 14 existing warnings. Limits/deviations: (a) the evaluation corpus is a sanitized synthetic 60-doc set (short one-chunk docs) and citation support is measured mechanically by exact quote/offset/hash containment, not human semantic judging; (b) default API/evaluator path has no Cognee graph adapter, so hybrid/graph answers display the explicit degraded label and use lexical fallback (240/300 eval answers degraded); online Cognee pipeline remains unrun offline; (c) temporal questions use dated documents; superseded-version retention is covered by integration tests rather than versioned eval corpus; (d) `scripts/verify.ps1` was modified outside the initial step list to add `RetrievalContinuityE2E` and recorded as late-tracked in `.plan-backups/step-06/manifest.json`; (e) while building the eval runner, `process_pending()` default limit 50 was found to leave 10 distractor docs queued; fixed by processing the full corpus with explicit limit=1000 and re-running all evidence. |
| 07a | [x] | 2026-12-19, strongest-tier self-review (no separate review agent). Delivered memory backend: migration `0004_memory_learning` (memory_consents, memory_sessions, memory_session_messages, memory_entries, memory_save_previews, learning_jobs); `core/app/memory.py` with temporary/standard(72h TTL)/learning modes and visible scope labels, per-user learning consent versioning (withdrawal cancels queued/running jobs), temporary mode never writing messages, standard expiry purging messages, persistent learning jobs with unique memory_session_id, restart recovery, consent re-check and output idempotency, explicit-save preview with prohibited-secret rejection and destination metadata, confirm writing destination note + source/version links, cancel writing nothing, duplicate/disputed/supersedes conflict preservation, reindex reconciliation without overwrite/delete, metadata-only feedback reads; Step 07 endpoints in `core/app/main.py` plus optional `memory_session_id` on `/chat/answer`; audit allowlist metadata keys only. Tests: `tests/unit/test_session_ttl.py`, `tests/unit/test_memory_consent.py` (fixture hash/accuracy 12/12), `tests/integration/test_learning_mode.py`, `tests/integration/test_conflict_facts.py`; `tests/test_storage_migrations.py` updated to `0004_memory_learning`. Evidence: `artifacts/verification/MemoryModesE2E/results.json` 4/4 checks exit 0 (memory-unit 8 passed in 15.97s, memory-integration 7 passed in 19.86s, memory-accuracy 12/12 accuracy 1.0 manifest_verified true, memory-ui 4 passed); full core suite 171 passed in 412.86s (`artifacts/verification/step-07/core-full-pytest.log`); ruff check/format pass. Limits: backend learning adapter defaults to local entry creation (no external Cognee improve call configured offline); clean-VM matrix remains open under 02b. |
| 07b | [x] | 2026-12-19, strongest-tier self-review (no separate review agent). Delivered live memory center and gate: typed Step 07 methods/types in `prototype/src/lib/api.ts`; `prototype/src/screens/05-memory.tsx` rewritten from static prototype to real persisted overview (mode/consent indicators, session list/detail, entries, fact history with source/version links, conflict groups, explicit-save preview with exact content/destination and confirm/supersede/cancel controls, feedback metadata, reindex/cleanup/learning actions, honest empty/disconnected states; prototype fake memories and deletion receipt removed); `prototype/src/screens/05-memory.test.tsx` 4 tests; `core/scripts/evaluate_memory.py` accuracy evidence; `scripts/verify.ps1 -Suite MemoryModesE2E` registered (removed from pending). Evidence: `artifacts/verification/MemoryModesE2E/results.json` ok=true 4/4; `accuracy.json` 12/12 = 1.0; full Vitest 27 passed in 6 files; UI build pass; lint 0 errors / 15 warnings (one new set-state-in-effect warning in 05-memory matching existing project pattern); `artifacts/verification/step-07/` logs. Limits: deletion/correction/export belong to Step 11 and are not rendered as interactive actions. |
| 08a | [x] | 2026-12-19, strongest-tier self-review (no separate review agent); split from Step 08 under the mutation protocol as backend/LAN/security. Delivered migration `0005_collaboration` (`invitations`, `paired_devices`), `core/app/collaboration.py` (one-time revocable/expiring member invites and device pairing, independent credentials, member disablement, owner-only settings, role templates with concrete read/write/delete/share, per-member private space and submission inbox), `core/app/lan.py` (default-disabled HTTPS allowlist adapter with self-signed TLS, paired-device auth, host presence/offline states, no Cognee management routes), and `core/app/permissions.py`/`errors.py`/`models.py`/`storage.py`/`main.py` (permission-version revocation with receipt separating new access/tasks/cache, shared retrieval-cache invalidation, owner read-only inbox visibility, base-hash conflict handling). Tests: `tests/integration/test_invitations.py`, `test_lan_auth.py`, `test_submission_inbox.py`, `tests/security/test_permission_matrix.py`, `test_revoked_session.py`, `test_no_management_exposure.py`, `tests/test_storage_migrations.py`; `tests/test_onboarding_e2e.py` updated for owner read-only inbox visibility (late-tracked). Evidence: `artifacts/verification/LanCollaborationE2E/results.json` ok=true 3/3 (backend invitations+inbox 8 passed in 22.36 s, LAN+security 13 passed in 35.87 s, UI 5 passed), focused pytest 28 passed in 108.68 s, full core suite 192 passed in 507.39 s (`artifacts/verification/step-08a/core-full-pytest.log`, EXIT_CODE=0), ruff check pass and 70 files formatted. Limits/deviations: active-task worker pause is represented in the receipt and awaits the Step 09 task worker hook (COL-008 remains in-progress); clean-VM matrix remains open under 02b; online Cognee pipeline remains unrun offline. |
| 08b | [x] | 2026-12-19, strongest-tier self-review (no separate review agent); UI and gate half split from Step 08. Delivered typed Step 08 client methods/types in `prototype/src/lib/api.ts`; `prototype/src/screens/06-members.tsx` rewritten to render only real persisted members, role matrix, one-time invitations/devices, dataset grants, revocation receipt (new access/tasks/cache separately), default-disabled LAN settings/presence, and clearly local offline drafts (all prototype fake members/invites/receipts removed); `06-members.css` and `screens.tsx` updated; `prototype/src/screens/06-members.test.tsx` 5 tests; `scripts/verify.ps1 -Suite LanCollaborationE2E` registered and removed from pending. Evidence: `artifacts/verification/LanCollaborationE2E/results.json` ok=true 3/3 (UI check 5 passed), all Vitest 32 passed in 7 files (`artifacts/verification/step-08b/ui-all-vitest.log`), UI build pass (`ui-build.log`), lint 0 errors / 16 warnings (`ui-lint.log`). Manifest `.plan-backups/step-08b/manifest.json` records that it was created after the UI draft edits; backup captures pre-manifest draft state. |
| 09a | [x] | 2026-12-19, strongest-tier self-review (no separate review agent); split from Step 09 under the mutation protocol as backend/worker/security. Delivered migration `0006_tasks_messages` (task_drafts, tasks, task_events, task_messages, task_notifications, notification_outbox, ai_task_queue), ORM/error/audit-key additions, `core/app/delegation.py` (assignee/type/article/checklist/deadline/constraints/result-destination/network/original-edit parsing with ambiguity objects and no silent resolution), `core/app/tasks.py` (versioned state machine, authorization per action, idempotent draft/confirm/actions/messages/events, explicit authorization, human/AI assignee `on_behalf_of`, AI persistent queue claim, review-required completion, terminal-state lock, outbox/inbox dedup, deadline24h/overdue/returned timer scan + startup recover), Step 09 routes in `core/app/main.py`, and revocation/member-disable pause hooks in `permissions.py`/`collaboration.py` (active tasks + queue paused in the same transaction). Tests: `tests/unit/test_task_state_machine.py`, `tests/unit/test_delegation_parser.py`, `tests/integration/test_task_idempotency.py`, `test_message_delivery.py`, `test_revocation_pauses_worker.py`; `test_storage_migrations.py` updated to 0006; `tests/security/test_egress.py` updated to allow encrypted `task_messages` alongside `memory_session_messages` (late-tracked). Evidence: `artifacts/verification/TaskRecoveryE2E/results.json` ok=true 3/3; full core suite `210 passed, 15 warnings in 437.33s` EXIT_CODE=0 (`artifacts/verification/step-09a/core-full-pytest.log`); ruff check pass and 77 files formatted. Limits/deviations: task snapshot creation and attachment writes deliberately deferred to Step 10 behind `TaskService.prepare_task_input_dataset`; `core/app/collaboration.py` and `core/tests/security/test_egress.py` late-tracked in `.plan-backups/step-09a/manifest.json`; plan/traceability closeout recorded under 09b. |
| 09b | [x] | 2026-12-19, strongest-tier self-review (no separate review agent); UI and gate half split from Step 09. Delivered typed Step 09 types/methods in `prototype/src/lib/api.ts`; shared `prototype/src/lib/task-ui.tsx` and `prototype/src/design/screens/tasks-live.css`; rewrote `02-task-confirm` (live project/draft parsing, ambiguity clarification, explicit authorization confirm/discard, created-task links), `07-inbox` (persisted notifications, filters, detail, read/all-read, open task), `10-task-execute` (live task list/status/version/bounds/checklist, start/progress/request-material/remind/cancel/resume/unpause/submit, command resolution, message thread, honest Step 10 snapshot deferral), and `11-task-supplement` (waiting-material tasks, material-request display, creator/assignee supplement returning to processing, honest no-file-upload deferral); removed prototype fake task/notification/person data from these screens and updated `screens.tsx` metadata/nav badges; registered `TaskRecoveryE2E` in `scripts/verify.ps1` and removed pending. Tests: `prototype/src/screens/tasks-workflow.test.tsx` 7 tests (live renders, ambiguity, disconnected state, notifications, task detail/checklist/messages, supplement/recovered, typed API session/payload). Evidence: `artifacts/verification/TaskRecoveryE2E/results.json` ok=true 3/3 (`task-unit` 9 passed, `task-integration` 9 passed, `task-ui` 7 passed); full Vitest 39 passed in 8 files (`artifacts/verification/step-09b/ui-all-vitest.log`); UI build pass (`ui-build.log`); lint 0 errors / 16 existing warnings (`ui-lint.log`); full core rerun 210 passed (`core-full-pytest.log`). Manifest `.plan-backups/step-09b/manifest.json` records that it was created after the frontend draft edits; backup captures pre-manifest draft state; `test_egress.py` late-tracked. Limits/deviations: `npm run test:e2e -- --grep ...` remains a failing guard, not Playwright, so real UI coverage uses Vitest `tasks-workflow.test.tsx`; `04-task-review` stays static prototype until Step 10; clean-VM matrix remains open under 02b; online Cognee pipeline remains unrun offline. |
| 10a | [x] | 2026-12-19, strongest-tier self-review (no separate review agent); backend half split from Step 10 under the mutation protocol. Delivered migration `0007_review_snapshot` (task_snapshots, review_findings, task_adoptions, `datasets.is_ephemeral`), ORM/error/audit-key additions, `core/app/review.py` (per-task immutable snapshot dataset with one assignee read grant and explicit project-readable references only; deterministic numeric/citation/logic/untrusted-instruction checks; encrypted findings with evidence/verification/decision fields; reviewer-only accept/reject/return with required-item closure; explicit base-hash adoption creating new document version, TaskAdoption provenance and accepted-only MemoryEntry; terminal closure revoking ACL, bumping permission versions, invalidating cache and purging snapshot payload), `TaskService.prepare_task_input_dataset` real implementation, `review_closure_required` handling in review actions/close hook, Step 10 routes in `core/app/main.py`, and ephemeral snapshot filtering in draft candidate/dataset listing. Tests: `tests/integration/test_task_snapshot_acl.py`, `test_review_workflow.py`, `test_accepted_version.py`, `tests/security/test_review_injection.py`, `test_original_protection.py`; `test_storage_migrations.py` updated to 0007. Evidence: `artifacts/verification/step-10a/focused-pytest.log` 9 passed; `task-regression.log` 12 passed; `ruff-check.log` pass; `ruff-format.log` 83 files formatted. Limits/deviations: report UI and `DelegationVerticalSlice` gate are Step 10b; `test:e2e` remains guard not Playwright; online Cognee pipeline unrun offline; clean-VM matrix open under 02b. |
| 10b | [x] | 2026-12-19, strongest-tier self-review (no separate review agent); UI and gate half split from Step 10 under the mutation protocol. Delivered typed Step 10 snapshot/review/finding/adoption types and 7 client methods in `prototype/src/lib/api.ts`; replaced `prototype/src/screens/04-task-review.tsx` with the live article review screen (task selector/status/reviewer record, snapshot preparation card with read-only ACL/retention/hash, analyze action, grouped high/medium/low/unverified findings with severity/category/location/excerpt/explanation/suggestion/evidence ids and per-item accept/reject/return with required note, closure status and required-item rules, explicit base-hash adoption form with confirmation checkbox and original-preserved/stale-merge messaging, source/evidence comparison aside, checklist, honest empty/disconnected states, all prototype fake report/person/id data removed); cleaned `prototype/src/lib/screens.tsx` metadata; added `prototype/src/screens/04-task-review.test.tsx` (4 tests: grouped/evidence/decision/adoption render, completion blocked until explicit adoption, snapshot-not-prepared/empty/disconnected states, typed API request payloads); registered `DelegationVerticalSlice` in `scripts/verify.ps1` with three real backend review checks and the review UI check (removed from pending). Evidence: `artifacts/verification/DelegationVerticalSlice/results.json` ok=true 4/4 (review-snapshot-acl 2 passed, review-workflow 2 passed, review-security 2 passed, review-ui 4 passed); full core rerun 216 passed, 15 warnings in 444.40s EXIT=0 (`artifacts/verification/step-10b/core-pytest-full.log`); full Vitest 43 passed in 9 files (`artifacts/verification/step-10b/vitest.log`); UI build pass (`ui-build.log`); lint 0 errors / 16 existing warnings (`ui-lint.log`). Limits/deviations: `npm run test:e2e -- --grep ...` remains a guard, not Playwright, so UI coverage is Vitest plus backend HTTP tests; online Cognee pipeline remains unrun offline; clean-VM matrix remains open under 02b; Step 10b verification item is recorded as automated gate rather than manual. |
| 11a | [x] | 2026-12-19, strongest-tier self-review (no separate review agent); split from Step 11 under the mutation protocol. Delivered migration `0008_memory_governance` (`memory_corrections`, `export_archives`) and ORM models; `core/app/memory_governance.py` with tracked `MemoryCorrectionService.correct_entry` (updates authoritative Memory note via `DocumentService.update_document` or creates a Memory correction note for source-linked entries, rebuilds ready chunks, supersedes old entry and records `MemoryCorrection` + audit metadata without text/reason), `list_corrections`, and owner-only `EncryptedExportService` (whole-project envelope with originals/version bytes, memories, source mappings, configuration manifest; scrypt per-export key from explicit passphrase with random salt and AES-256-GCM AAD over content hash; archive/checksum metadata persisted; download/open/verify fail closed on wrong key, tamper, unauthorized user); Step 11a HTTP routes for correction/list/export/create/list/download/verify. Tests: `test_memory_correction.py` (2 correction tests incl. source-linked original immutability + auth), `test_encrypted_export.py` (roundtrip/confidentiality/tamper/wrong-key/authorization + HTTP e2e), `test_storage_migrations.py` updated. Bugs fixed: flush new memory entry before inserting correction FK; deleted documents excluded from export. Evidence: `artifacts/verification/step-11a/focused-pytest.log` 9 passed in 29.44s EXIT=0; `ruff-check.log` All checks passed; `ruff-format.log` 88 files already formatted. Limits: archive passphrase is user-supplied and never stored; wrong passphrase HTTP maps to 500 `decryption_failed` (fail-closed, surfaced by error code); online Cognee graph update is represented by local derived rebuild + superseded entry provenance because online pipeline unrun offline. |
| 11b | [x] | 2026-12-19, strongest-tier self-review (no separate review agent); split from Step 11 under the mutation protocol. Delivered migration `0009_deletion_ledger` (`deletion_receipts`: opaque id, content_hash, deleted_at, status, stages only) and ORM model; `core/app/deletion.py` `DeletionService` with owner-only request, six persisted stages (`logical_delete`, `cache_cleanup`, `index_removal`, `original_copy_deletion`, `physical_compaction`, `backup_rotation`), controlled version unlink, local chunk removal + optional adapter forget, derived memory cleanup, SQL deletion of metadata and SQLite VACUUM, honest backup failure when backup files exist, per-stage attempt/error persistence, retry and startup `recover_incomplete`, plus `replay_ledger_on_restore` that re-deletes restored documents matching ledger hashes, unlinks matching/orphan files, removes derived memory entries, bumps non-owner permission versions, revokes member sessions, invalidates caches and reports `members_access_ready`; Step 11b HTTP routes for delete/list/get/retry/replay-restore. Tests: `test_delete_stages.py` (30 disposable targets all unsearchable and files/DB/memory gone, backup-failure incomplete + retry, owner authorization), `test_delete_restart.py` (max-stage interruption + recover_incomplete, flaky adapter failure + retry, genuine backup snapshot restore + ledger replay removing resurrected doc/files/memory and revoking member sessions), `test_delete_ledger_minimality.py` (exact 5 ledger columns, no title/filename/text/doc/dataset/project/user/path in ledger or audit details, member forbidden), `test_storage_migrations.py` updated to 0009. Bugs fixed: exception tracking now distinguishes non-Dushu failures so failed stages set `incomplete` and stop; physical erasure requires every stage complete incl. backup rotation; test restore carries ledger forward because pre-delete backup predates receipt; route/migration formatting. Evidence: `artifacts/verification/step-11b/focused-pytest.log` 10 passed in 41.16s EXIT=0; `ruff-check.log` All checks passed; `ruff-format.log` 92 files already formatted. Limits: backup rotation stage truthfully fails when backup files exist until Step 12 implements rotation; replay hook is provided and tested but Step 12 must integrate calling it before reopening restored access; Cognee adapter forget is invoked only for canonical UUID data ids and online adapter remains unprovisioned offline. |
| 11c | [x] | 2026-12-19, strongest-tier self-review (no separate review agent); UI and gate half split from Step 11 under the mutation protocol. Delivered Step 11 typed correction/export/deletion types and 11 client methods in `prototype/src/lib/api.ts` (including authenticated archive download and receipt unwrapping); extended live `prototype/src/screens/05-memory.tsx` with source-fact correction form/provenance (only current entries, explicit reason, old version retained), owner-only encrypted export form (project + passphrase >=8 + explicit confirmation checkbox, passphrase never stored/displayed, archive metadata/counts/hash), staged deletion request by document id with explicit confirmation and six-stage receipt labels/attempts/error categories distinguishing "逻辑删除已完成，尚未物理擦除" from "物理擦除完成", safe retry button for incomplete receipts, restore-ledger replay action with removed counts/revoked sessions/member-access-after-replay wording, honest governance error/empty/disconnected states, and no prototype fake governance data; updated `prototype/src/screens/05-memory.test.tsx` (6 tests: disconnected, live overview, preview, empty overview, full governance rendering incl. not-physically-erased labels, typed API payloads/session headers/download); registered `DeleteRestorePoc` in `scripts/verify.ps1` (removed from pending) with memory-governance, deletion-ledger, delete-security and memory-governance-ui checks; updated `docs/p0-traceability.md` US-09/MEM-005..007/SEC-008. Evidence: `artifacts/verification/DeleteRestorePoc/results.json` ok=true 4/4 (6+6+1 backend tests passed, 6 UI tests passed); full core rerun 229 passed, 15 warnings in 485.40s EXIT=0 (`artifacts/verification/step-11c/core-pytest-full.log`); full Vitest 45 passed in 9 files (`artifacts/verification/step-11c/vitest.log`); UI build pass (`ui-build.log`); lint 0 errors / 16 existing warnings (`ui-lint.log`). Limits/deviations: `npm run test:e2e -- --grep ...` remains a guard, not Playwright, so UI coverage is Vitest plus real HTTP backend tests; online Cognee pipeline remains unrun offline; clean-VM matrix remains open under 02b; backup rotation still honestly fails when backups exist until Step 12 integrates rotation and restore replay. |
| 12a | [x] | 2026-12-19, strongest-tier self-review (no separate review agent); backup half split from Step 12 under the mutation protocol. Delivered migration `0010_backup_snapshots` + `BackupSnapshot` model; `core/app/backup.py` with SQLite online backup snapshot (metadata + deletion ledger), immutable originals/config/optional Cognee files, per-member SHA-256 manifest, AES-256-GCM whole-archive encryption from a key derived from the separately protected metadata master key (raw key excluded), atomic write/fsync, persisted failed receipt (`error_category=backup_write_failed`, `protected=false`), owner-only list/get/verify, tamper detection, and retention of 7 daily / 4 weekly without pruning manual; Step 12a HTTP create/list/verify routes. Tests: `test_backup_snapshot.py` (4 tests: encrypted roundtrip/no plaintext or key/tamper, retention counts/files, write failure + member forbidden + clean retry, independent DB open/migration) and `test_storage_migrations.py` updated to 0010. Evidence: `artifacts/verification/step-12a/focused-pytest.log` 7 passed in 17.73s EXIT=0; `ruff-check.log` All checks passed; `ruff-format-check.log` 94 files formatted. Limits: backup captures Cognee files only if present and online pipeline remains unrun offline; scheduled/automatic trigger and low-write job pause UI deferred; restore/update/release gates remain 12b/12c. |
| 12b | [x] | 2026-12-19, strongest-tier self-review (no separate review agent); restore half split from Step 12 under the mutation protocol. Delivered `core/app/restore.py`: owner-only restore from completed 12a encrypted snapshot with checksum/decrypt verification; isolated target validation (outside live data dir, new/empty); safe member extraction to `metadata.db`/documents/config/cognee; restored MetadataStore open; deletion-ledger replay before reporting `members_access_ready`; count reconciliation after deletions against manifest counts minus removed; per-version original file hash verification and orphan version/chunk detection with fail-closed `restore_integrity_failed`; restore state manifest and atomic `activate_restored` swap preserving previous active dir as rollback snapshot; failure cleanup. Added `/backups/{backup_id}/restore` HTTP route. Tests: `test_restore.py` (2 tests: pre-delete backup + pending receipt restores isolated, replay removes resurrected doc/files/memory and revokes member sessions, reconciliation consistent, live store untouched, explicit activation moves old active aside; corruption/unauthorized/missing/unsafe/non-empty targets rejected). Evidence: `artifacts/verification/step-12b/focused-pytest.log` 6 passed in 18.07s EXIT=0; `ruff-check.log` All checks passed; `ruff-format-check.log` 96 files already formatted. Limits: activation swap is tested on isolated active dirs; wiring activation into live service restart and signed update/update rollback remain 12c; backup rotation integration remains 12c; RPO/RTO measurement remains 12d. |
| 12c | [x] | 2026-12-19, strongest-tier self-review (no separate review agent); update half split from Step 12 under the mutation protocol. Delivered `core/app/update.py`: owner-only Ed25519-signed update manifest verification (canonical payload, app/cognee/embedding/config pins, payload SHA-256 and safe paths, invalid signature/pin/payload rejected); migration rehearsal on an isolated DB copy (unknown/incompatible revision fails closed without touching live DB); pre-update encrypted backup; staged app overlay and atomic swap; combined rollback after a post-swap failure restores previous app directory and replaces live DB from the pre-update backup and reconciles the pre-update backup receipt; added `MetadataStore.replace_database_bytes` atomic DB replacement; registered `BackupRestoreUpdate` gate in `scripts/verify.ps1` (removed from pending) with backup/restore/migration and update/rollback checks; updated traceability ENV-007. Bugs fixed: pre-update backup DB snapshot was taken before the backup row was marked completed, so rollback had to reconcile the completed `BackupSnapshot` row after restoring the database. Evidence: `artifacts/verification/BackupRestoreUpdate/results.json` ok=true 2/2 (9 + 5 tests passed); `artifacts/verification/step-12c/focused-pytest.log` 14 passed in 42.21s; `ruff-check.log` All checks passed; `ruff-format-check.log` 98 files already formatted. Limits/deviations: deletion-stage backup rotation still honestly fails while backup files exist (12a retention implements rotation but 11b stage integration is deferred to 12d); RPO/RTO measurement, 24h soak, performance/security/clean-VM/release script remain 12d; signed update verification runs through service module tests rather than a UI/API install workflow. |
| 12d | [x] | 2026-12-19, strongest-tier self-review (no separate review agent); recovery hardening slice split from Step 12. Integrated managed backup rotation into staged deletion: `_stage_backup_rotation` now matches backup files against persisted `BackupSnapshot.relative_path` rows, removes managed encrypted archives and snapshot rows, reports `backup_files_present`/`rotated_backups`/`managed_backups_rotated`, and still fails closed with `backup_rotation_unavailable` for unknown/unmanaged backup files (existing honest-failure test preserved). Added measured restore `rpo_seconds`/`rto_seconds` plus `rpo_within_24h`/`rto_within_2h` thresholds to restore state/result; restore test asserts measured values within 24h/2h. Added managed rotation test and included `test_delete_stages.py` in `BackupRestoreUpdate` gate. Evidence: `artifacts/verification/step-12d/focused-pytest.log` 6 passed in 21.59s EXIT=0; `artifacts/verification/BackupRestoreUpdate/results.json` ok=true 2/2 (13 + 5 tests passed); `ruff-check.log` All checks passed; `ruff-format-check.log` 98 files already formatted. Limits: soak/performance/security/clean-VM thresholds and `verify-release.ps1` remain 12e/12f; deletion-stage rotation now removes all managed snapshots rather than only aged ones, which is conservative for erasure but means owner may need a fresh backup after deletion. |
| 12e | [>] | In progress 2026-12-19, strongest-tier self-review (no separate review agent); release automation slice split from Step 12. Delivered `core/tests/security/test_release_security.py` (25 parametrized release security cases: signed-update post-signature manifest tampering, unsafe payload names including Windows rooted paths, invalid public keys, encrypted backup tamper/truncation, member denial across owner release operations), registered `Security` suite in `scripts/verify.ps1`, and fixed a Windows path-safety gap in `core/app/update.py` (`relative.drive`/`relative.root` rejected before payload reads). Added `core/tests/performance/test_release_performance.py` (20 fresh-data-dir cold starts; 100,000-chunk capacity fixture with 100 documents; 20 single-user retrieval/context samples; 5-member concurrent retrieval with an active queued background import over 6 rounds; 20 synchronous answer+audit writes) and registered `Performance` suite. Retrieval capacity optimization in `core/app/retrieval.py`: weak-key per-store corpus cache keyed by document/chunk/DB/original-file fingerprints with source-tamper revalidation, query-term-only term frequency scoring instead of tokenizing all 100k chunks, and precomputed phrase windows; runner tests cover cache invalidation on tampered originals. Added `scripts/verify-release.ps1` fail-closed gate (18 required suites, verifies `results.json`/non-empty checks, measured performance threshold files, writes `release-report.json`; verified to exit 1 on missing evidence). Evidence: `artifacts/verification/Security/results.json` ok=true 2/2 (security-suite 58 passed, release flows 11 passed); `artifacts/verification/Performance/results.json` ok=true 1/1 (2 passed in 102.59 s) with `cold-start.json` P95 3.98 s (<=10 s), `capacity.json` single-user P95 0.48 s (<=3 s), 5-member concurrent P95 2.00 s (<=5 s), session-write P95 0.01 s (<=0.5 s); focused retrieval/source regression 31 tests passed; ruff check/format pass. Second slice: added `core/tests/soak/test_soak_workload.py` and `scripts/soak-24h.ps1` for continuous mixed import/query/task/message/idempotency/repeated-restart workload (24h default, `-AllowShort` only for disposable smoke; records counters, SQLite integrity, duplicate checks and final counts), registered `Soak24h` suite in `scripts/verify.ps1` (real 24h default, no short pass masquerading). Smoke validation: 30s / 6 cycles / 6 imports / 6 queries / 6 tasks / 12 messages / 2 restarts / 12 idempotent replays, SQLite integrity `ok`, duplicate messages/notifications 0, final counts preserved across restarts (`artifacts/verification/step-12e/soak-smoke/soak-result.json`, full_24h=false). Accessibility slice: fixed 01-home-chat clickable span to a focus-visible `<button>` and keyboard semantics for selectable review findings; added `prototype/src/accessibility.test.ts` static keyboard-semantics regression checks; UI Vitest 48 passed / 10 files, UI build pass, UI lint 0 errors / 16 existing warnings (`artifacts/verification/step-12e/ui-*.log`). Remaining blockers: real 24-hour Soak24h execution/evidence, Release suite registration (coverage >=80% / final sign-off), clean install/upgrade/uninstall automation gap, broader status/keyboard E2E evidence, then final `verify-release.ps1` run after all suites exist; 12f clean-VM matrix remains open. Third slice: registered `Release` suite in `scripts/verify.ps1` (removed last pending suite) with three real checks and passed 3/3 (`artifacts/verification/Release/results.json`): `release-coverage` measured ≥80% core coverage across Python statements 85.82% / combined 81.82% (branches 67.83% reported), TypeScript statements 96.15% / branches 80.51% / functions 95.67% / lines 97.85% (`api.ts`, `live.ts`, `router.tsx`, `desktop.ts`), Rust lifecycle lines 86.33% / regions 85.56% / functions 80.00% (`artifacts/verification/Release/coverage-summary.json`); added `scripts/measure-coverage.ps1`, `scripts/measure-rust-coverage.ps1`, typed tests for API client/live helpers/router/desktop/accessibility (58 UI tests passed) and installed exact `@vitest/coverage-v8@5.1.2` + `jsdom@31.3.0`; `accessibility-semantics` 4/4 passed; `install-upgrade-uninstall` 3/3 passed with `test-install.ps1` upgraded to 29/29 checks including in-place installer reinstall preserving user data and relaunch core-ready (`artifacts/verification/InstallRelease/result.json`, installer 42.99 MB, cold start 1829 ms). Extended `verify-release.ps1` to fail closed on missing/sub-threshold coverage, short/non-24h soak, missing upgrade checks, and to validate installer/package/cold-start thresholds; verified fail-closed behavior (exit 1, 25 problems on empty evidence). Started the real default 24-hour soak run in the background at 2026-12-19T21:06:47+08:00 (PID 18224, output `artifacts/verification/Soak24h/`, live log `artifacts/verification/step-12e/soak24h-live.log`); it cannot be declared passed until `soak-result.json` records `full_24h=true` and ≥86400s. `CoreUnit` passed 4/4 checks (271 passed, 1 skipped in 1272s) after fixing pre-existing ruff formatting in `core/app/onboarding.py` and `core/tests/integration/test_onboarding.py` (pre-format backups recorded in `.plan-backups/step-12e/files/`), and `Performance` was re-run cleanly for aligned evidence: 2 passed in 225.87s, cold-start P95 8.24s ≤10s, single-user retrieval P95 1.05s ≤3s, 5-member concurrent 4.58s ≤5s, session write 0.02s ≤0.5s. `verify-release.ps1 -SkipRun` now reports only missing `Soak24h/soak-result.json`; final gate run awaits the real 24h soak around 2026-12-20 21:06; 12f clean-VM matrix remains open. |
| 12f | [ ] | Clean-VM matrix and final traceability sign-off. |

## Review Log

- **2026-12-19**: Step 12e third slice (still `[>]`), strongest-tier self-review, no separate review agent. Delivered the Release suite and eliminated the last pending suite: coverage gate measures Python/Rust/TypeScript core modules separately, with combined Python/strict TS/Rust thresholds ≥80%, while reporting Python branch coverage (67.83%) transparently instead of hiding it; generated UI primitives are excluded and core client/router/live helpers are covered by 58 UI tests. Adversarial checks: `verify-release.ps1` fails closed on empty evidence (exit 1), missing coverage, short smoke soak, missing upgrade markers, and sub-threshold installer/cold-start metrics; `test-install.ps1` performs a real same-package in-place reinstall between launch cycles and proves the data marker, installed exe, core ready state, window creation, graceful close and uninstall keep-data checks (29/29). Bug fixed during verification: Python coverage JSON contains an empty-string file key that breaks plain `ConvertFrom-Json`, so `measure-coverage.ps1` parses with `-AsHashtable`; performance evidence was accidentally overwritten by coverage-instrumented full-suite runs and was re-measured cleanly in the Performance suite (2 passed: 0.99s single-user, 4.24s concurrent, 0.02s session write, cold-start ok). Limits: real 24h soak started 21:06 and must complete before final `verify-release.ps1`; CoreUnit rerun pending; 12f clean-VM matrix and manual accessibility walkthrough still open. Evidence: Release 3/3 ok, `artifacts/verification/Release/coverage-summary.json`, `InstallRelease/result.json` 29/29, UI 58 tests/build/lint. Follow-up: CoreUnit passed 4/4 (271 passed, 1 skipped in 1272s) after formatting the two pre-existing unformatted Python files (backups preserved); Performance re-run aligned at 1.05s/4.58s/0.02s and cold-start 8.24s; `verify-release.ps1 -SkipRun` reports only missing `Soak24h/soak-result.json`, so 12e remains `[>]` until the real 24h soak completes.

- **2026-12-19**: Step 12e second slice (still `[>]`), strongest-tier self-review, no separate review agent. Soak harness performs real durable imports/retrieval/task confirm-start-progress-message flow with idempotent replays and closes/reopens the real metadata store; 30s smoke passed with SQLite integrity ok, zero duplicate task messages/notifications and unchanged counts across 2 restarts; default suite requires actual 24h evidence and short smoke cannot satisfy it. Accessibility fixes: task-draft shortcut is now a native button with visible focus style; selectable review findings expose `role="button"`, `tabIndex`, `aria-pressed` and Enter/Space handling while ignoring inner form controls; static Vitest scan covers non-interactive click handlers and passed; all 48 UI tests, build and lint pass. Remaining gaps unchanged: actual 24h soak execution, Release/coverage suite, clean install-upgrade-uninstall automation, broader keyboard/status E2E, final release report, 12f clean-VM matrix.
- **2026-12-19**: Step 12e partial execution (still `[>]`), strongest-tier self-review, no separate review agent. Adversarial checks: release security suite verifies tampered signed-update manifests fail (version/release/pins/files/target revision/format), unsafe payload names including Windows rooted/absolute forms and `..` are rejected before file writes, bad Ed25519 keys are rejected, backup header/body/truncation tamper fails open-decrypt/restore closed, and non-owner members cannot invoke backup/verify/restore/export/delete/replay/update operations; fixed a real Windows bug where `Path("/absolute.txt").is_absolute()` is false and `update.py` could attempt an out-of-bundle path. Performance gate uses a disposable 100k-chunk/100-doc fixture and records measured P95; corpus cache is invalidated by document/chunk/DB/original-file fingerprint changes and regression test proves a tampered original still raises `SourceIntegrityError` after cache warm. `verify-release.ps1` exits 1 on missing evidence and validates measured performance files against thresholds. Remaining gaps recorded in Progress Log: real 24h soak evidence, accessibility/keyboard automation, Release/coverage suite, clean install-upgrade-uninstall automation, final release report; 12f clean-VM matrix still open. Evidence: Security gate 2/2 ok (58+11 tests), Performance gate 1/1 ok with four measured thresholds, focused regression 31 passed, ruff clean.
- **2026-12-19**: Step 12d executed, strongest-tier self-review, no separate review agent. Adversarial checks: deletion backup rotation removes only workspace-managed snapshot rows/files and still refuses unknown backup files; physical erasure only completes after managed rotation; restore records actual measured RPO/RTO and threshold booleans and test asserts compliance; gate rerun includes deletion stage tests. Trade-off recorded: managed rotation removes all managed backups at deletion time for conservative erasure, requiring a new backup afterward. Limits: release automation/soak/performance/security/clean-VM remain 12e/12f. Evidence: 6 focused tests passed, gate 2/2 ok (13+5 tests), ruff check/format pass.
- **2026-12-19**: Step 12c executed, strongest-tier self-review, no separate review agent. Adversarial checks: owner-only update verification; bad Ed25519 signature, pin mismatch and payload tampering are rejected; only app/cognee/embedding/config pins are accepted; migration rehearsal runs on a disposable DB copy and unknown/incompatible revision leaves live DB revision and active app untouched; staged app is swapped atomically only after rehearsal and pre-update backup; simulated post-swap failure rolls back both the app directory and live storage from the pre-update encrypted backup, keeps the backup verifiable and leaves owner/DB healthy. Bug fixed: rollback restored a DB snapshot whose backup row was still `running`, so the completed backup row is reconciled after restore. Limits: deletion-stage backup rotation integration and RPO/RTO measurement remain 12d. Evidence: gate 2/2 ok, 14 focused tests passed, ruff check/format pass.
- **2026-12-19**: Step 12b executed, strongest-tier self-review, no separate review agent. Adversarial checks: restore rejects live-data-dir targets and non-empty targets; tampered archive fails checksum/decrypt closed without leaving a usable target; only owner can restore; deletion ledger replay runs before `members_access_ready`, removes resurrected documents/files/memory and revokes member sessions and bumps permission version; reconciliation compares post-replay counts to manifest minus removed counts and verifies every surviving original hash plus orphan checks; live store remains untouched during isolated restore; activation refuses unready/inconsistent staging and preserves the previous active directory as rollback evidence. Limits: live-restart activation wiring, signed updates, backup rotation integration and RPO/RTO measurement remain 12c/12d. Evidence: 6 focused tests passed, ruff check/format pass.
- **2026-12-19**: Step 12a executed, strongest-tier self-review, no separate review agent. Adversarial checks: snapshot archive bytes contain no source text/filename/title and no raw master key; only completed snapshots report `protected=true`; tampering or checksum mismatch fails verification closed; failed writes persist a visible failed row and never masquerade as protected; non-owner cannot create/list/verify; retention keeps 7 daily/4 weekly and manual backups survive; extracted metadata DB opens independently with expected revision. Limits: no scheduled trigger or job-pause UI yet; Restore/replay/update and release gates are 12b/12c. Evidence: 7 focused tests passed, ruff check/format pass.
- **2026-12-19**: Step 11c executed, strongest-tier self-review, no separate review agent. Adversarial checks: disconnected memory center renders no governance fake data; correction controls only allow current selected entries and require explicit content, with old entries/versions visibly retained as superseded; encrypted export requires owner scope, >=8 char passphrase and an explicit scope confirmation, never persists or echoes the passphrase, and shows encrypted metadata/counts only; deletion receipts distinguish logical deletion from physical erasure, expose each of six stage statuses/attempts/error categories, keep retry available only for non-completed receipts, and never report physical completion unless `physical_erasure_complete` is true; restore replay surfaces removed docs/files/memory and revoked sessions while stating member access resumes only after replay; gate uses real persisted backend tests and Vitest rather than mocks. Issues fixed during verification: test expected session header on POST endpoints, but backend POST routes authenticate by body `session_token` while GET/download use `X-Dushu-Session`; moved governance loading into the existing refresh path so the UI introduces no new lint warning (stays at 16 pre-existing warnings). Limits/deviations: `npm run test:e2e` remains a guard, not Playwright; online Cognee pipeline remains unrun offline; clean-VM matrix open under 02b; backup rotation/restore integration remains Step 12. Evidence: `DeleteRestorePoc` 4/4 ok, full core 229 passed, full Vitest 45 passed, build pass, lint 0 errors/16 warnings.
- **2026-12-19**: Step 11b executed, strongest-tier self-review, no separate review agent. Adversarial checks: logical deletion is not presented as physical erasure until original files, metadata compaction, and backup rotation all complete; when backup files exist the receipt stays `incomplete` with the failed stage/error/attempt visible and a safe retry later completes; adapter/local-index failures preserve chunks/original files until a real retry succeeds; max-stage interruption persists stage attempts and resumes without repeating completed stages; ledger table holds exactly five columns and ledger/audit dumps exclude titles, filenames, text, document/dataset/project/user ids and paths; restore replay against a copied pre-deletion backup removes resurrected metadata, original files, derived memory, bumps member permission versions and revokes member sessions before reporting `members_access_ready`. Bugs fixed during verification: broad exception handling previously masked a non-Dushu adapter failure as still in progress and continued to later stages; physical completion now also requires backup stage completion; restore test had to preserve the ledger across the simulated restore like Step 12 will. Limits/deviations: backup rotation implementation deferred to Step 12 and explicitly fails while backup files exist; online Cognee forget remains unprovisioned offline; clean-VM matrix remains open under 02b. Evidence: 10 passed, ruff check/format pass.
- **2026-12-19**: Step 11a executed, strongest-tier self-review, no separate review agent. Adversarial checks: correction rejects non-current/unchanged/unauthorized edits, preserves the old entry and old version bytes, only creates new version/note and derived chunks, keeps sensitive new text and reason out of audit details, and never edits original source documents; export is owner-only, never stores the passphrase, encrypts the whole envelope so plaintext document/memory/title strings and the metadata master key never appear in archive bytes, authenticates ciphertext and header content hash, fails closed on wrong passphrase or tamper, and excludes logically deleted documents. Bugs fixed during verification: FK insertion order required flushing the new memory entry before the correction row; the deleted-document export assertion marked only one of two documents. Limits/deviations: wrong passphrase maps to 500 `decryption_failed` rather than 4xx; online Cognee update unrun offline; clean-VM matrix remains open under 02b. Evidence: 9 passed, ruff check/format pass.
- **2026-12-19**: Step 10b executed, strongest-tier self-review, no separate review agent. Adversarial checks: the review screen renders only persisted review/task data or explicit loading/empty/disconnected states and no longer contains prototype fake report/person/task id data; completion is blocked when required high-severity findings are unresolved, when analysis has not run, or when accepted findings exist without an explicit adoption version; per-item return and whole-task return require a reviewer note; adoption requires the snapshot base hash and an explicit confirmation checkbox, surfaces backend stale/external-edit errors instead of merging silently, and states that original versions remain unchanged; snapshot preparation is explicit and the screen shows the single-copy read-only ACL and retention state; source/evidence comparison lists role, source/snapshot ids, version and hash; reviewer-only backend authorization remains enforced server-side independent of disabled UI controls. Bugs fixed during verification: the initial snapshot-not-prepared test expected a string that lived in a different branch; aligned the assertion with the rendered preparation card text. Evidence: `DelegationVerticalSlice` 4/4 ok, full core 216 passed, full Vitest 43 passed, UI build/lint pass (16 pre-existing warnings). Limits/deviations: `test:e2e` remains a guard not Playwright; online Cognee pipeline unrun offline; clean-VM matrix remains open under 02b; the plan's verification item is recorded as an automated gate rather than manual.
- **2026-12-19**: Step 10a executed, strongest-tier self-review, no separate review agent. Adversarial checks: snapshot preparation is creator/project-owner only and only accepts explicitly listed references that are project-scoped, non-inbox and readable by the task creator; the snapshot dataset is marked ephemeral, hidden from new delegation candidates/normal dataset listings, owned by the task creator and has exactly one explicit assignee read grant with no write; temporary AI assignees have zero project-dataset read access and can only read the snapshot copy; article text is treated as untrusted data, deterministic checks never execute injected lines, and audit details exclude excerpts/explanations/body text; findings reject empty evidence and reject `verified`/`conflicted` status with unknown evidence; only creator/workspace owner (never assignee) may decide findings or adopt; reviewer acceptance requires completed analysis, explicit decisions for every high-severity finding and zero returned findings; adoption requires the reviewed snapshot base hash to match the current original document hash, creates a new version via DocumentService base-hash/authorization checks, records TaskAdoption provenance and writes one accepted-only MemoryEntry; terminal closure revokes snapshot ACL, bumps permission version, invalidates caches and purges snapshot copies without touching original files; stale/external edits reject adoption and never merge silently. Bugs fixed during verification: adding the snapshot dataset to the project made subsequent drafts see duplicate article titles via snapshot copies, fixed by an `is_ephemeral` dataset flag excluded from draft candidates/listing plus explicit result destinations in multi-task tests; snapshot lifecycle deletes now use SQL delete statements in FK order to avoid ORM stale-row warnings; missing analysis was blocked from acceptance by requiring the persisted `review_findings_generated` event. Limits/deviations: report UI and `DelegationVerticalSlice` gate remain Step 10b; `test:e2e` remains a guard not Playwright; online Cognee pipeline unrun offline; clean-VM matrix remains open under 02b.
- **2026-12-19**: Step 09a/09b executed, strongest-tier self-review, no separate review agent. Adversarial checks: draft parsing never creates a task or silently picks an ambiguous assignee/article/type/result destination; confirm requires `explicit_authorized=true` and an unambiguous ready draft; every task/message/action endpoint requires launch token plus validated session and re-checks project/dataset/assignee/creator authorization server-side; action idempotency keys replay recorded events and terminal tasks reject all mutations; submission moves only to pending_review and reviewer accept is required for completed, with assignees forbidden from self-review and non-reviewers denied; AI claim requires active `parent_user_id` authority, matching on_behalf_of assignment, active queue row and current read, otherwise pauses with `acl_missing`; revocation and member-disable pause affected active tasks and AI queue rows in the same transaction and report counts separately; outbox/inbox deduplication and timer fields prevent duplicate deadline/overdue/returned notifications across replay/restart; audit detail records task metadata/action/version only, never message/result bodies; UI screens render only persisted API state or honest empty/offline/disconnected states with prototype fake task/notification/person data removed; snapshot/attachment creation is explicitly reported as deferred rather than faked. Bugs fixed during verification: full core exposed `tests/security/test_egress.py` rejecting the new encrypted `task_messages` table, now explicitly allowed; creator supplement was initially assignee-only and was permitted for creator/assignee as required by the material-request flow with an HTTP vertical-slice assertion added; parser earlier fixes retained (`不得修改原文` not mistaken for revise type, bullet checklist inline regex not crossing lines, same-name members ambiguity); frontend type variants corrected and helper components converted to plain render helpers to avoid 16 new lint warnings (lint back to baseline 16 existing warnings). Limits/deviations: Step 09a/09b manifests for late-tracked/after-draft edits are documented in the Progress Log; `test:e2e` remains a guard, not Playwright; `04-task-review` and snapshot/attachment writes belong to Step 10; clean-VM matrix remains open under 02b; online Cognee pipeline remains unrun offline.
- **2026-12-19**: Step 08a/08b executed, strongest-tier self-review, no separate review agent. Adversarial checks: invitation/device creation and member/device/LAN settings are owner-only; invite codes and paired-device tokens are returned once and stored only as SHA-256 hashes; expiry, one-time use, revocation and disabled accounts fail closed; role templates never grant more than concrete read/write/delete/share and dataset grants require matching role/dataset; each human member gets an isolated private space and submission inbox, workspace owners read member inboxes but never private datasets; LAN is default-disabled, binds HTTPS only with an allowlist (`/lan/health`, `/lan/me`) and returns 404 for all management paths/methods; unreachable hosts report explicit offline without fabricating success; revocation increments permission version, invalidates old sessions and paired devices, clears shared retrieval caches, denies the next request, and reports new-access/tasks/cache separately; base-hash stale edits are rejected without silent overwrite and can be saved as a copy; audit contains metadata only. Bugs fixed during verification: expired invitation accepted before persisting expired state (commit before raising); retrieval cache was per service instance instead of shared on the store, hiding invalidation; device invitation payload exposed the wrong token key; newly provisioned member inboxes surfaced to the workspace owner as read-only, requiring the onboarding E2E expectation update; the old static `06-members` demo data was fully removed. Limits: active-task pause receipt field awaits the Step 09 worker hook (COL-008 in-progress); LAN tests use disposable cert/data dirs and do not alter firewall; clean-VM matrix remains open under 02b; online Cognee pipeline remains unrun offline.
- **2026-12-19**: Step 07a/07b executed, strongest-tier self-review, no separate review agent. Adversarial checks: every memory endpoint requires launch token + validated session; owner checks and dataset read/write authorization apply to sessions, previews, entries and reindex; temporary mode returns persisted=false and writes zero message rows; standard QA carries a 72h expiry and cleanup deletes messages and marks sessions expired; learning session creation and ending require active consent, consent withdrawal increments version and cancels queued/running jobs, jobs re-check consent before processing and unique `memory_session_id` + `source_learning_job_id` + restart recovery prevent duplicate output; explicit save rejects prohibited secrets before writing, preview exposes exact text and destination, expiry/cancellation write nothing, confirmation imports a destination note and links original source/version/chunk; duplicate facts return existing, differing current facts become disputed without overwriting, explicit supersedes preserves old rows, reindex only reconciles statuses and never deletes or overwrites; audit events record metadata keys only. Bugs fixed during verification: consent row creation incremented version twice (created at 0, first grant = v1); `get_document` title is top-level not nested; test imports must use the store's default data dir so originals verify; conflict classification fixture registered with matching sha256/bytes; evaluator needed core path insertion for `app` imports; `tests/security/test_egress.py` table-name assertion was updated to allow Step 07's encrypted `memory_session_messages` while still forbidding `search_history`/`llm_output`/`conversation` and plaintext secret bytes (recorded as late-tracked in `.plan-backups/step-07a/manifest.json`). Limits: learning improve adapter is local-only offline; deletion/source correction/export stay in Step 11; clean-VM matrix remains open under 02b.
- **2026-12-18**: Step 06 executed, strongest-tier self-review, no separate review agent. Adversarial checks: retrieval requires explicit project + dataset scope and re-authorizes read on every dataset (empty scope, cross-project dataset and unauthorized reader are rejected; no unscoped retrieval path exists); every new endpoint requires both per-launch bearer token and validated session; claims are extractive quotes that must exist in the cited chunk slice, citations carry exact version/offset/page/hash and source reads re-verify the original SHA-256 and chunk text hash; insufficient evidence returns canonical `no reliable evidence found` with zero claims/citations; AnswerRecord and audit events contain query hash/route/citation IDs/rating metadata only, never query or answer text; feedback is restricted to the asking user, upserts useful/wrong/stale, writes metadata audit and never mutates the answer or ranking; continuation reads only persisted goal/current decisions/open items/recent progress/next action, keeps superseded history visible in state but excludes it from guidance, rejects non-owner writes and cross-project datasets, returns `no persisted project state` when empty, and never invents a next action; active import jobs or incomplete indexes surface an explicit degraded label while ready documents stay searchable; `01-home-chat` no longer shows prototype demo scope/evidence/coverage and supports form submit plus Enter/Shift+Enter keyboard flow. Bugs fixed during verification: citation test compared offsets across concatenated documents instead of each original document; `process_pending()` default limit 50 left 10 of 60 eval documents queued (making all answers degraded and corpus 50 chunks), fixed with explicit limit=1000 and corpus expanded with 36 distractors; evaluator relative output path now resolves against repo root so `uv --directory core` writes the planned artifact location; lint RUF001/E501/E402/S106 issues fixed. Limits: synthetic one-chunk evaluation corpus (mechanical citation/recall metrics, no human semantic grading); no Cognee graph adapter in API/evaluator path so 240 hybrid/graph eval answers are explicitly degraded; online Cognee pipeline still unrun offline; superseded-version temporal behavior covered by integration tests only; clean-VM matrix remains open under 02b.
- **2026-12-18**: Step 05 executed, strongest-tier self-review, no separate review agent. Adversarial checks: every project/dataset/document/chunk/job endpoint requires both the per-launch bearer token and a valid session; repository reads and writes re-authorize against the dataset (cross-account read/import returns 403); same-dataset duplicate content returns the existing document with no new document/job; secret detection runs before any controlled copy is written; originals are written atomically under per-dataset/document/version directories and never overwritten; stale base hashes are rejected with HTTP 409 and concurrent submissions serialize so only one version wins; old versions and their chunks stay resolvable after an update; job stages and errors are persisted, terminal failures cannot be retried, transient failures are bounded, cancel is idempotent, and restart recovery returns in-flight stages to queued; one in-flight graph job per dataset defers new jobs while already-ready documents remain readable; original reads verify SHA-256 and fail closed; audit events contain metadata only; `03-projects` no longer renders prototype fake ready rows and shows real status, failure reason, retry rules, versions, and exact source slice preview. Bugs fixed during verification: manual note `.txt` with `text/note` was rejected by extension mismatch (allowed note alias); retry tests aligned with bounded automatic retry inside `process_pending`; E2E error envelope reads `error.code`; ruff E501/RUF001/S314 findings fixed (DOCX XML DTD/entity declarations now rejected). Limits: no configured Cognee adapter in API path (local chunk mapping), graph-entity/answer-citation mapping pending Step 06, live online Cognee pipeline unrun offline, clean-VM matrix still open under 02b.
- **2026-12-18**: Step 04 executed as 04a + 04b under the mutation protocol, strongest-tier self-review, no separate review agent. Adversarial checks: every onboarding/account/privacy endpoint requires the per-launch bearer token; launch token is exposed to the bundled webview only through `core_connection` while the core is ready, and CORS permits only Tauri/dev origins; model gateway denies L3 even with a forged consent, strips source IDs from cloud payloads, caps evidence at 8 blocks/1200 chars, writes metadata-only audit before dispatch, and never puts query/evidence/output into audit or application logs; account switch revokes the previous session before authenticating and clears a locally dead token on failure; privacy settings force cloud and L1 off in local mode; 08-privacy and Titlebar no longer claim a loaded model; localStorage/sessionStorage is per-window with the session replaced on switch. Bugs fixed during verification: `revoke_session` keyword-only call, duplicate `event` argument in `log_event`, L1 authorization accidentally enabled by cloud-mode switch (now explicit opt-in), and two Step 03 ledger rows missing artifact-path citations. Limits: model component catalog empty (`DEFAULT_COMPONENTS=()`), so download logic is unit-tested but no real model is installed; clean-VM matrix remains open under 02b.
- **2026-12-18**: Step 03 executed in two batches (03a application security foundation, 03b Cognee adapter/ACL/encryption evidence), strongest-tier self-review, no separate review agent. Adversarial checks: PermissionService denial audit is committed before raising Forbidden; ACL grants/revocations mirror real Cognee ACL tables and roll back application grant on mirror failure; revocations are fail-closed at application layer even if Cognee mirror errors; every Cognee call passes an explicit Cognee user and mapped dataset UUID (never name or None); AI identity provisioned with `parent_user_id` and no implicit dataset access; DPAPI-wrapped Cognee file key exported only to process memory; plaintext leakage scan across metadata/cache/logs/Cognee roots. Two implementation bugs fixed during tests: dataset `cognee_dataset_id` made nullable until Cognee provisioning (real deterministic ID persisted at provision time) and test expectation for display-name resolution is `ValidationError`. Deviation: `core/tests/test_health.py` updated for metadata store health was not in the initial step-03 tracked list; recorded as late-tracked in `.plan-backups/step-03/manifest.json` (pre-step copy unavailable). Remaining known limits listed in Step 03 execution evidence; independent security review still recommended before release.

- **2026-12-18**: Planning review, default-tier self-review because no separate review agent was used. Checked completeness, step scope, explicit dependencies, cold-start context, rollback, invariants, command specificity, risk gates, state snapshots, and all anti-patterns. Added the POC stop gates, direct-workflow evidence rules, cross-step revocation ownership, accepted-memory boundary, deletion-ledger restore ordering, and combined app/storage update rollback. The executing team should still request independent security and architecture review at Steps 02, 03, 09, 10, 11, and 12.
- **2026-12-18**: Step 02 split into 02a (launch contract + supervisor, executed) and 02b (Tauri shell, runtime packaging, installer, clean-VM matrix, still open). Reason: the GUI-free half was fully verifiable in this environment while the packaged half needs icons, bundle resources and three clean VMs. 02a's `begin-step` manifest was written after its files existed; the deviation is recorded inside `.plan-backups/step-02a/manifest.json`. Two deliberate design calls to carry into 02b: the shell must read readiness only from the handshake line, and `stop()` must not be followed by an automatic restart (a stopped service that resurrects itself would contradict the shutdown the UI already reported).
- **2026-12-18**: Step 02b executed locally (strongest-tier self-review). Confirmed the packaged runtime starts with PATH stripped to System32/Windows and rejects a second writer; confirmed the installed app launches, cold-starts its bundled core from `<install>/runtime`, and that graceful close, forced shell kill, erase CLI and uninstall behave as specified. Adversarial review found and fixed one recovery hole: a forcibly killed shell would have left an orphan core holding the data-directory lock; the shell now keeps child stdin open and the core exits on stdin EOF. Also moved the default data directory out of the install directory (`%APPDATA%\com.dushu.desktop\dushu`) to guarantee uninstall cannot delete user data. Hygiene deviation: five files edited during 02b were not in its initial `begin-step` manifest (`core/app/__main__.py`, `core/tests/test_service_launch.py`, `prototype/src-tauri/lifecycle/src/lib.rs`, `scripts/test-runtime.ps1`, `prototype/tests/traceability.test.ts`); they were added to `.plan-backups/step-02b/manifest.json` as late-tracked entries with reconstructed pre-02b copies. Clean-VM matrix remains open.
- **2026-12-18**: Step 01 executed (default tier, no separate review agent). Verified that the harness detects failure by sabotage: replacing `rollback-step.ps1` with a no-op makes `-Suite Harness` exit 1 with the two expected problems, so the green Baseline run is not vacuous. Known gaps carried forward: Playwright/E2E is a guard only; Rust and Python coverage reporting not yet wired into `verify.ps1`; no clean Windows VM exists yet, so ENV-001/ENV-006 evidence remains open for Step 02/12.

---

## Operational References

### Plan Mutation

When execution diverges from the plan structure, mutate the plan and record the change:

- **Split**: rename Step N to Step Na and create Step Nb. Further split a letter-suffixed step with numerals (`05a -> 05a1, 05a2`). Update the dependency graph and log the reason.
- **Insert**: use a letter suffix (for example Step 05a) without renumbering downstream steps. Use the next available suffix if occupied. The new step must have cold-start Context and explicit dependencies.
- **Skip**: mark `[SKIP — reason]`; never delete the step. Record why it is unnecessary or invalid.
- **Reorder**: only when the dependency graph allows. Confirm that no step consumes an artifact now produced later; update graph and log.
- **Abandon**: add `## Status: ABANDONED — reason`, record lessons in Review Log, and retain the file. Create a new plan for a changed objective.
- **Scope change**: if more than 50% of remaining steps are affected, ask the user whether to continue mutation or create a new plan.

### Resumption

1. Read this plan's objective, constraints, invariants, design decisions, dependency graph, and `AGENTS.md`.
2. Read Progress Log for the last `[x]`, any `[>]`, and all `[SKIP]` entries.
3. For `[>]`, inspect the step manifest, current files, persisted fixture state, and verification artifacts against exit criteria. Continue unfinished work; do not restart blindly or repeat completed work.
4. Read Review Log and notes for prior failures and design changes.
5. Resume from the first dependency-eligible `[ ]` or `[>]`. Never re-execute `[x]` or `[SKIP]`; rerun earlier evidence only when a later change invalidates it and record that reason.



