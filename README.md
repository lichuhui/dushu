<p align="center">
  <img src="images/dushu-logo.svg" alt="牍枢 Logo" width="120" height="120">
</p>

# 牍枢（Dushu）

简体中文 | [繁體中文](README.zh-TW.md) | [English](README.en.md) | [日本語](README.ja.md) | [한국어](README.ko.md) | [Español](README.es.md) | [Français](README.fr.md) | [Deutsch](README.de.md) | [Português](README.pt-BR.md) | [Русский](README.ru.md)

> **知识有据，协作有界。**

牍枢是一款**个人知识库智能体**：以个人数据主权为核心，支持多人协作。

它把**私有知识底座、带引用问答、项目接续、按数据集强制的协作权限、可追踪的任务委派与复核、记忆治理**，以及一致的备份/升级/恢复，收进一个开箱即用的桌面应用，支持 Windows、macOS 与 Linux。个人资料和协作边界始终由空间所有者掌握。

## 定位

牍枢是一款面向个人的知识库智能体，同时支持多人协作。个人所有者掌握知识库、项目与数据，可以邀请长期协作助理、临时协助者和 AI 助理，在明确授权的范围内共同查资料、接任务、提交结果并完成复核。

目标用户的资料往往分散在笔记、办公文档和对话中：资料查不到、项目上下文接不上、想让助理帮忙却不敢开放全部资料、委派出去的任务也说不清进展和结果是否被采纳。

牍枢同时解决四类问题：

- **资料可查** —— 本地知识库支持带引用的问答，回答能回到原文，证据不足时明确拒答。
- **上下文可续** —— 新会话可以继续此前的目标、已确认决定、未决事项和近期进展。
- **协作可授权** —— 所有者按项目或单篇资料授权，权限由服务端与 Cognee ACL 双重强制，随时可撤销。
- **任务可追踪** —— 一句“让 XXX 助理核对这篇文章”即可生成持久化任务，跟踪到提交、复核与采纳。

“个人”指空间和数据由所有者控制，而不是只能有一个登录账号。Cognee 负责知识建模、图与向量索引、检索和长期记忆；牍枢负责桌面交互、身份认证、数据集授权、任务状态、消息投递、通知提醒、模型路由、引用校验与审计。

## 目标用户

| 用户 | 典型诉求 | 牍枢提供的能力 |
|---|---|---|
| 个人空间所有者 | 统一管理私人资料、项目、助理权限和结果 | 私有空间、项目共享、记忆中心、任务复核、备份恢复 |
| 长期协作助理 | 在指定项目中查资料、接任务、提交结果 | 独立账号、共享项目、消息收件箱、任务处理与提交 |
| 临时协助者 | 只处理被委派的一篇文章或一组材料 | 任务专用快照、最小授权、任务结束后自动撤权 |
| AI 助理 | 在受限上下文中执行核对、总结等任务 | 受限服务身份、持久化队列、证据约束、结果必须送审 |

协作规模面向 2—10 名成员的个人空间；局域网协作默认关闭，由所有者显式开启后才可通过 HTTPS 配对访问，且不会跨公网暴露服务。

## 共享要求

- **默认私有，显式共享**：新导入的资料默认仅所有者可见，任何共享都必须由所有者主动发起并确认范围。
- **按数据集授权，角色只是模板**：共享以数据集为单位，按 read、write、delete、share 分别授予；共享前必须明确展示“可见项目、可更新、可删除、可再次分享”，不能只写抽象角色名。
- **最小必要范围**：只共享任务所需的资料；单篇委派使用独立的任务输入数据集作为安全边界，协助者只能检索任务明确附带的资料，看不到其他私有内容。
- **受数据分级约束**：L1 资料经授权后可共享使用云端模型；L2 资料默认仅本地处理，云端使用需按次授权并最小化证据；L3 资料永不出本地，不进入共享检索范围。
- **禁止共享凭据**：密码、私钥、访问令牌、恢复码等敏感凭据在导入前即被拒绝，不得进入共享数据集。
- **可再分享与删除默认关闭**：协作助理、提交助理、只读成员默认不能删除或再次分享；成员管理、权限变更与安全设置仅所有者可操作。
- **授权可随时撤销**：撤权后立即更新 ACL、提升权限版本、清理检索缓存并失效旧会话，下一次请求即被拒绝；任务关闭或到期时，单次授权自动撤销。
- **共享不改变原件**：协作中的修改只产生新版本并保留稳定来源 ID 与内容哈希，过期基础哈希的提交会被拒绝，不会静默覆盖他人内容。

## 功能特点

