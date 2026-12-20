# P0 需求追踪台账

用途：把 PRD（`docs/基于 Cognee 的桌面端个人智能体 PRD.md`）中每个 P0 编号链接到实现步骤与验收证据，作为 `plans/dushu-plan-01.md` 的单一追踪基线。发布时凡状态不为 `verified` 的 P0 行都视为未完成；P1/P2 行必须在优先级列标明，且不得被当作发布阻断项。

- 台账版本：`trace-2026-12-18`
- 状态取值：`pending`（未开始）/ `in-progress`（实现中）/ `implemented`（代码完成、证据未录）/ `verified`（证据已录且通过）
- 证据列中的路径为计划路径；实际证据必须落在 `artifacts/verification/` 下并回溯到该测试（生成物不入库，可用 `scripts/verify.ps1` 重新生成）。

## 用户故事

| 需求ID | 优先级 | 实现步骤 | 验收证据 | 状态 |
|---|---|---|---|---|
| US-01 | P0 | 02, 04 | 干净 VM 安装+首次初始化记录 `artifacts/verification/release/clean-vm*` | pending |
| US-02 | P0 | 05, 06 | `core/tests/integration/test_citations.py`（逐 claim 精确原文切片/偏移/哈希校验与拒绝；证据 `artifacts/verification/RetrievalContinuityE2E/retrieval-integration.log`、`artifacts/verification/step-06/quality.json`） | verified |
| US-03 | P0 | 06 | `core/tests/integration/test_project_continuation.py`（仅持久化目标/决定/未决/进展/下一步，无状态拒绝且不推断；证据 `artifacts/verification/RetrievalContinuityE2E/retrieval-integration.log`） | verified |
| US-04 | P0 | 03, 08 | `core/tests/security/test_permission_matrix.py`：完整角色模板矩阵、具体 read/write/delete/share、仅 UUID 解析、share 边界、编辑基础哈希冲突不覆盖/另存副本；`artifacts/verification/LanCollaborationE2E/results.json` | verified |
| US-05 | P0 | 09, 13 | `core/tests/unit/test_delegation_parser.py` 6 项通过（执行人/类型/文章/清单/截止/约束解析、歧义不静默补全、联网与原文修改权限解析）；`docs/p0-closure-status.md`、`artifacts/verification/TaskRecoveryE2E/results.json` | verified |
| US-06 | P0 | 09, 10 | `core/tests/integration/test_review_workflow.py`（分析生成发现项、逐项 accept/reject/return、高严重度必填项关闭规则、复核记录；`artifacts/verification/step-10a/focused-pytest.log`）；`prototype/src/screens/04-task-review.test.tsx` 与 `artifacts/verification/DelegationVerticalSlice/results.json`（实时复核界面分组、证据对照、逐项决策与关闭规则） | verified |
| US-07 | P0 | 10 | `core/tests/integration/test_accepted_version.py`（显式采纳生成新版本、base-hash 过期拒绝、TaskAdoption 与来源任务/执行人关联；`artifacts/verification/step-10a/focused-pytest.log`）；`prototype/src/screens/04-task-review.test.tsx`（base-hash 采纳表单、确认勾选、未显式采纳禁止关闭；`artifacts/verification/DelegationVerticalSlice/results.json`） | verified |
| US-08 | P0 | 08, 09 | `core/tests/security/test_revoked_session.py`：撤权回执分列新访问/活动任务/缓存、下一请求拒绝、旧会话与配对设备失效、旧缓存证据不可读、审计无正文；任务草稿/确认/执行/消息/通知/暂停由 `core/tests/integration/test_task_idempotency.py`、`test_message_delivery.py`、`test_revocation_pauses_worker.py` 与 `prototype/src/screens/tasks-workflow.test.tsx` 验证；`artifacts/verification/LanCollaborationE2E/results.json`、`artifacts/verification/TaskRecoveryE2E/results.json` | verified |
| US-09 | P0 | 11 | `core/tests/integration/test_memory_correction.py`、`test_encrypted_export.py`、`test_delete_stages.py`、`test_delete_restart.py` 与 `prototype/src/screens/05-memory.tsx` + `05-memory.test.tsx`（来源纠错保留历史、Owner 加密导出、分阶段删除回执与安全重试、恢复前重放删除账本；`artifacts/verification/DeleteRestorePoc/results.json` 4/4 通过） | verified |
| US-10 | P1 | — | 首版不实现（REV-006） | not in P0 |

