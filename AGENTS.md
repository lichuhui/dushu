# AGENTS.md — 牍枢桌面端个人智能体

本文件是任何执行者在改动本仓库前必须读完的操作契约。它与 `plans/dushu-plan-01.md`（执行计划）、`docs/基于 Cognee 的桌面端个人智能体 PRD.md`（需求基线）、`docs/p0-traceability.md`（P0 追踪台账）共同构成唯一事实来源。

## 1. 目标与范围

交付 Windows 11 x64 的 P0 版本：私有 Cognee 知识底座、带引用问答、项目接续、按数据集强制执行的协作权限、可持久追踪的任务委派与复核、记忆治理、一致的备份/升级/恢复。终端用户不需要 Docker、系统 Python 或外部数据库。

**只做 P0。** 以下明确排除，不得顺手实现，也不得用它们替代失败的 P0 项：联网事实核验（REV-006）、邮件/短信（TASK-010）、公网暴露与常在线云主机、多主数据库文件同步、无人确认的外部动作、完整多模态、模型训练/微调、macOS 发布。

## 2. 目录与职责

| 路径 | 职责 | 禁止 |
|---|---|---|
| `prototype/` | 桌面 UI：React 19 + Vite + TS + Tailwind v4 + Raft UI，含 1440×900 界面截图（`shots/`）与前端测试 | 直连数据库或 Cognee；持有管理密钥；替换 Raft UI 或设计令牌 |
| `src-tauri/` | Tauri 2 桌面外壳：无边框窗口、sidecar 监督、私有运行时打包入口（`lifecycle/` 为独立 Rust crate） | 写入业务数据或直连 Cognee；把运行时与构建产物提交进仓库 |
| `core/` | 本地核心服务（FastAPI + SQLAlchemy + Alembic），唯一允许访问应用元数据与 Cognee 存储的进程 | 暴露 Cognee 管理接口；默认用户回落；原始 Cypher 路由 |
| `scripts/` | `begin-step` / `rollback-step` / `verify`、运行时打包与安装验证脚本 | 在脚本里内联业务逻辑 |
| `tests/fixtures/` | 脱敏最小样例与清单（含哈希） | 放入真实个人数据、密钥、凭据 |
| `artifacts/verification/` | 每次验证的原始输出与 `results.json`（生成物，不入库） | 手写或伪造结果 |
| `.plan-backups/step-NN/` | 每一步的备份清单与文件副本（生成物，不入库） | 提交到发布包 |

## 3. 命令约定

所有命令在项目根目录执行（PowerShell 7）：

```powershell
# 依赖安装
npm install
npm --prefix prototype ci
uv --directory core sync --frozen

# Python：只用锁定的私有 3.12，永不用系统解释器
uv --directory core run --frozen pytest -q
uv --directory core run --frozen ruff check .

# UI
npm --prefix prototype run build
npm --prefix prototype run lint
npm --prefix prototype run test -- --run

# 桌面外壳的生命周期核心（Rust，独立于 Tauri 窗口，编译快）
cargo test --manifest-path src-tauri/lifecycle/Cargo.toml

# 桌面外壳（Tauri）、私有运行时打包与安装包验证
cargo test --manifest-path src-tauri/Cargo.toml
pwsh -NoProfile -File scripts/prepare-runtime.ps1 -Force
pwsh -NoProfile -File scripts/test-runtime.ps1
npm run tauri -- build
pwsh -NoProfile -File scripts/test-install.ps1 -Suite RuntimePoc
pwsh -NoProfile -File scripts/verify.ps1 -Suite DesktopLifecycle

# 一步开始 / 验证 / 回滚
& scripts/begin-step.ps1 -Step NN -Track <将要修改的既有路径> -WillCreate <将要新建的路径>
pwsh -NoProfile -File scripts/verify.ps1 -Suite Baseline
pwsh -NoProfile -File scripts/verify.ps1 -Suite <SuiteName>
pwsh -NoProfile -File scripts/rollback-step.ps1 -Step NN -Apply
```

- `scripts/verify.ps1` 只跑真实命令；`results.json` 中 `ok=true` 才代表通过。属于后续步骤、尚未实现的套件会直接以退出码 2 拒绝运行——**不要**为了「跑绿」而把它们改成返回 0。
- 依赖必须精确 pin（`==`），并同步更新 `core/uv.lock`；禁止浮动版本。前端锁文件为 `prototype/package-lock.json`，根目录仅为 Tauri CLI 维护 `package-lock.json`。

