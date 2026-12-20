# 牍枢（Dushu）

> 私有知识底座 + 可追踪任务协作的 Windows 桌面端个人智能体。

牍枢把本地知识库（Cognee）、带引用问答、项目接续、按数据集强制的协作权限、任务委派与复核、记忆治理，以及一致的备份/升级/恢复，收进一个开箱即用的 Windows 11 x64 桌面应用——终端用户不需要 Docker、系统 Python 或外部数据库。

## 界面预览

界面基于 Raft Design System，截图位于 `prototype/shots/`（1440×900）。

| 对话与任务确认 | 任务中心与复核 |
|---|---|
| ![对话](prototype/shots/chat-1440.png) | ![任务](prototype/shots/tasks-detail-1440.png) |

| 项目与资料 | 记忆与隐私 |
|---|---|
| ![项目](prototype/shots/projects-doc-1440.png) | ![隐私](prototype/shots/privacy-1440.png) |

## 目录结构

```text
.
├─ core/          本地核心服务：API、认证、ACL、任务、消息、检索编排、备份恢复与迁移
├─ prototype/     桌面 UI：React 19 + Vite + TypeScript + Tailwind v4 + Raft UI、测试与界面截图
├─ src-tauri/     Tauri 2 桌面外壳：无边框窗口、sidecar 监督、Windows 安装包与 lifecycle crate
├─ scripts/       运行时打包、安装/升级验证、覆盖率统计与验证脚本
├─ docs/          产品需求、用户手册、需求追踪与 P0 状态记录
├─ plans/         分步实施计划与验证要求
├─ tests/         脱敏夹具与离线评测数据
├─ AGENTS.md      仓库操作契约
├─ package.json   根级 Tauri CLI 与编排脚本
└─ LICENSE        MIT
```

`src-tauri/resources/runtime/`、`src-tauri/target/`、`prototype/node_modules/`、`prototype/dist/`、`prototype/coverage/`、`core/.venv/`、`artifacts/` 等均为生成物，已由 `.gitignore` 排除，不入库。

## 快速开始（Windows 11 + PowerShell 7）

前置工具：Node.js 22+、Rust stable（MSVC）、uv，以及私有 Python 3.12（`scripts/prepare-runtime.ps1` 负责准备，无需系统 Python）。

```powershell
# 1. 安装依赖
npm install                                # 根目录：Tauri CLI
npm --prefix prototype ci                  # 前端依赖
uv --directory core sync --frozen          # 核心服务私有环境

# 2. 浏览器预览前端（http://127.0.0.1:5173）
npm --prefix prototype run dev

# 3. 启动桌面壳（开发模式）
npm run tauri -- dev

# 4. 运行测试与检查
npm --prefix prototype run build
npm --prefix prototype run lint
npm --prefix prototype run test -- --run
uv --directory core run --frozen pytest -q
cargo test --manifest-path src-tauri/lifecycle/Cargo.toml
cargo test --manifest-path src-tauri/Cargo.toml

# 5. 构建发布安装包
pwsh -NoProfile -File scripts/prepare-runtime.ps1 -Force
npm --prefix prototype run build
npm run tauri -- build
# 产物：src-tauri/target/release/bundle/nsis/牍枢_0.0.0_x64-setup.exe

# 6. 安装/升级/卸载往返验证
pwsh -NoProfile -File scripts/test-install.ps1 -Suite RuntimePoc
```

`src-tauri/tauri.conf.json` 在根目录执行 `npm run tauri -- build` 时，会调用 `npm --prefix prototype run build` 并以 `../prototype/dist` 作为前端产物目录。

## 验证脚本

`scripts/verify.ps1` 支持多个验证套件（`Baseline`、`DesktopLifecycle`、`SecurityBoundary`、`BackupRestoreUpdate`、`Release` 等）；未执行或失败的检查不会被记为通过。更多约束见 `AGENTS.md` 与 `plans/dushu-plan-01.md`。

## 安全与隐私要点

- 本地核心服务是唯一写者；界面通过本地 loopback API 访问，不直连数据库或 Cognee。
- 权限在服务端与 Cognee ACL 双重强制；角色只是模板，界面隐藏按钮不算授权。
- 数据分级：L1 可授权上云，L2 默认本地、按次授权上云且最小化证据，L3 永不出本地；密码/私钥/令牌/恢复码在导入前拒绝。
- 日志默认不记录查询、回答、文档、任务正文与模型输出；只记录状态、耗时、错误类别与路由元数据。
- 原件不可变，所有修改产生新版本并保留来源 ID 与内容哈希；恢复备份前先重放删除台账。

## 许可证

[MIT](LICENSE)