## 原生桌面与安装（ENV）

| 需求ID | 优先级 | 实现步骤 | 验收证据 | 状态 |
|---|---|---|---|---|
| ENV-001 | P0 | 02, 12 | `scripts/test-install.ps1 -Suite Release` 本机 29/29 通过（含同包覆盖安装/升级保留数据、升级后重启核心就绪、卸载保留数据；`artifacts/verification/InstallRelease/result.json`），`-Suite RuntimePoc` 本机通过；三台干净 VM 记录待建 | pending |
| ENV-002 | P0 | 02, 12 | 安装包 42.97 MB、安装后 115.29 MB、私有运行时 85.41 MB（`artifacts/verification/InstallRuntimePoc/result.json`、`prototype/src-tauri/resources/runtime/runtime-manifest.json`），低于 500 MB 目标 | verified |
| ENV-003 | P0 | 02a, 02b | `lifecycle` 12 项 + `core` 23 项 + `prototype/src-tauri` 8 项；`verify.ps1 -Suite DesktopLifecycle` 4/4 通过（`artifacts/verification/DesktopLifecycle/results.json`）；干净 VM 证据待补 | in-progress |
| ENV-004 | P0 | 02a, 08, 13 | `core/tests/test_health.py`（拒绝非回环绑定、401 门禁）、`core/app/lan.py`、`core/tests/integration/test_lan_auth.py`、`core/tests/security/test_no_management_exposure.py`；`artifacts/verification/LanCollaborationE2E/results.json` ok=true；`docs/p0-closure-status.md` | verified |
| ENV-005 | P0 | 04 | `core/tests/integration/test_onboarding.py` + `core/tests/test_onboarding_e2e.py`（证据 `artifacts/verification/OnboardingE2E/onboarding-e2e.log`、`onboarding-unit-integration.log`）：首次初始化、目录/磁盘/兼容性/存储自检、账号创建与同机切换；真实干净 VM 安装留待发布矩阵 | verified |
| ENV-006 | P0 | 02, 12 | 本机安装/原地重装升级/卸载保留数据与升级后标记文件保留通过：`test-install.ps1 -Suite Release` 29/29（`artifacts/verification/InstallRelease/result.json`）；三台干净 VM 矩阵待补 | in-progress |
| ENV-007 | P0 | 12, 13 | `core/app/update.py` + `core/tests/integration/test_update.py` + `core/tests/integration/test_update_api.py`（Ed25519 签名校验、版本 pin、隔离迁移副本演练、更新前加密备份、失败后应用+存储整体回滚、回滚后权限/任务/索引/删除台账一致、HTTP verify/apply 与 Settings 更新 UI）；`artifacts/verification/BackupRestoreUpdate/results.json`、`docs/p0-closure-status.md`、`artifacts/verification/TaskRecoveryE2E/results.json` | verified |

## 账号、成员与访问（COL）