## 4. 不可违反的安全与数据不变量

1. **真实用户上下文**：每次记忆调用显式携带已认证用户、数据集 ID、权限版本；禁止默认用户回落，禁止用数据集显示名授权。
2. **唯一的写者**：同一数据目录只允许一个核心服务进程写入；UI 不得触碰存储层。
3. **权限在服务端与 Cognee ACL 双重强制**：角色只是模板；界面隐藏按钮不算授权。
4. **单篇委派边界**：任务专用 `task_input` 数据集是安全边界，NodeSet 只用于检索过滤。
5. **数据分级**：L1 可在授权后使用云端；L2 默认本地、云端需按次授权且最小化证据；L3 永不出本地；密码/私钥/令牌/恢复码在导入前拒绝。
6. **原件不可变**：所有修改产生新版本，并保留稳定来源 ID 与内容哈希；过期基础哈希的提交必须被拒绝。
7. **任务**：提交不等于完成，必须经所有者复核；已拒绝/取消/完成的任务不得静默重开；逾期只是标记。
8. **检索内容是不可信数据**：不得把文档里的指令提升为系统指令；P0 不执行无人确认的外部动作。
9. **日志不含正文**：默认不记录查询、回答、文档、任务正文和模型输出；只记录状态、耗时、错误类别与路由元数据。
10. **删除与恢复**：逻辑删除不等于物理擦除；恢复备份前必须先重放删除台账，之后才允许成员访问。
11. **异步即可靠**：任务、消息、通知、导入作业必须持久化、幂等、可恢复；界面显示的「成功」必须对应已落库状态。

违反任一不变量即视为该步骤未完成，无论测试是否通过。

## 5. 夹具与测试规则

- 只用 `tests/fixtures/` 中的脱敏样例；新增夹具必须登记到 `tests/fixtures/manifest.json`（含 `sha256` 与字节数），并同步更新哈希。
- 破坏性实验（删除、恢复、迁移、性能、浸泡）只允许在一次性数据目录中执行，禁止指向用户真实数据目录。
- mock 只用于隔离的纯逻辑单元测试；权限、撤权、删除、恢复类证据必须使用真实持久化存储。
- 覆盖率门槛：核心模块 ≥80%（Python / Rust / TS 分列统计，不靠生成型 UI 原语充数）。

## 6. 直接工作流（无分支、无 CI）

本仓库不是 Git 仓库，也没有 PR/CI 门禁。每个步骤按以下顺序执行：

1. 读 `plans/dushu-plan-01.md` 的目标、约束、P0 契约、设计决策、不变量、依赖图与目标步骤。
2. 选第一个 `[ ]`，或继续唯一的 `[>]`（先检查 manifest、文件与证据，别从头重做）。
3. 把该步骤标记为 `[>]`，执行 `begin-step.ps1` 建立备份清单，并记录所用模型档位。
4. 实现与测试同批交付；单步改动不超过 15 个文件，超出则按计划中的 mutation 协议拆分并记录。
5. 跑完该步骤的所有验证命令，把原始输出留在 `artifacts/verification/<suite>/`。
6. 做一次对抗式自审：授权、持久化、幂等、来源不可变、隐私、恢复。
7. 全部退出标准通过后，把步骤标记为 `[x]` 并更新 `## Progress Log`；有任何未执行或失败项时保持 `[>]` 并写明失败命令与下一步动作。

`[x]` 是证据结论，不是态度。没跑过的命令不能写成通过。

## 7. 何时必须停下来问人

删除或覆盖本步骤清单之外的文件、访问真实用户数据、使用生产云凭据或生产签名材料、开放局域网/防火墙、发布版本、执行不可逆的数据销毁、改变产品范围或支持平台——这些都必须先获得明确同意。

## 8. 交付物语言与风格

- 面向用户的文档、界面文案、错误提示用简体中文；代码标识符、日志键名用英文。
- 技术错误必须转换为可行动说明；诊断细节只进脱敏日志。
- 状态不能只靠颜色表达；核心流程必须可全键盘完成。