- **可信个人知识库**：支持 TXT、Markdown、PDF、DOCX 和手工笔记导入；按精确原文、语义、关系、多跳、时间等选择混合检索，事实性论断映射到文档和原文块；证据不足时回答“未找到可靠依据”，不编造事实。
- **项目接续**：每个项目和会话都有明确资料范围；新会话可一键继续上次工作，返回当前目标、已确认决定、未决事项、近期进展与建议下一步；冲突事实分当前、历史、争议展示，不静默覆盖。
- **受控的多成员协作**：每名成员拥有独立账号；角色只是权限模板，实际访问按数据集 ID 由服务端和 Cognee ACL 强制校验；撤权后下一次请求即被拒绝，旧会话与配对设备同步失效；单篇委派以独立的任务输入数据集为安全边界。
- **可追踪的任务委派与复核**：从自然语言识别执行人、任务类型、资料范围和截止时间，歧义时先追问；任务确认卡明确展示授权范围与后果；任务、消息、通知持久化且幂等；提交不等于完成，必须经所有者逐条复核后关闭，已拒绝/取消/完成的任务不会被静默重开。
- **文章核对**：默认只核对文内逻辑、数据前后一致性与已有引用一致性；报告逐项给出原文位置、摘录、类别、严重程度、说明、建议与证据；默认不改原文，采纳项形成新文档版本并保留复核记录。
- **记忆治理**：提供临时、标准、学习三种会话模式；显式保存记忆前先展示预览；记忆纠正优先修改源事实文档再重建派生记忆；支持导出加密记忆包，以及区分逻辑删除、缓存清理、原件删除、物理压缩与备份轮换的分阶段删除回执。
- **隐私与数据分级**：L1 一般资料经授权后可用云端模型；L2 私人资料默认本地、云端按次授权且最小化证据；L3 高敏资料永不出本地；密码、私钥、令牌、恢复码在导入前直接拒绝；检索内容始终视为不可信数据，不执行无人确认的外部动作。
- **默认不留正文的日志**：日志只记录状态、耗时、错误类别与路由元数据，不记录查询、回答、文档、任务正文和模型输出。
- **原件不可变与可恢复**：所有修改产生新版本并保留稳定来源 ID 与内容哈希，过期基础哈希的提交会被拒绝；加密备份覆盖原件、元数据、索引与删除台账，恢复前先重放删除台账，已删除内容不会复活；更新包经签名校验，失败时程序与存储作为一个单元回滚。
- **跨平台桌面体验**：支持 Windows、macOS 与 Linux；本地核心服务是唯一写者，界面只通过本地回环 API 访问；卸载默认保留用户数据。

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
├─ src-tauri/     Tauri 2 桌面外壳：无边框窗口、sidecar 监督、桌面安装包与 lifecycle crate
├─ scripts/       在线安装、运行时打包、安装/升级验证、覆盖率统计与验证脚本
├─ docs/          产品需求、用户手册、UI设计、模块地图、里程碑、错误台账与追踪记录
├─ plans/         分步实施计划与验证要求
├─ tests/         脱敏夹具与离线评测数据
├─ 项目索引.md    仓库导航：文档入口、目录职责与代码速查
├─ 项目记忆.md    跨会话项目上下文：架构、不变量、当前状态与剩余项
├─ AGENTS.md      仓库操作契约
├─ package.json   根级 Tauri CLI 与编排脚本
└─ LICENSE        MIT
```

`src-tauri/resources/runtime/`、`src-tauri/target/`、`prototype/node_modules/`、`prototype/dist/`、`prototype/coverage/`、`core/.venv/`、`artifacts/` 等均为生成物，已由 `.gitignore` 排除，不入库。

## 文档导航

| 文档 | 内容 |
|---|---|
| [项目索引](项目索引.md) | 文档入口、目录职责、核心代码与脚本速查、常用命令 |
| [项目记忆](项目记忆.md) | 项目定位、技术架构、安全与数据不变量、当前状态、最近变更与剩余项 |
| [UI 设计](docs/UI设计.md) | 设计原则、布局与路由、页面交互要点、截图与验收规范 |
| [模块地图](docs/模块地图.md) | 前后端与 Rust 模块职责、API 分组、典型数据流与改动定位 |
| [里程碑](docs/里程碑.md) | 里程碑状态、计划进度、关键验证证据、发布记录与阻塞项 |
| [错误台账](docs/错误台账.md) | 错误响应约定、错误码目录、用户提示与维护规则 |
| [用户手册](docs/用户手册.md) | 权限、隐私分级、资料导入、备份恢复、签名更新与卸载 |
| [P0 追踪台账](docs/p0-traceability.md) / [P0 收口状态](docs/p0-closure-status.md) | 需求追踪与收口证据记录 |

## 在线安装（Windows / PowerShell）

在 PowerShell 中执行以下一行命令，即可从 GitHub Releases 下载最新版牍枢、校验 SHA-256 并静默安装到当前用户目录（无需管理员权限）：

```powershell
irm https://raw.githubusercontent.com/lichuhui/dushu/main/scripts/install.ps1 | iex
```

如需安装指定版本，可先设置 `$env:DUSHU_VERSION = 'v0.0.0'`，再执行上述命令；如需自定义安装目录，可设置 `$env:DUSHU_INSTALL_DIR`。

## 快速开始（PowerShell 7）

前置工具：Node.js 22+、Rust stable、uv，以及 Python 3.12（`scripts/prepare-runtime.ps1` 负责准备私有运行时）。以下命令以 PowerShell 7 为例，macOS / Linux 可使用 `pwsh` 或在对应 shell 中执行等价命令。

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
# 产物：src-tauri/target/release/bundle/ 下对应平台的安装包（如 Windows NSIS 安装包）

# 6. 安装/升级/卸载往返验证
pwsh -NoProfile -File scripts/test-install.ps1 -Suite RuntimePoc
```

