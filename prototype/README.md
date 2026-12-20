# 牍枢 · 前端界面（prototype/）

> React 19 + Vite + TypeScript + Tailwind v4 + `@botiverse/raft-ui` 界面层，已接通本地核心服务；保留 1440×900 界面截图（`shots/`）。Tauri 2 桌面外壳位于项目根目录的 `../src-tauri/`。

## 运行

```bash
# 在 prototype/ 目录内
npm ci
npm run dev          # 本地开发（浏览器预览，hash 路由，http://127.0.0.1:5173）
npm run build        # tsc -b && vite build → dist/
npm run lint         # oxlint + raft-ui native-scroll-css 检查
npm run test -- --run

# 在项目根目录运行桌面壳（需先 npm install 安装根级 Tauri CLI 与准备运行时）
npm run tauri -- dev
npm run tauri -- build  # 构建 NSIS 安装包
```

## 目录结构

```
prototype/
├─ src/
│  ├─ main.tsx / App.tsx          # 入口 + 路由分发（raft 页面）
│  ├─ index.css                   # raft-ui 样式入口 + 无边框窗口拖拽区规则
│  ├─ shell/                      # TopBar（自绘标题栏/窗口控制）、Rail、Sidebars、Shell、SearchDialog
│  ├─ pages/                      # Chat / Inbox / Tasks / Projects / Memory / Members / Privacy / Settings / Overview / Onboarding
│  ├─ ui/                         # Page、Text 辅助组件
│  ├─ lib/router.tsx              # hash 路由与导航上下文
│  ├─ lib/live.ts                 # 公共 live API 解析层（连接态、错误文案、任务/通知标签等）
│  ├─ lib/cloudModels.ts          # 云端模型目录与隐私路由辅助
│  ├─ lib/data.ts                 # 新原型残留的展示样例（仅旧测试引用，页面已不再使用）
│  ├─ lib/desktop.ts              # Tauri 窗口控制（最小化 / 最大化 / 关闭）
│  └─ lib/api.ts                  # 本地核心服务客户端（已接入全部 raft 页面）
├─ shots/                         # 1440×900 界面截图（Edge headless 生成）
├─ index.html / vite.config.ts / tsconfig*.json / package.json
```

## 无原生标题栏

- `../src-tauri/tauri.conf.json`：主窗口 `decorations: false`，由 `TopBar` 自绘标题栏。
- 顶栏（`WebTopBarRoot/Start/Center/End`）带 `data-tauri-drag-region`，可拖动窗口；`src/index.css` 为拖拽区与按钮补 `app-region` 规则。
- 最小化 / 最大化或还原 / 关闭三个窗口按钮调用 `src/lib/desktop.ts` → Tauri 命令 `window_minimize` / `window_toggle_maximize` / `window_close`（`../src-tauri/src/main.rs`）；浏览器预览时给出「仅在桌面壳中生效」的提示。

## 界面与数据说明

- 十个工作区页面与首次运行引导按 raft 界面实现，路由沿用 `#/chat`、`#/tasks`、`#/projects`、`#/memory`、`#/members`、`#/privacy`、`#/settings`、`#/inbox`、`#/overview`、`#/onboarding`。
- 所有业务页面均已通过 `src/lib/live.ts` + `src/lib/api.ts` 接入真实本地核心服务（不再使用演示数据）；启动时 `App.tsx` 先查询初始化状态，未初始化则进入首次运行引导。
  - 对话：真实问答（`answer`）、引用定位、反馈（`submitAnswerFeedback`）、项目接续（`getContinuation` / `continueWork` / `recordContinuityItem`）、任务草稿（`createTaskDraft` / `confirmTaskDraft` / `discardTaskDraft`）。
  - 任务：列表与详情、核对发现项（`analyzeTaskReview` / `decideTaskFinding`）、复核收口与采纳另存（`adoptTaskReview`）、快照（`prepareTaskSnapshot`）、任务动作与线程、计时器扫描；顶栏与侧栏通知数来自真实通知接口。
  - 项目、记忆、成员与权限、模型与隐私、设置、收件箱均以真实 API 为准；未连接或加载中时如实展示连接/加载/错误态，不伪造成功。
- `src/screens/*.test.tsx` 用于校验 raft 界面在真实接线后的结构、关键文案与「未连接不展示演示数据」的行为。
- `shots/` 中的截图来自同一套 Raft UI 的 1440×900 桌面视口，可用于 README 与设计走查。

## 对齐 raft 规范的要点

- **外壳**：黄色 `layer-frame` 贴纸顶栏上使用 `WebTopBar*`（来自 `@botiverse/raft-ui/wip`）；左侧 `AppRail` 参照 Raft Chat 目的地映射为牍枢的 8 个业务入口；收件箱/任务/项目/成员/隐私按 Raft「Tasks / Activity / Members / Artifacts 无 Sidebar」规则只保留 Rail。
- **Sidebar**：对话侧栏照参考图 2，无 Header：已保存、草稿、已置顶（可拖放空态）、频道、私信；选中项自动获得 yellow sticker。记忆与设置侧栏使用 `SidebarHeader`。
- **卡片与面板**：所有详情面板用 `Panel` 系列（`edge="attached"`），主页面用 `edge="inset"`；任务列表用 `TaskListRoot/TaskSection/TaskCard*`。
- **按钮层级**：每屏仅一个粉色 `primary`；其余为 `outline`/`ghost`/`danger-outline`；黄色框架上的按钮用 `variant="on-frame"`。
- **状态不只靠颜色**：Badge / ToneBadge 带文字，`TaskCardStatus` 带 `aria-label`，未读同时有方形提示点与文字。
- **后果说明**：删除记忆、撤销权限、关闭任务、恢复备份等对话框均以 `helperText(...)` 写入 `DialogDescription` / `BannerDescription`，说明后果、受众与恢复方式。
- **正文不入日志**：隐私页把「记录正文与模型输出」「匿名错误上报」锁定为关闭，只允许路由元数据与 7 天调试日志。
- **不变量落到界面**：L3 永不出本地、云端按次授权与最小化证据、仅 task_input 单篇快照、任务关闭自动撤权、撤权三项即时回执、删除台账重放先于成员访问恢复、原件不可变（新版本 + 哈希）。