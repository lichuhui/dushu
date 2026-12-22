<p align="center">
  <img src="images/dushu-logo.svg" alt="牍枢 Logo" width="120" height="120">
</p>

# Dushu (牍枢)

[简体中文](README.md) | [繁體中文](README.zh-TW.md) | English | [日本語](README.ja.md) | [한국어](README.ko.md) | [Español](README.es.md) | [Français](README.fr.md) | [Deutsch](README.de.md) | [Português](README.pt-BR.md) | [Русский](README.ru.md)

> **Evidence-backed knowledge. Bounded collaboration.**

Dushu is a **personal knowledge-base agent** built around personal data sovereignty, with support for multi-person collaboration.

It brings together a **private knowledge foundation, cited question answering, project continuity, collaboration permissions enforced per dataset, trackable task delegation and review, memory governance**, and consistent backup/upgrade/restore — all inside an out-of-the-box desktop application for Windows, macOS, and Linux. Personal data and collaboration boundaries always remain under the space owner's control.

## Positioning

Dushu is a knowledge-base agent for individuals that also supports multi-person collaboration. The personal owner controls the knowledge base, projects, and data, and can invite long-term collaborators, temporary helpers, and AI assistants to search materials, take tasks, submit results, and complete reviews within explicitly granted boundaries.

A typical user's materials are scattered across notes, office documents, and conversations: materials cannot be found, project context cannot be picked up again, help is wanted but not all data can be shared, and delegated tasks give no clear view of progress or whether results were accepted.

Dushu addresses four problems at once:

- **Findable materials** — the local knowledge base supports cited question answering; answers link back to the original text, and insufficient evidence leads to an explicit refusal.
- **Continuable context** — a new session can resume previous goals, confirmed decisions, open items, and recent progress.
- **Authorizable collaboration** — the owner grants access per project or per single document; permissions are enforced by both the server and Cognee ACL, and can be revoked at any time.
- **Trackable tasks** — a single request such as “ask assistant XXX to review this article” creates a persistent task that can be followed through submission, review, and adoption.

“Personal” means the space and data are controlled by the owner, not that only one login account is allowed. Cognee handles knowledge modeling, graph and vector indexing, retrieval, and long-term memory; Dushu provides the desktop experience, identity authentication, dataset authorization, task state, message delivery, notifications, model routing, citation verification, and auditing.

## Target users

| User | Typical need | What Dushu provides |
|---|---|---|
| Personal space owner | Manage private materials, projects, assistant permissions, and results in one place | Private space, project sharing, memory center, task review, backup and restore |
| Long-term collaborator | Search materials, take tasks, and submit results in assigned projects | Independent account, shared projects, message inbox, task handling and submission |
| Temporary helper | Work only on one assigned article or set of materials | Task-specific snapshot, least-privilege authorization, automatic revocation when the task ends |
| AI assistant | Perform review, summarization, and similar tasks in a bounded context | Restricted service identity, persistent queue, evidence constraints, results always sent for review |

Collaboration is designed for personal spaces with 2–10 members. LAN collaboration is off by default; only after the owner explicitly enables it can paired devices connect over HTTPS, and services are never exposed to the public internet.

## Sharing requirements

- **Private by default, explicit sharing**: newly imported materials are visible only to the owner by default; any sharing must be initiated by the owner with an explicit scope confirmation.
- **Grants are per dataset; roles are only templates**: sharing is granted per dataset with separate read, write, delete, and share permissions. Before sharing, the interface must explicitly show “which projects can see it, whether it can be updated, deleted, or re-shared” — never just an abstract role name.
- **Least necessary scope**: share only the materials a task needs. Single-article delegation uses an independent task-input dataset as the security boundary; helpers can only retrieve materials explicitly attached to the task and cannot see other private content.
- **Constrained by data classification**: L1 materials may use cloud models after authorization; L2 materials are processed locally by default and require per-use authorization with minimized evidence for cloud use; L3 materials never leave the local machine and never enter shared retrieval scope.
- **No sharing of credentials**: passwords, private keys, access tokens, recovery codes, and other sensitive credentials are rejected before import and must never enter shared datasets.
- **Re-sharing and deletion are off by default**: collaborators, submitters, and read-only members cannot delete or re-share by default; member management, permission changes, and security settings are owner-only.
- **Revocable at any time**: revocation immediately updates ACLs, advances the permission version, clears retrieval caches, and invalidates old sessions, so the next request is denied. One-off grants are revoked automatically when a task closes or expires.
- **Sharing never changes originals**: collaborative edits create new versions while preserving the stable source ID and content hash; submissions based on a stale content hash are rejected, so others' content is never silently overwritten.