| 需求ID | 优先级 | 实现步骤 | 验收证据 | 状态 |
|---|---|---|---|---|
| COL-001 | P0 | 03, 04 | `core/tests/unit/test_auth.py`：owner bootstrap、独立成员凭证、PBKDF2、会话摘要存储、过期/撤销/版本失效；`artifacts/verification/SecurityBoundary/results.json` | verified |
| COL-002 | P0 | 04, 08 | `core/tests/integration/test_onboarding.py`、`core/tests/test_onboarding_e2e.py`、`core/tests/integration/test_lan_auth.py`、`core/tests/integration/test_invitations.py`、`core/tests/integration/test_submission_inbox.py`：同机独立账号切换、成员私有空间/提交箱隔离、两客户端 LAN 配对与主机离线明确不可用；`artifacts/verification/LanCollaborationE2E/results.json` | verified |
| COL-003 | P0 | 08 | `core/tests/integration/test_lan_auth.py`：默认关闭、所有者显式开启、自签 TLS HTTPS、配对设备凭证认证与撤销即时失效、主机离线不伪造成功；`artifacts/verification/LanCollaborationE2E/results.json` | verified |
| COL-004 | P0 | 08 | `core/tests/integration/test_invitations.py`：可撤销/过期/一次性成员邀请与设备配对、独立凭证、成员停用与所有者安全设置；`artifacts/verification/LanCollaborationE2E/results.json` | verified |
| COL-005 | P0 | 03, 08 | `core/tests/unit/test_permissions.py` + `core/tests/integration/test_cognee_acl.py`：角色模板矩阵、仅 UUID 解析、私有拒绝、共享 ID、真实 Cognee ACL；`artifacts/verification/SecurityBoundary/results.json` | verified |
| COL-006 | P0 | 03 | `core/tests/security/test_no_default_user.py` + `core/tests/test_cognee_adapter.py`：默认用户无回落、真实后端拒绝 None 用户、静态扫描无 `get_default_user(` 调用（证据 `artifacts/verification/SecurityBoundary/security-no-default-user-encryption.log`、`artifacts/verification/SecurityBoundary/security-adapter-unit.log`） | verified |
| COL-007 | P0 | 03, 09 | `core/tests/test_cognee_adapter.py`、`core/tests/integration/test_cognee_acl.py` 覆盖 AI 身份 `parent_user_id` 与仅显式 read/write；`core/tests/integration/test_revocation_pauses_worker.py` 验证 AI 队列 claim、on_behalf_of 身份、缺读权限自动 paused/acl_missing 与撤权后停止处理；`artifacts/verification/TaskRecoveryE2E/results.json` | verified |
| COL-008 | P0 | 08, 09 | `core/tests/integration/test_revocation.py`、`core/tests/integration/test_cognee_acl.py`、`core/tests/security/test_revoked_session.py` 覆盖应用与 Cognee ACL 撤销、权限版本递增、旧会话/配对设备失效、检索缓存清理与新访问拒绝；`core/tests/integration/test_revocation_pauses_worker.py` 验证撤权/停用成员在事务内暂停活动任务与 AI 队列，回执分列 `active_tasks_paused`；`artifacts/verification/LanCollaborationE2E/results.json`、`artifacts/verification/TaskRecoveryE2E/results.json` | verified |

## 资料导入与知识库（KN）

