# 牍枢 UI 设计说明

> 适用范围：`prototype/` 桌面界面。基线：React 19 + Vite + TypeScript + Tailwind v4 + `@botiverse/raft-ui`（Raft Design System）。
> 设计令牌与组件能力来自 Raft UI，本项目不替换 Raft 组件，也不另起一套设计令牌。

## 1. 设计原则

- **贴合 Raft 语言**：桌面端使用 Raft 的布局、外壳、按钮、卡片、面板与字体层级；页面优先组合 `@botiverse/raft-ui` 现有组件，只在确实缺少能力时用 Tailwind 写局部样式。
- **无原生标题栏**：`src-tauri/tauri.conf.json` 设置 `decorations: false`，由 `TopBar` 自绘标题栏与窗口控制（最小化 / 最大化或还原 / 关闭），顶栏带 `data-tauri-drag-region` 可拖动。
- **一屏一个主操作**：每屏只保留一个粉色 `primary` 按钮；其余操作使用 `outline`、`ghost` 或 `danger-outline`；黄色框架上的按钮使用 `variant="on-frame"`。
- **状态不只靠颜色**：Badge / ToneBadge 同时带文字，`TaskCardStatus` 带 `aria-label`，未读状态同时使用方形提示点与文字。
- **先说明后果，再执行**：删除、撤权、关闭任务、恢复备份、安装更新等破坏性或不可逆操作，必须在对话框或横幅中说明影响对象、受众、是否可恢复以及后续动作。
- **如实展示状态**：未连接、加载中、失败、降级、自检未通过都要明确显示，不伪造成功，不用演示数据填充真实页面。
- **可访问与可键盘完成**：核心流程支持全键盘，对话框与菜单保持焦点管理，交互元素提供可读名称与 `aria-label`。
- **隐私默认收紧**：隐私页将「记录正文与模型输出」「匿名错误上报」锁定为关闭，只允许路由元数据与 7 天调试日志。
- **不变量落到界面**：L3 永不出本地、云端按次授权与最小化证据、仅 `task_input` 单篇快照、任务关闭自动撤权、撤权三项即时回执、恢复前先重放删除台账、原件不可变（新版本 + 内容哈希）。

## 2. 布局与导航

### 2.1 外壳结构

| 区域 | 文件 | 职责 |
|---|---|---|
| 顶栏 | `prototype/src/shell/TopBar.tsx` | 自绘标题栏、窗口拖拽区、窗口控制、全局搜索入口、通知与账号入口 |
| 左侧主导航 | `prototype/src/shell/Rail.tsx` | `AppRail` 目的地图：对话 / 收件箱 / 任务 / 项目与资料 / 记忆 / 成员与权限 / 模型与隐私；「更多」内含设计总览、首次运行演示、备份与恢复；底部帮助入口 |
| 侧栏 | `prototype/src/shell/Sidebars.tsx` | 对话侧栏（已保存、草稿、已置顶、频道、私信）、记忆与设置侧栏（`SidebarHeader`） |
| 搜索 | `prototype/src/shell/SearchDialog.tsx` | 全局搜索对话框 |
| 壳层组合 | `prototype/src/shell/Shell.tsx` | 桌面外壳、侧栏状态、桌面通知轮询与确认回执 |
| 页面容器 | `prototype/src/ui/Page.tsx`、`Text.tsx` | 页面骨架与文本辅助组件 |

按 Raft 规则，收件箱、任务、项目、成员、隐私等页面不再额外套 Sidebar，只保留 Rail；主页面使用 `Panel edge="inset"`，详情面板使用 `Panel edge="attached"`。

### 2.2 页面与路由

路由为 hash 路由，由 `prototype/src/lib/router.tsx` 提供导航上下文，`App.tsx` 负责分发；启动时先查询初始化状态，未初始化的空间自动跳转 `#/onboarding`。

| 路由 | 页面文件 | 主要用途 |
|---|---|---|
| `#/chat` | `pages/ChatPage.tsx` | 带引用问答、引用定位、反馈、项目接续、任务草稿确认 |
| `#/inbox` | `pages/InboxPage.tsx` | 收件箱、任务消息与通知 |
| `#/tasks` | `pages/TasksPage.tsx` | 任务列表/详情、文章核对发现项、逐条复核、采纳另存、快照、任务线程 |
| `#/projects` | `pages/ProjectsPage.tsx` | 项目、数据集、资料列表、导入、文档详情与版本 |
| `#/memory` | `pages/MemoryPage.tsx` | 长期记忆、冲突事实、来源纠正、记忆导出与分阶段删除回执 |
| `#/members` | `pages/MembersPage.tsx` | 成员、邀请、权限模板、按数据集的授权与撤权、配对设备 |
| `#/privacy` | `pages/PrivacyPage.tsx` | 数据分级、云端路由与逐次授权、模型组件下载/取消/状态、连接器白名单 |
| `#/settings` | `pages/SettingsPage.tsx` | 通用设置、备份与恢复、自动备份调度、签名更新与回滚 |
| `#/overview` | `pages/OverviewPage.tsx` | 设计总览（演示入口） |
| `#/onboarding` | `pages/OnboardingPage.tsx` | 首次运行引导：所有者账号、目录配置、存储自检 |

## 3. 视觉与样式约定

