# P0 收口状态记录（2026-12-20）

依据：`docs/开发计划.md` 与用户 2026-12-20 收口指令。`plans/dushu-plan-01.md` 不作为本轮范围依据。

## 范围与完成情况

| 编号 | 内容 | 状态 | 证据 |
|---|---|---|---|
| SEC-004 | 连接器/文件限制专项：默认仅上传导入；本地目录白名单仅所有者可配置；URL/HTTP/数据库/原始 Cypher 永久禁用；原文导入强制经过策略校验 | 已验证（代码与聚焦测试） | `core/app/connector_policy.py`、`core/tests/security/test_connector_restrictions.py`（4 项通过） |
| A11 | 模型组件目录、真实默认组件、下载/取消/进度/可用状态 API 与隐私页组件管理 UI | 已验证（聚焦测试 + 前端构建/测试） | `core/app/model_components.py`、`core/tests/integration/test_model_components_api.py`、`prototype/src/pages/PrivacyPage.tsx` |
| A35 | 桌面通知持久化待投递与确认回执，重启不重复补发 | 已验证（聚焦测试 + 前端测试） | `core/app/desktop_notifications.py`、`core/tests/integration/test_desktop_notifications.py`、`prototype/src/shell/Shell.tsx` |
| A43 | 自动备份日/周调度、低写入维护窗口暂停新任务/消息/确认、失败告警 | 已验证（聚焦测试 + 前端测试） | `core/app/backup_maintenance.py`、`core/app/backup.py`、`core/tests/integration/test_backup_schedule.py`、`prototype/src/pages/SettingsPage.tsx` |
| A44 | 隔离恢复后 50 题冻结回归指标下降 ≤2 个百分点、删除内容零复活、RPO/RTO 阈值 | 已验证（真实运行 `passed=true`） | `tests/eval/restore_regression_50.json`、`core/scripts/evaluate_restore.py`、`artifacts/verification/A44/restore-regression.json`（回归前后 Recall@10=1.0、多跳=1.0、引用支持=1.0、拒答=1.0，删除复活=false，RPO 0.262s，RTO 1.046s） |
| A45 | 签名与版本锁校验 API/UI、无效签名不可安装、迁移失败程序+存储整体回滚、回滚后权限/任务/索引/删除台账一致 | 已验证（聚焦测试 + 前端构建/测试） | `core/app/update.py`、`core/tests/integration/test_update_api.py`、`core/tests/integration/test_update.py`（7 项通过）、`prototype/src/pages/SettingsPage.tsx` |
| A17 | 验收集 ≥100 篇文档、50 段会话、300 题分类数量符合 PRD；评测报告包含数据与模型版本 | 已验证（`passed=true`） | `tests/eval/questions_v1.json`（100 文档 / 50 会话 / 300 题，分类 80/60/60/30/30/40）、`core/scripts/evaluate.py`、`artifacts/verification/A17/knowledge-eval.json`（Recall@10=1.0、多跳=1.0、引用支持=1.0、无依据论断=0.0、拒答=0.95，耗时 225.2s） |
| A51 | 用户文档（权限、隐私、备份恢复、签名更新、卸载保留数据） | 已完成（三台干净 VM 按用户决定暂缓） | `docs/用户手册.md`；本机安装套件 29/29（`artifacts/verification/InstallRelease/result.json`） |
| 台账滞后 | US-05、ENV-004、SEC-004 从滞后状态更新为有证据的 verified | 已完成 | `docs/p0-traceability.md` |
| NF-RELIABILITY | 24 小时浸泡 | 运行中（PID 40488，2026-12-20 13:35 重启，新一次性数据目录；未满 24 小时前不判定通过） | `artifacts/verification/Soak24h/`、`artifacts/verification/step-13/soak24h-restart.out.log` |

## 目录变更说明

- 用户删除旧 `prototype/` 后，前端收口改动的目标目录为 `prototype/`。前端 API 封装、组件下载/取消、桌面通知轮询、自动备份调度、离线更新校验/安装 UI 与 `traceability.test.ts` 已重新应用到 `prototype/` 并重新执行 build/lint/test 验证。
- 删除导致 `prototype/vite.config.ts` 缺少 TypeScript 核心模块覆盖率范围配置，已恢复为仅统计 `src/lib/api.ts`、`src/lib/live.ts`、`src/lib/router.tsx`、`src/lib/desktop.ts` 并启用 80% 门槛；当前 15 个测试文件、59 项测试全部通过，覆盖率 Stmts 96.27% / Branch 81.34% / Funcs 96% / Lines 97.92%。

## 显式跳过/未关闭项

- 三台干净 Windows 11 x64 虚拟机发布矩阵：按用户 2026-12-20 指令暂时跳过，不伪造通过结论；`US-01`、`ENV-001`、`ENV-003`、`ENV-006` 保持非 verified 并记录阻塞原因。
- NF-RELIABILITY：必须等待完整 24 小时浸泡写出 `soak-result.json` 后才能更新为 verified。
- NF-ACCESSIBILITY：人工键盘与状态走查仍待补；自动化静态检查与 UI 全量测试已通过。