| 需求ID | 优先级 | 实现步骤 | 验收证据 | 状态 |
|---|---|---|---|---|
| KN-001 | P0 | 05 | `core/tests/integration/test_import_formats.py`（证据 `artifacts/verification/ImportRestartE2E/import-integration.log`）：TXT/Markdown/PDF/DOCX/手动笔记、坏文件/加密 PDF/超大文件/敏感凭据拒绝、确定性切片 | verified |
| KN-002 | P0 | 05 | `core/tests/unit/test_document_identity.py`（证据 `artifacts/verification/ImportRestartE2E/import-unit.log`）：稳定来源 ID、内容哈希、同数据集重复不新增文档、原件不可变、元数据不存正文 | verified |
| KN-003 | P0 | 05 | `tests/fixtures/manifest.json` + `core/tests/unit/test_job_retry.py`（证据 `artifacts/verification/ImportRestartE2E/import-unit.log`）：五阶段持久化、未完成不标记 ready | verified |
| KN-004 | P0 | 05 | `core/tests/unit/test_job_retry.py`（证据 `artifacts/verification/ImportRestartE2E/import-unit.log`）：有界重试、终态错误不可重试、取消幂等、每数据集串行、重启恢复 | verified |
| KN-005 | P0 | 05, 06 | `core/tests/integration/test_source_mapping.py`（证据 `artifacts/verification/ImportRestartE2E/import-integration.log`）覆盖 document/chunk 偏移、页码、版本保留与原件校验；`core/tests/integration/test_citations.py` 与 `core/tests/integration/test_degraded_retrieval.py` 覆盖回答引用逐 claim 回填、原文哈希校验与 adapter evidence 回填（证据 `artifacts/verification/RetrievalContinuityE2E/results.json`、`step-06/quality.json`；无在线 Cognee 图适配器时显式降级为原文检索） | verified |
| KN-006 | P0 | 05, 08 | `core/tests/integration/test_concurrent_update.py`（证据 `artifacts/verification/ImportRestartE2E/import-integration.log`）：同 base hash 并发提交仅一个成功、过期哈希拒绝、旧版本原件保留 | verified |
| KN-007 | P0 | 05 | `verify.ps1 -Suite ImportRestartE2E`（证据 `artifacts/verification/ImportRestartE2E/results.json` 4/4 通过：E2E、unit、integration、UI） | verified |

## 对话、检索与接续（CHAT）

| 需求ID | 优先级 | 实现步骤 | 验收证据 | 状态 |
|---|---|---|---|---|
| CHAT-001 | P0 | 06 | `core/tests/unit/test_retrieval_router.py`：显式 project/dataset/session-mode scope、空范围与跨项目/越权拒绝、六路由与降级证据 `artifacts/verification/RetrievalContinuityE2E/retrieval-unit.log` | verified |
| CHAT-002 | P0 | 06 | `core/tests/integration/test_citations.py`：claim 精确引用、`no reliable evidence found` 拒绝、AnswerRecord 仅存 query_hash、质量集 citation support 1.0（证据 `artifacts/verification/RetrievalContinuityE2E/retrieval-integration.log`、`step-06/quality.json`） | verified |
| CHAT-003 | P0 | 06 | `core/tests/unit/test_context_budget.py` + `tests/unit/test_retrieval_router.py`：去重、相邻块合并、排序、current/superseded/disputed 保留与 token 预算硬上限（证据 `artifacts/verification/RetrievalContinuityE2E/retrieval-unit.log`） | verified |
| CHAT-004 | P0 | 06, 07 | `core/tests/integration/test_project_continuation.py`：继续上次工作只读持久化 goals/decisions/open items/progress/next action，superseded 保留但不作为当前指导，无状态拒绝且不推断（证据 `artifacts/verification/RetrievalContinuityE2E/retrieval-integration.log`） | verified |
| CHAT-005 | P0 | 06, 07 | `core/tests/integration/test_conflict_facts.py`：同 fact_key 同文本去重、无 supersedes 的不同文本标记 disputed 并保留当前条目、显式 supersedes 保留 superseded 历史、reindex 不覆盖或删除；冲突分类标签准确率 12/12（`artifacts/verification/MemoryModesE2E/accuracy.json`）；证据 `artifacts/verification/MemoryModesE2E/memory-integration.log` | verified |
| CHAT-006 | P0 | 06 | `core/tests/integration/test_degraded_retrieval.py`：图适配器缺失/召回异常/活动导入任务显式降级为原文检索，ready 文档仍可检索（证据 `artifacts/verification/RetrievalContinuityE2E/retrieval-integration.log`） | verified |
| CHAT-007 | P0 | 06, 07 | `core/tests/integration/test_citations.py`：useful/wrong/stale upsert、仅提问用户可评、不改变答案与排序、AnswerRecord/审计仅元数据（证据 `artifacts/verification/RetrievalContinuityE2E/retrieval-integration.log`） | verified |

## 任务与消息（TASK）