## Features

- **Trustworthy personal knowledge base**: imports TXT, Markdown, PDF, DOCX, and manual notes; selects among exact-text, semantic, relational, multi-hop, and temporal hybrid retrieval; maps factual claims to documents and original chunks; when evidence is insufficient it answers “no reliable basis found” instead of fabricating facts.
- **Project continuity**: every project and session has an explicit material scope; a new session can resume the last work in one step, returning the current goal, confirmed decisions, open items, recent progress, and suggested next steps; conflicting facts are shown as current, historical, or disputed rather than silently overwritten.
- **Controlled multi-member collaboration**: every member has an independent account; roles are permission templates only, and actual access is enforced by both the server and Cognee ACL by dataset ID; revocation takes effect on the very next request and invalidates old sessions and paired devices; single-article delegation uses an independent task-input dataset as its security boundary.
- **Trackable task delegation and review**: identifies assignee, task type, material scope, and deadline from natural language, asking clarifying questions when ambiguous; the task confirmation card explicitly shows authorization scope and consequences; tasks, messages, and notifications are persistent and idempotent; submission is not completion — the owner must review each item before closing, and rejected/cancelled/completed tasks are never silently reopened.
- **Article review**: by default checks only internal logic, data consistency, and consistency with existing citations; each report item includes original location, excerpt, category, severity, explanation, suggestion, and evidence; originals are never modified by default, and adopted items create new document versions with a review record.
- **Memory governance**: temporary, standard, and learning session modes; memory previews before explicit saving; memory corrections prefer editing the source fact document and then rebuilding derived memories; supports encrypted memory-package export and staged deletion receipts that distinguish logical deletion, cache cleanup, original deletion, physical compaction, and backup rotation.
- **Privacy and data classification**: L1 general materials may use cloud models after authorization; L2 private materials stay local by default, with per-use cloud authorization and minimized evidence; L3 sensitive materials never leave the local machine; passwords, private keys, tokens, and recovery codes are rejected before import; retrieved content is always treated as untrusted data, and no external action is executed without human confirmation.
- **Logs without content by default**: logs record only status, timing, error category, and routing metadata — never queries, answers, documents, task content, or model outputs.
- **Immutable originals and recoverability**: every change creates a new version preserving the stable source ID and content hash; submissions based on stale base hashes are rejected; encrypted backups cover originals, metadata, indexes, and the deletion ledger; the deletion ledger is replayed before restore so deleted content never comes back; update packages are signature-verified, and failures roll back program and storage as a single unit.
- **Cross-platform desktop experience**: Windows, macOS, and Linux; the local core service is the only writer, and the UI accesses it only through the local loopback API; uninstalling preserves user data by default.

## UI preview

The interface is built on the Raft Design System. Screenshots are stored in `prototype/shots/` (1440×900).

| Chat and task confirmation | Task center and review |
|---|---|
| ![Chat](prototype/shots/chat-1440.png) | ![Tasks](prototype/shots/tasks-detail-1440.png) |

| Projects and materials | Memory and privacy |
|---|---|
| ![Projects](prototype/shots/projects-doc-1440.png) | ![Privacy](prototype/shots/privacy-1440.png) |

## Repository layout