- **样式入口**：`prototype/src/index.css` 仅导入 `tailwindcss` 与 `@botiverse/raft-ui/styles.css`，并补充本地字体回退与无边框窗口拖拽规则。
- **字体**：标题与正文使用本地打包的 Space Grotesk Variable（`--heading-font` / `--sans-font`），等宽使用 Space Mono（`--mono-font`）；CJK 依次回退到 PingFang SC、Hiragino Sans GB、Microsoft YaHei、Noto Sans SC、Noto Sans CJK SC。运行时不请求 Google Fonts。
- **设计令牌**：继续使用 Raft UI 令牌（如 `--layer-frame`、`--primary`）；文字选中态使用 `color-mix(in oklch, var(--primary, #e8a400) 35%, transparent)`。
- **无原生滚动条样式篡改**：`npm run lint` 会执行 `@botiverse/raft-ui/checks/native-scroll-css.mjs` 检查，禁止用自定义滚动条样式替换原生滚动。
- **图标**：使用 `@botiverse/ricons` 与 `lucide-react`；图标按钮必须有可读的 `aria-label`。
- **窗口交互**：`prototype/src/lib/desktop.ts` 调用 Tauri 命令 `window_minimize` / `window_toggle_maximize` / `window_close`；浏览器预览时给出「仅在桌面壳中生效」的提示。

## 4. 数据接入与状态反馈

- **唯一数据入口**：页面通过 `src/lib/api.ts` 请求本地核心服务的回环 API；`src/lib/live.ts` 负责连接态、错误文案与标签映射。UI 不直接访问数据库、文件或 Cognee。
- **错误提示**：服务端错误统一为 `{"error":{"code","message"}}`；`DushuApiError` 根据 `ACTION_BY_CODE` 优先展示可行动的中文提示，未覆盖的错误码回退服务端 `message`，再回退「操作未完成，请稍后重试。」完整错误码见 `docs/错误台账.md`。
- **会话失效**：`isSessionError` 识别 session/auth 类错误并引导重新登录。
- **连接态**：`core_unavailable` 与 `network_error` 分别表示尚未连接本地核心服务、连接中断；页面显示真实断连状态，不展示缓存或演示数据。
- **加载与空态**：加载中、空列表、筛选无结果、权限不足均有独立文案；任务、导入、备份等长任务展示已落库的状态与阶段回执。
- **桌面通知**：顶栏与侧栏通知数来自 `/notifications`；桌面通知使用持久化 outbox，已确认的通知重启后不重复弹出，未确认通知最多补发一次。

## 5. 页面设计要点

| 页面 | 关键交互与约束 |
|---|---|
| 对话 | 回答必须带引用，证据不足显示拒答；引用可回到原文位置；项目接续展示目标、已确认决定、未决事项、近期进展与建议下一步；任务草稿经所有者确认后才落库 |
| 任务 | 确认卡完整展示执行人、类型、资料范围、权限与截止时间；提交后进入待复核；逐条采纳/拒绝/退回；关闭任务自动撤权；已拒绝/取消/完成任务不得静默重开 |
| 项目与资料 | 导入前选择项目、数据级别与共享范围；密码/私钥/令牌/恢复码在导入前拒绝；修改生成新版本并保留来源 ID 与内容哈希 |
| 记忆 | 临时/标准/学习三种会话模式；显式保存前展示预览；纠正优先修改源事实再重建派生记忆；删除回执区分逻辑删除、缓存清理、原件删除、历史清理、物理压缩与备份轮换 |
| 成员与权限 | 展示具体 read/write/delete/share 权限而非只写角色名；撤权回执分别显示新访问、活动任务与缓存清理状态；邀请可过期、撤销、不可复用 |
| 模型与隐私 | L1/L2/L3 分级说明；L2 云端按次授权；模型组件显示文件名、体积、已下载字节、哈希与可用状态；下载完成且校验通过才标记可用 |
| 设置 | 备份/恢复需所有者发起，恢复到隔离新目录并先重放删除台账；更新先验证签名与版本锁，再在隔离副本演练迁移，失败时程序与存储整体回滚 |
| 首次引导 | 明确展示每一步结果；未通过自检不显示「就绪」；失败步骤给出可行动说明 |

## 6. 截图与走查

`prototype/shots/` 保存 1440×900 视口截图（Edge headless 生成），覆盖：

- 对话：`chat-1440.png`、`chat-drag-lift.png`、`chat-drag-refused.png`、`chat-pin-before.png`、`chat-pinned.png`、`chat-pinned-dnd.png`
- 任务：`tasks-1440.png`、`tasks-detail-1440.png`
- 项目与资料：`projects-1440.png`、`projects-doc-1440.png`
- 记忆：`memory-long-1440.png`、`memory-conflicts-1440.png`、`memory-deletion-1440.png`
- 成员与权限：`members-1440.png`、`members-plain-1440.png`
- 隐私：`privacy-1440.png`
- 收件箱与设置：`inbox-1440.png`、`settings-general-1440.png`、`settings-backup-1440.png`、`settings-about-1440.png`
- 总览与引导：`overview-1440.png`、`onboarding-1440.png` ~ `onboarding-5-1440.png`

## 7. 测试与验收

- 结构/文案/接线测试：`prototype/src/screens/*.test.tsx`（验证真实接线后关键文案，以及「未连接不展示演示数据」）。
- 可访问性测试：`prototype/src/accessibility.test.ts`。
- 路由、API、桌面控制与 live 层单测：`prototype/src/lib/*.test.ts(x)`。
- 前端检查命令：`npm --prefix prototype run build`、`lint`、`test -- --run`。
- 新增界面必须满足：状态不只靠颜色；核心流程可全键盘完成；破坏性操作说明后果；错误提示可行动；正文不入日志；不替换 Raft UI 组件与设计令牌。