| 需求ID | 优先级 | 实现步骤 | 验收证据 | 状态 |
|---|---|---|---|---|
| TASK-001 | P0 | 09 | `core/tests/unit/test_delegation_parser.py`：执行人、类型、文章、清单、截止时间、约束、结果去向、联网/原文修改权限解析与歧义不静默补全；`artifacts/verification/TaskRecoveryE2E/results.json` | verified |
| TASK-002 | P0 | 09 | `core/tests/unit/test_delegation_parser.py` + `core/tests/integration/test_task_idempotency.py`：同名成员/多文章/多类型/冲突权限生成歧义草稿且确认被拒，不创建任务；`artifacts/verification/TaskRecoveryE2E/results.json` | verified |
| TASK-003 | P0 | 09 | `core/tests/integration/test_task_idempotency.py` + `prototype/src/screens/tasks-workflow.test.tsx`：确认卡展示解析字段、明确授权后创建任务、未确认不落库、快照接口明确延后 Step 10；`artifacts/verification/TaskRecoveryE2E/results.json` | verified |
| TASK-004 | P0 | 09 | `core/tests/integration/test_message_delivery.py`：关闭并重开存储后任务/消息/通知仍在且定时扫描不重复；`artifacts/verification/TaskRecoveryE2E/results.json` | verified |
| TASK-005 | P0 | 09 | `core/tests/integration/test_message_delivery.py`：消息/事件/通知 outbox 幂等、去重、按发送者排除、已读幂等；`artifacts/verification/TaskRecoveryE2E/results.json` | verified |
| TASK-006 | P0 | 09 | `core/tests/integration/test_revocation_pauses_worker.py`：AI 持久队列 claim、on_behalf_of 授权、无读权限暂停、撤权后拒绝继续处理；`artifacts/verification/TaskRecoveryE2E/results.json` | verified |
| TASK-007 | P0 | 09 | `core/tests/integration/test_task_idempotency.py` + `test_message_delivery.py` + `prototype/src/screens/tasks-workflow.test.tsx`：进度/提醒/提交结果绑定现有任务、重复不重复提交，消息按任务线程持久化；`artifacts/verification/TaskRecoveryE2E/results.json` | verified |
| TASK-008 | P0 | 09 | `core/tests/integration/test_message_delivery.py`：24 小时截止、首次逾期、退回后提醒、重启补扫至多一次；`verify.ps1 -Suite TaskRecoveryE2E` 3/3 通过；`artifacts/verification/TaskRecoveryE2E/results.json` | verified |
| TASK-009 | P0 | 09 | `core/tests/integration/test_task_idempotency.py`：完整 API 垂直切片（草稿→确认→开始→请求/补充资料→提交→待复核→复核通过）；提交不等于完成、禁止自审、终态不可重开；`artifacts/verification/TaskRecoveryE2E/results.json` | verified |
| TASK-010 | P1 | — | 首版不实现（外部通知渠道） | not in P0 |

## 文章核对与复核（REV）

| 需求ID | 优先级 | 实现步骤 | 验收证据 | 状态 |
|---|---|---|---|---|
| REV-001 | P0 | 10 | `core/tests/integration/test_review_workflow.py`：逐项 accept/reject/return、复核记录与高严重度必填项关闭规则；`artifacts/verification/step-10a/focused-pytest.log`；`DelegationVerticalSlice/results.json` | verified |
| REV-002 | P0 | 09, 10 | `core/tests/integration/test_review_workflow.py`：findings 强制包含 location/excerpt/category/severity/explanation/suggestion/evidence_ids/verification_status，空证据与未知证据的 verified/conflicted 被拒；`artifacts/verification/step-10a/focused-pytest.log` | verified |
| REV-003 | P0 | 10 | `core/tests/security/test_original_protection.py`：未采纳/直接修改/过期基础哈希均不改变原文，关闭后快照撤权并清理副本；`artifacts/verification/step-10a/focused-pytest.log`；`artifacts/verification/DelegationVerticalSlice/results.json` | verified |
| REV-004 | P0 | 10 | `core/tests/integration/test_accepted_version.py`：显式采纳需快照 base-hash 与当前文档哈希一致，生成新版本并关联 accepted findings/任务/执行人；`artifacts/verification/step-10a/focused-pytest.log`；`artifacts/verification/DelegationVerticalSlice/results.json` | verified |
| REV-005 | P0 | 10 | `core/tests/integration/test_review_workflow.py` + `core/tests/security/test_review_injection.py`：verified/unverified/conflicted 分组标记、未核验与确认错误区分；`artifacts/verification/step-10a/focused-pytest.log`；`prototype/src/screens/04-task-review.test.tsx` | verified |
| REV-006 | P1 | — | 首版不实现（联网事实核验） | not in P0 |
| REV-007 | P0 | 10, 11 | `core/tests/integration/test_accepted_version.py` + `core/tests/security/test_original_protection.py`：分析/未采纳不写 MemoryEntry，仅显式采纳写 task_review_adoption 记忆；`artifacts/verification/step-10a/focused-pytest.log`（Step 11 继续覆盖纠错/删除） | verified |