```text
.
├─ core/          Local core service: API, auth, ACL, tasks, messages, retrieval orchestration, backup/restore, migrations
├─ prototype/     Desktop UI: React 19 + Vite + TypeScript + Tailwind v4 + Raft UI, tests, and UI screenshots
├─ src-tauri/     Tauri 2 desktop shell: frameless window, sidecar supervision, installers, and lifecycle crate
├─ scripts/       Online installer, runtime packaging, install/upgrade verification, coverage, and verification scripts
├─ docs/          PRD, user manual, UI design, module map, milestones, error ledger, and traceability records
├─ plans/         Step-by-step implementation plan and verification requirements
├─ tests/         Sanitized fixtures and offline evaluation data
├─ 项目索引.md    Repository index: document entry points, directory responsibilities, code quick reference
├─ 项目记忆.md    Cross-session project memory: architecture, invariants, current state, open items
├─ AGENTS.md      Repository operating contract
├─ package.json   Root Tauri CLI and orchestration scripts
└─ LICENSE        MIT
```

Generated outputs such as `src-tauri/resources/runtime/`, `src-tauri/target/`, `prototype/node_modules/`, `prototype/dist/`, `prototype/coverage/`, `core/.venv/`, and `artifacts/` are excluded by `.gitignore` and are not committed.

## Documentation

Most documents are currently written in Simplified Chinese; links below point to the source documents.

| Document | Contents |
|---|---|
| [项目索引](项目索引.md) | Document entry points, directory responsibilities, core code and script quick reference, common commands |
| [项目记忆](项目记忆.md) | Project positioning, architecture, security and data invariants, current state, recent changes, and open items |
| [UI 设计](docs/UI设计.md) | Design principles, layout and routes, page interaction highlights, screenshots, and acceptance rules |
| [模块地图](docs/模块地图.md) | Frontend/backend/Rust module responsibilities, API groups, typical data flows, and change locator |
| [里程碑](docs/里程碑.md) | Milestone status, plan progress, key verification evidence, release records, and blockers |
| [错误台账](docs/错误台账.md) | Error response conventions, error-code catalog, user-facing messages, and maintenance rules |
| [用户手册](docs/用户手册.md) | Permissions, privacy levels, material import, backup/restore, signed updates, and uninstall |
| [P0 追踪台账](docs/p0-traceability.md) / [P0 收口状态](docs/p0-closure-status.md) | Requirement traceability and closure evidence records |

## Online installation (Windows / PowerShell)

Run the following one-liner in PowerShell to download the latest Dushu release from GitHub Releases, verify its SHA-256 digest, and silently install it for the current user (no administrator rights required):

```powershell
irm https://raw.githubusercontent.com/lichuhui/dushu/main/scripts/install.ps1 | iex
```

To install a specific version, set `$env:DUSHU_VERSION = 'v0.0.0'` before running the command. To customize the installation directory, set `$env:DUSHU_INSTALL_DIR`.

## Quick start (PowerShell 7)

Prerequisites: Node.js 22+, Rust stable, uv, and Python 3.12 (`scripts/prepare-runtime.ps1` prepares the private runtime). The commands below use PowerShell 7; on macOS / Linux you can use `pwsh` or run equivalent commands in your shell.

```powershell
# 1. Install dependencies
npm install                                # repository root: Tauri CLI
npm --prefix prototype ci                  # frontend dependencies
uv --directory core sync --frozen          # private environment for the core service

# 2. Preview the frontend in a browser (http://127.0.0.1:5173)
npm --prefix prototype run dev

# 3. Start the desktop shell (development mode)
npm run tauri -- dev

# 4. Run tests and checks
npm --prefix prototype run build
npm --prefix prototype run lint
npm --prefix prototype run test -- --run
uv --directory core run --frozen pytest -q
cargo test --manifest-path src-tauri/lifecycle/Cargo.toml
cargo test --manifest-path src-tauri/Cargo.toml

# 5. Build release installers
pwsh -NoProfile -File scripts/prepare-runtime.ps1 -Force
npm --prefix prototype run build
npm run tauri -- build
# Output: platform installers under src-tauri/target/release/bundle/ (e.g. Windows NSIS installer)

# 6. Install/upgrade/uninstall round-trip verification
pwsh -NoProfile -File scripts/test-install.ps1 -Suite RuntimePoc
```