`src-tauri/tauri.conf.json` 在根目录执行 `npm run tauri -- build` 时，会调用 `npm --prefix prototype run build` 并以 `../prototype/dist` 作为前端产物目录。

## 验证脚本

`scripts/verify.ps1` 支持多个验证套件（`Baseline`、`DesktopLifecycle`、`SecurityBoundary`、`BackupRestoreUpdate`、`Release` 等）；未执行或失败的检查不会被记为通过。更多约束见 `AGENTS.md`、`docs/用户手册.md` 与 `plans/dushu-plan-01.md`。

## 开源贡献要求

欢迎通过 Issue 和 Pull Request 参与牍枢。提交贡献前请确认满足以下要求：

- **先读契约再动手**：阅读 `AGENTS.md`、`docs/牍枢（Dushu）个人知识库智能体 PRD.md` 与 `plans/dushu-plan-01.md`，变更必须符合当前 P0 范围与产品定位，不顺手加入范围外功能或替换既有技术选型。
- **保持改动聚焦**：一个贡献只解决一个明确问题，单步改动不超过 15 个文件；涉及较大功能或架构调整时，请先开 Issue 说明目标、范围与验证计划，达成一致后再提交。
- **遵守安全与数据不变量**：不得破坏真实用户上下文、唯一写者、服务端与 Cognee ACL 双重强制、单篇委派边界、数据分级、原件不可变、任务复核、不可信检索内容、日志不含正文、删除台账重放与异步可靠性等约束。
- **测试与验证必须真实**：提交前运行相关的构建、lint 与测试命令（前端 `build` / `lint` / `test`、核心 `pytest` / `ruff`、`cargo test` 等）；核心模块覆盖率不低于 80%；权限、撤权、删除、恢复类证据必须使用真实持久化存储，不能用 mock 替代；未执行或失败的检查不得写成通过。
- **只使用脱敏数据**：测试与示例只能使用 `tests/fixtures/` 中的脱敏样例，新增夹具须登记到 `tests/fixtures/manifest.json`（包含 `sha256` 与字节数）；禁止提交真实个人数据、密钥、令牌、凭据或生产配置；破坏性实验只能在一次性数据目录中执行。
- **依赖精确锁定**：新增或升级依赖必须精确固定版本（`==`）并同步更新锁文件（`core/uv.lock`、`prototype/package-lock.json`），禁止浮动版本。
- **遵循界面与文案规范**：面向用户的文档、界面文案和错误提示使用简体中文，代码标识符与日志键名使用英文；不得替换 Raft UI 组件或设计令牌；状态不能只靠颜色表达，核心流程必须可全键盘完成；错误提示要给出可行动说明，诊断细节只进脱敏日志。
- **不提交生成物**：`src-tauri/target/`、`src-tauri/resources/runtime/`、`prototype/node_modules/`、`prototype/dist/`、`prototype/coverage/`、`core/.venv/`、`artifacts/`、`.plan-backups/` 等均为本地生成物，不应进入提交。
- **安全漏洞私下报告**：发现安全或隐私漏洞时，请勿在公开 Issue 中披露细节，先与维护者私下沟通，待修复后再公开讨论。
- **贡献许可**：提交贡献即表示你同意以牍枢的 MIT 协议发布该贡献，并确认你拥有相应权利；引入第三方代码或素材须注明来源与许可证，且不得与 MIT 协议冲突。

## 致谢

牍枢站在开源社区的肩膀上，特别感谢以下两个项目：

- **[Cognee](https://github.com/topoteretes/cognee)** —— 开源知识记忆引擎，为牍枢提供知识建模、图与向量索引、混合检索、长期记忆以及数据集级权限控制，是牍枢私有知识底座的基础。感谢 Cognee 团队与社区持续推动开放的知识记忆基础设施。
- **[Raft Design System](https://github.com/botiverse/raft-design)** —— 开源设计系统与界面组件库，为牍枢提供统一的桌面端布局、组件与交互语言。感谢 Raft 团队与社区在设计与工程上的开放分享。

也感谢所有上游依赖的维护者。各第三方开源项目遵循其各自许可证。

## 许可证

牍枢以 [MIT](LICENSE) 协议开源。