## 会话与记忆（MEM）

| 需求ID | 优先级 | 实现步骤 | 验收证据 | 状态 |
|---|---|---|---|---|
| MEM-001 | P0 | 07 | `core/tests/unit/test_memory_consent.py`（同意/撤回版本递增、撤回取消排队学习任务、敏感凭据拒绝）；证据 `artifacts/verification/MemoryModesE2E/memory-unit.log` | verified |
| MEM-002 | P0 | 07 | `core/tests/unit/test_session_ttl.py`（临时模式不写、标准问答 72 小时过期清理消息）；证据 `artifacts/verification/MemoryModesE2E/memory-unit.log` | verified |
| MEM-003 | P0 | 07 | `core/tests/integration/test_learning_mode.py`（学习任务重启不重复、撤回同意阻止产出、HTTP 模式/同意/预览流程）；证据 `artifacts/verification/MemoryModesE2E/memory-integration.log` | verified |
| MEM-004 | P0 | 07 | `core/tests/integration/test_conflict_facts.py`（显式保存实际内容与目标预览、确认写入并链接来源、取消不写、冲突历史保留）；证据 `artifacts/verification/MemoryModesE2E/memory-integration.log`、`core/scripts/evaluate_memory.py` | verified |
| MEM-005 | P0 | 11 | `core/tests/integration/test_memory_correction.py`（来源事实纠错生成新版本/纠错笔记、重建派生块、旧事实保留并标记 superseded、纠错来源记录、非当前/未变更/越权拒绝、审计不含正文；`artifacts/verification/step-11a/focused-pytest.log`；记忆中心纠错表单与来源记录见 `artifacts/verification/DeleteRestorePoc/results.json`） | verified |
| MEM-006 | P0 | 11 | `core/tests/integration/test_encrypted_export.py`（Owner 专属加密导出、原件字节/记忆/来源映射/配置清单、scrypt 独立密钥与 AES-GCM 认证、错误口令与篡改失败关闭、下载/校验 HTTP 路由；`artifacts/verification/step-11a/focused-pytest.log`；记忆中心加密导出表单与清单见 `artifacts/verification/DeleteRestorePoc/results.json`） | verified |
| MEM-007 | P0 | 11, 12 | `core/tests/integration/test_delete_restart.py`（阶段中断后新实例从持久化阶段恢复、适配器失败安全重试、备份快照恢复后重放删除账本移除复活文档/文件/派生记忆并撤销成员会话与提升权限版本；`artifacts/verification/step-11b/focused-pytest.log`；记忆中心阶段回执/重试/恢复重放界面见 `artifacts/verification/DeleteRestorePoc/results.json`；隔离恢复与删除账本重放/对账/原子激活见 `artifacts/verification/step-12b/focused-pytest.log`；受管备份轮换见 `artifacts/verification/step-12d/focused-pytest.log`） | verified |

## 模型、隐私与安全（SEC）