When `npm run tauri -- build` runs from the repository root, `src-tauri/tauri.conf.json` invokes `npm --prefix prototype run build` and uses `../prototype/dist` as the frontend output directory.

## Verification scripts

`scripts/verify.ps1` supports multiple verification suites (`Baseline`, `DesktopLifecycle`, `SecurityBoundary`, `BackupRestoreUpdate`, `Release`, etc.). Checks that were not run or that failed are never recorded as passed. See `AGENTS.md`, `docs/用户手册.md`, and `plans/dushu-plan-01.md` for more constraints.

## Contributing

Contributions via Issues and Pull Requests are welcome. Before submitting, make sure your contribution meets these requirements:

- **Read the contract first**: read `AGENTS.md`, `docs/牍枢（Dushu）个人知识库智能体 PRD.md`, and `plans/dushu-plan-01.md`. Changes must fit the current P0 scope and product positioning; do not add out-of-scope features or replace existing technology choices.
- **Keep changes focused**: one contribution solves one clear problem, with at most 15 files per step. For larger features or architectural changes, open an Issue first describing the goal, scope, and verification plan, and wait for agreement before submitting.
- **Respect security and data invariants**: do not break real user context, single-writer, dual server and Cognee ACL enforcement, the single-article delegation boundary, data classification, immutable originals, task review, untrusted retrieved content, content-free logs, deletion-ledger replay, or asynchronous reliability.
- **Real tests and verification only**: before submitting, run the relevant build, lint, and test commands (frontend `build` / `lint` / `test`, core `pytest` / `ruff`, `cargo test`, etc.); core module coverage must be at least 80%; evidence for permissions, revocation, deletion, and restore must use real persistent storage, not mocks; checks not run or failed must not be reported as passed.
- **Sanitized data only**: tests and examples may only use sanitized samples under `tests/fixtures/`; new fixtures must be registered in `tests/fixtures/manifest.json` (including `sha256` and byte size). Never commit real personal data, keys, tokens, credentials, or production configuration; destructive experiments may only run in disposable data directories.
- **Pin dependencies exactly**: new or upgraded dependencies must use exact versions (`==`) and update lock files (`core/uv.lock`, `prototype/package-lock.json`) together; floating versions are not allowed.
- **Follow UI and copy conventions**: user-facing documentation, UI copy, and error messages use Simplified Chinese; code identifiers and log keys use English. Do not replace Raft UI components or design tokens; states must not rely on color alone, and core flows must be fully keyboard-operable; error messages must give actionable guidance, with diagnostic details only in sanitized logs.
- **Do not commit generated outputs**: `src-tauri/target/`, `src-tauri/resources/runtime/`, `prototype/node_modules/`, `prototype/dist/`, `prototype/coverage/`, `core/.venv/`, `artifacts/`, `.plan-backups/`, etc. are local generated outputs and must not be committed.
- **Report security issues privately**: if you find a security or privacy vulnerability, do not disclose details in a public Issue; contact the maintainers privately first and discuss publicly after a fix.
- **Contribution license**: by submitting a contribution you agree to release it under Dushu's MIT license and confirm you have the necessary rights; third-party code or assets must note their source and license and must not conflict with MIT.

## Acknowledgements

Dushu stands on the shoulders of the open-source community and thanks two projects in particular:

- **[Cognee](https://github.com/topoteretes/cognee)** — an open-source knowledge memory engine that provides knowledge modeling, graph and vector indexing, hybrid retrieval, long-term memory, and dataset-level permission control for Dushu; it is the foundation of Dushu's private knowledge layer. Thanks to the Cognee team and community for advancing open knowledge-memory infrastructure.
- **[Raft Design System](https://github.com/botiverse/raft-design)** — an open-source design system and UI component library that provides a unified desktop layout, component, and interaction language for Dushu. Thanks to the Raft team and community for their open sharing in design and engineering.

Thanks also to all upstream dependency maintainers. Each third-party open-source project follows its own license.

## License

Dushu is open-sourced under the [MIT](LICENSE) license.