| 需求ID | 优先级 | 实现步骤 | 验收证据 | 状态 |
|---|---|---|---|---|
| SEC-001 | P0 | 04 | `core/tests/unit/test_model_policy.py`：L1/L2/L3 路由策略、L3 硬拒绝、L2 逐次授权、最小证据载荷、模型组件下载状态/续传/取消（证据 `artifacts/verification/OnboardingE2E/onboarding-unit-integration.log`） | verified |
| SEC-002 | P0 | 04 | `core/tests/security/test_egress.py`：出站策略与逐次同意、L3/混入 L3 拒绝、元数据-only 出站审计（证据 `artifacts/verification/OnboardingE2E/onboarding-security.log`） | verified |
| SEC-003 | P0 | 03 | `core/tests/security/test_encryption.py`：元数据列 AES-256-GCM、DPAPI 密钥文件、Cognee 文件信封加密、缓存/日志/数据目录明文扫描；字段级加密限制已记录（证据 `artifacts/verification/SecurityBoundary/security-no-default-user-encryption.log`、`artifacts/verification/SecurityBoundary/core-full-pytest.log`） | verified |
| SEC-004 | P0 | 03, 08, 12, 13 | `core/app/connector_policy.py`：默认仅 upload；本地目录白名单仅所有者可配置、必须为已存在绝对路径且防根目录/相对路径；URL/HTTP/SQLite/PostgreSQL/MySQL/Cypher 强制禁用且手工改写策略文件也回 false；原始 Cypher 一律拒绝；`DocumentService.import_document` 强制策略检查；`core/tests/security/test_connector_restrictions.py` 4 项通过，`core/tests/security/test_no_management_exposure.py` 通过；`artifacts/verification/LanCollaborationE2E/results.json` | verified |
| SEC-005 | P0 | 05, 10 | `core/tests/security/test_review_injection.py`：文章内提示注入仅作为不可信数据标记，不执行指令/不改任务与原文/不写入审计正文；`artifacts/verification/step-10a/focused-pytest.log`；`artifacts/verification/DelegationVerticalSlice/results.json` | verified |
| SEC-006 | P0 | 04 | `core/tests/security/test_log_redaction.py`：网关日志白名单脱敏、查询/回答/文档正文不落日志，Cognee 遥测固定关闭（证据 `artifacts/verification/OnboardingE2E/onboarding-security.log`） | verified |
| SEC-007 | P0 | 03 | `core/tests/security/test_encryption.py` + `core/tests/test_cognee_config.py` + `docs/cognee-config-snapshot.json`：OS 保护密钥、Cognee 文件加密密钥不落明文、配置快照；`artifacts/verification/SecurityBoundary/results.json` | verified |
| SEC-008 | P0 | 11, 12 | `core/tests/security/test_delete_ledger_minimality.py`（删除账本严格仅 5 列 id/content_hash/deleted_at/status/stages，账本与审计详情不含标题/文件名/正文/文档/数据集/项目/用户 ID/路径；非 Owner 禁止查询/重试/重放恢复；`artifacts/verification/step-11b/focused-pytest.log`、`artifacts/verification/DeleteRestorePoc/results.json`） | verified |

## 非功能与界面（NF）

| 需求ID | 优先级 | 实现步骤 | 验收证据 | 状态 |
|---|---|---|---|---|
| NF-PERF | P0 | 02, 05, 06, 09, 12 | `verify.ps1 -Suite Performance` 通过（`artifacts/verification/Performance/results.json` ok=true，2 passed in 225.87s；`cold-start.json` 20 次冷启动 P95 8.24s <=10s；`capacity.json` 100 文档/100,000 块单用户检索 P95 1.05s <=3s、5 成员并发含后台排队导入 P95 4.58s <=5s、标准会话写入 P95 0.02s <=0.5s，`ok=true`） | verified |
| NF-RELIABILITY | P0 | 02, 09, 12 | 浸泡自动化已落地并完成 30 秒烟测（6 轮循环、6 次导入/查询/任务、12 条消息、2 次真实存储重启，SQLite integrity ok，重复消息/通知 0，重启前后计数一致，`artifacts/verification/step-12e/soak-smoke/soak-result.json`）；真实 24 小时运行证据待补 | in-progress |
| NF-RECOVERY | P0 | 12, 13 | 隔离恢复实测 `rpo_seconds`/`rto_seconds`（阈值 ≤24h/≤2h）、50 题恢复回归指标下降 ≤2pp、删除内容零复活与删除阶段受管备份轮换：`core/app/restore.py`、`core/app/deletion.py`、`core/tests/integration/test_restore.py`、`test_delete_stages.py`、`core/scripts/evaluate_restore.py`、`a`artifacts/verification/A44/restore-regression.json`（passed=true，RPO 0.262s，RTO 1.046s，删除复活 false）；`artifacts/verification/BackupRestoreUpdate/results.json` | verified |
| NF-ACCESSIBILITY | P0 | 04–12 | `prototype/src/accessibility.test.ts` 4 项静态键盘/非颜色状态语义回归通过（原始可点击容器扫描、role=button 键盘属性、状态文本标签、原生/raft 交互原语）；`verify.ps1 -Suite Release` 的 `accessibility-semantics` 4/4 通过（`artifacts/verification/Release/results.json`）；UI 全量 58 tests、build、lint 通过；人工键盘/状态语义与干净 VM 走查待补 | in-progress |

## 维护规则

1. 任何 P0 行只能在证据文件存在、命令退出 0、且记录实测值之后从 `implemented` 改为 `verified`。
2. P1/P2 行只登记，不参与发布判定；若提前实现，必须同时更新 PRD 与计划。
3. 新增需求编号必须先更新 PRD，再更新本台账，最后才动代码。


## 开发计划 P0 收口批次（2026-12-20，以 docs/开发计划.md 为准）

| 编号 | 优先级 | 验收证据 | 状态 |
|---|---|---|---|
| A11 | P0 | core/app/model_components.py、core/tests/integration/test_model_components_api.py、prototype/src/pages/PrivacyPage.tsx（目录/下载/取消/进度/体积/可用状态） | verified |
| A17 | P0 | `tests/eval/questions_v1.json`（100 文档/50 会话/300 题，分类 80/60/60/30/30/40）、`core/scripts/evaluate.py`（报告含 data_version/model_version）、`artifacts/verification/A17/knowledge-eval.json`（passed=true，Recall@10=1.0，多跳=1.0，引用支持=1.0，无依据论断=0.0，正确拒答=0.95） | verified |
| A35 | P0 | core/app/desktop_notifications.py、core/tests/integration/test_desktop_notifications.py、prototype/src/shell/Shell.tsx（持久化待投递与确认回执，重启不重复） | verified |
| A43 | P0 | core/app/backup_maintenance.py、core/app/backup.py、core/tests/integration/test_backup_schedule.py、prototype/src/pages/SettingsPage.tsx（自动日/周调度、低写入窗口暂停新任务/消息/确认、失败告警） | verified |
| A44 | P0 | `tests/eval/restore_regression_50.json`、`core/scripts/evaluate_restore.py`、`artifacts/verification/A44/restore-regression.json`（50 题核心指标下降 0.0，删除复活 false，RPO 0.262s，RTO 1.046s） | verified |
| A45 | P0 | core/app/update.py、core/tests/integration/test_update_api.py、core/tests/integration/test_update.py、prototype/src/pages/SettingsPage.tsx（签名/版本锁、无效签名不可安装、迁移失败整体回滚、权限/任务/索引/删除台账一致） | verified |
| A51 | P0 | docs/用户手册.md、docs/p0-closure-status.md；本机安装套件 29/29；三台干净 VM 按用户 2026-12-20 决定暂缓（不伪造通过） | in-progress（干净 VM 已跳过） |


