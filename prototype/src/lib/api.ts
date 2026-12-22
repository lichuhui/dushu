/**
 * Typed API client for the local Dushu core service.
 *
 * Every request carries the per-launch bearer token obtained from the Tauri host (or the
 * Vite dev environment for browser-only development). The business session token is kept
 * per window so switching accounts on the same device replaces it instead of stacking them.
 */

export type StorageMode = 'local' | 'cloud_allowed'
export type DataClass = 'L1' | 'L2' | 'L3'

export interface CoreConnection {
  baseUrl: string
  launchToken: string
}

export interface CheckResult {
  name: string
  ok: boolean
  /** The core may report structured details (e.g. disk_space reports free/required bytes). */
  detail?: string | number | boolean | Record<string, unknown> | null
  message?: string | null
}

export interface CompatibilityReport {
  ok: boolean
  checks: CheckResult[]
}

export interface SelfTestResult {
  ok?: boolean
  usable?: boolean
  duration_ms?: number
  message?: string | null
  components?: ModelComponentSummary[]
}

export interface ModelComponentState {
  status?: string
  usable?: boolean
  bytes_downloaded?: number
  error?: string | null
  error_category?: string | null
}

export interface ModelComponentSummary {
  component_id: string
  display_name: string
  role: string
  filename: string
  size_bytes: number
  sha256: string
  source_url: string
  state: ModelComponentState
}

export interface ConnectorDescriptor {
  id: string
  label: string
  enabled: boolean
  default: boolean
}

export interface ConnectorPolicyStatus {
  upload_import_enabled: boolean
  local_directory_allowlist: string[]
  arbitrary_url_enabled: boolean
  database_connections_enabled: boolean
  raw_cypher_enabled: boolean
  allowed_import_sources: string[]
  disabled_connectors: string[]
  connectors?: ConnectorDescriptor[]
}

export interface BackupSnapshotSummary {
  id: string
  kind: string
  status: string
  created_at: string
  archive_sha256?: string | null
  byte_size?: number
  error_category?: string | null
}

export interface BackupScheduleStatus {
  enabled: boolean
  paused: boolean
  daily_time_utc: string
  weekly_day: number
  maintenance?: { active?: boolean; reason?: string | null; backup_id?: string | null } | null
  latest_daily: BackupSnapshotSummary | null
  latest_weekly: BackupSnapshotSummary | null
  latest_failure: BackupSnapshotSummary | null
  alert: string | null
}

export interface UpdateConfigStatus {
  owner_user_id: string
  signature_configured: boolean
  pins_configured: boolean
  pinned_versions: Record<string, string> | null
  update_format: string
  requires_offline_signature: boolean
}

export interface UpdateVerificationResult {
  verified: boolean
  version: string
  release_id: string
  pinned_versions: Record<string, string>
  target_revision?: string | null
  files: string[]
}

export interface UpdateApplyResult {
  applied: boolean
  verified: boolean
  version: string
  release_id: string
  backup_id: string
  previous_app_dir: string
  target_revision?: string | null
  rehearsal?: Record<string, unknown>
}

export interface OnboardingStatus {
  initialized: boolean
  owner_display_name?: string
  storage_mode?: StorageMode
  cloud_route_enabled?: boolean
  l1_cloud_authorized?: boolean
  cloud_provider?: string
  cloud_model?: string
  cloud_auth_method?: string
  local_model_ready?: boolean
  directories?: Record<string, string>
  compatibility?: CompatibilityReport
  model_self_test?: SelfTestResult
}

export interface InitializePayload {
  owner_email: string
  owner_password: string
  display_name: string
  storage_mode: StorageMode
  backup_dir?: string
  model_dir?: string
  log_dir?: string
  cloud_provider?: string
  cloud_model?: string
  cloud_auth_method?: string
  cloud_api_key?: string
  cloud_login_account?: string
  cloud_login_password?: string
}

export interface InitializeResult extends OnboardingStatus {
  initialized: boolean
  owner_id: string
  owner_display_name: string
  storage_mode: StorageMode
  cloud_route_enabled: boolean
  cloud_provider?: string
  cloud_model?: string
  local_model_ready: boolean
  directories: Record<string, string>
  storage_self_test: SelfTestResult & { ok: boolean }
  model_self_test: SelfTestResult & { usable: boolean }
  compatibility: CompatibilityReport
}

export interface SessionUser {
  id: string
  email: string
  display_name: string
  kind: string
  is_owner: boolean
}

export interface SessionResponse {
  session_token: string
  expires_at: string
  user: SessionUser
}

export interface PrivacyEvent {
  action: string
  outcome: string
  detail: Record<string, unknown>
  created_at: string | null
}

export interface PrivacySummary {
  storage_mode: StorageMode
  cloud_route_enabled: boolean
  l1_cloud_authorized: boolean
  cloud_provider: string
  cloud_model: string
  cloud_auth_method: string
  cloud_login_account: string
  cloud_credential_configured: boolean
  local_model_ready: boolean
  local_model_usable: boolean
  data_dir: string
  backup_dir: string
  model_dir: string
  log_dir: string
  dataset_count: number
  components: ModelComponentSummary[]
  recent_events: PrivacyEvent[]
}

export interface PrivacySettingsPatch {
  storage_mode?: StorageMode
  cloud_route_enabled?: boolean
  l1_cloud_authorized?: boolean
  cloud_provider?: string
  cloud_model?: string
  cloud_auth_method?: string
  cloud_api_key?: string
  cloud_login_account?: string
  cloud_login_password?: string
  clear_cloud_credentials?: boolean
}

export interface DatasetSummary {
  id: string
  display_name: string
  is_private: boolean
  is_inbox?: boolean
  data_class: DataClass
}

export interface ProjectSummary {
  id: string
  name: string
  datasets: DatasetSummary[]
}

export interface ProjectsResponse {
  projects: ProjectSummary[]
}

export interface DocumentSummary {
  id: string
  source_id: string
  dataset_id: string
  owner_user_id: string
  title: string
  original_filename: string
  media_type: string
  data_class: DataClass
  current_version: number
  current_hash: string
  status: string
  created_at: string | null
  updated_at: string | null
}

export interface ChunkMapping {
  id: string
  document_id: string
  version_id: string
  version: number
  chunk_index: number
  start_offset: number
  end_offset: number
  page_start: number | null
  page_end: number | null
  text_hash: string
  cognee_data_id: string | null
  source_id: string
  title: string
  dataset_id: string
  relative_path: string
  content_hash: string
  media_type: string
}

export interface DocumentVersionSummary {
  id: string
  document_id: string
  version: number
  content_hash: string
  original_filename: string
  media_type: string
  data_class: DataClass
  relative_path: string
  byte_size: number
  created_by: string
  created_at: string | null
  chunks: ChunkMapping[]
}

export interface DocumentDetail extends DocumentSummary {
  versions: DocumentVersionSummary[]
}

export type ImportStage =
  | 'queued'
  | 'parsing'
  | 'graph_building'
  | 'vectorizing'
  | 'ready'
  | 'failed'
  | 'cancelled'

export interface JobStageEntry {
  stage: string
  status: string
  at?: string
  error_category?: string | null
}

export interface ImportJob {
  id: string
  document_id: string
  version_id: string
  dataset_id: string
  stage: ImportStage
  error_category: string | null
  error_message: string | null
  retryable: boolean
  attempts: number
  max_attempts: number
  cognee_data_id: string | null
  stages: JobStageEntry[]
  created_at: string | null
  updated_at: string | null
  started_at: string | null
  finished_at: string | null
}

export interface ImportSubmission {
  document: DocumentSummary
  version: DocumentVersionSummary
  job: ImportJob
  duplicate: boolean
}

export type SessionMode = 'fast' | 'standard' | 'deep' | 'temporal' | 'broad'
export type RetrievalRoute = 'lexical' | 'chunk' | 'hybrid' | 'graph' | 'temporal' | 'broad'
export type AnswerFeedbackRating = 'useful' | 'wrong' | 'stale'
export type ContinuityKind = 'goal' | 'decision' | 'open_item' | 'progress' | 'next_action'
export type ContinuityStatus = 'current' | 'superseded' | 'disputed'

export interface AnswerCitation {
  citation_id: string
  chunk_id: string
  source_id: string
  document_id: string
  dataset_id: string
  title: string
  original_filename: string | null
  media_type: string | null
  data_class: DataClass | null
  version: number
  chunk_index: number
  start_offset: number
  end_offset: number
  page_start: number | null
  page_end: number | null
  text_hash: string
  content_hash: string
  source_time: string | null
  status: string
  location: string
  quote: string
}

export interface AnswerClaim {
  claim_id: string
  text: string
  quote: string
  citation_ids: string[]
  citations: AnswerCitation[]
  supported: boolean
}

export interface AnswerScope {
  project_id: string
  dataset_ids: string[]
  session_mode: SessionMode
}

export interface AnswerResult {
  answer_id: string
  query_hash: string
  scope: AnswerScope
  route: RetrievalRoute
  degraded: boolean
  degraded_reason: string | null
  degraded_label: string | null
  refused: boolean
  refusal: string | null
  text: string
  claims: AnswerClaim[]
  citations: AnswerCitation[]
  evidence_count: number
  evidence_ids: string[]
  context_tokens: number
  context_budget_tokens: number
  context_dropped_ids: string[]
}

export interface AnswerFeedbackResult {
  answer_id: string
  rating: AnswerFeedbackRating
  recorded: boolean
  mutated_answer: boolean
  mutated_ranking: boolean
}

export interface ContinuityItem {
  id: string
  project_id: string
  dataset_id: string | null
  kind: ContinuityKind
  text: string
  status: ContinuityStatus
  source_document_id: string | null
  source_chunk_id: string | null
  superseded_by_id: string | null
  created_by: string
  created_at: string | null
  updated_at: string | null
}

export interface ContinuityState {
  project_id: string
  dataset_id: string | null
  goal: ContinuityItem | null
  decisions: ContinuityItem[]
  open_items: ContinuityItem[]
  recent_progress: ContinuityItem[]
  next_action: ContinuityItem | null
  has_state: boolean
  has_current_state: boolean
  last_updated: string | null
  items: ContinuityItem[]
}

export interface ContinuationSource {
  chunk_id: string
  document_id: string
  title: string
  version: number
  start_offset: number
  end_offset: number
  page_start: number | null
  page_end: number | null
  content_hash: string
}

export interface ContinuationResult {
  project_id: string
  dataset_id: string | null
  refused: boolean
  refusal: string | null
  text: string
  state: ContinuityState
  sources: ContinuationSource[]
}

export type MemoryMode = 'temporary' | 'standard' | 'learning'
export type MemoryEntryStatus = 'current' | 'superseded' | 'disputed'
export type MemoryEntryKind = 'decision' | 'preference' | 'event' | 'task' | 'fact'

export interface MemoryModeInfo {
  mode: MemoryMode
  scope_label: string
}

export interface MemorySettings {
  user_id: string
  learning_consent: boolean
  consent_version: number
  granted_at: string | null
  updated_at: string | null
  modes?: MemoryModeInfo[]
  standard_ttl_hours?: number
  cancelled_jobs?: string[]
}

export interface MemorySession {
  id: string
  user_id: string
  project_id: string
  dataset_id: string
  mode: MemoryMode
  status: string
  scope_label: string
  message_count: number
  created_at: string | null
  expires_at: string | null
  ended_at: string | null
  updated_at: string | null
}

export interface MemoryMessage {
  id: string
  role: string
  content: string
  citation_ids: string[]
  created_at: string | null
}

export interface MemorySessionDetail extends MemorySession {
  messages: MemoryMessage[]
}

export interface MemoryExchangeResult {
  session_id: string
  mode: MemoryMode
  persisted: boolean
  reason: string | null
  message_count: number
}

export interface LearningJob {
  id: string
  memory_session_id: string
  user_id: string
  project_id: string
  dataset_id: string
  status: string
  consent_version: number
  attempts: number
  max_attempts: number
  error_category: string | null
  output_memory_ids: string[]
  created_at: string | null
  updated_at: string | null
  started_at: string | null
  finished_at: string | null
}

export interface MemoryEntry {
  id: string
  user_id: string
  project_id: string
  project_name?: string | null
  dataset_id: string
  dataset_name?: string | null
  kind: MemoryEntryKind | string
  text: string
  status: MemoryEntryStatus
  fact_key: string | null
  supersedes_id: string | null
  superseded_by_id: string | null
  conflict_with_ids: string[]
  origin: string
  source_document_id: string | null
  source_chunk_id: string | null
  source_version: number | null
  source_learning_job_id: string | null
  confirmed_by: string | null
  created_at: string | null
  updated_at: string | null
}

export interface MemoryConflict {
  fact_key: string
  project_id: string
  entries: MemoryEntry[]
  statuses: { current: number; superseded: number; disputed: number }
  has_dispute: boolean
}

export interface MemoryDestination {
  project_id: string
  project_name: string
  dataset_id: string
  dataset_name: string
  is_private: boolean
}

export interface MemorySavePreview {
  preview_id: string
  status: string
  kind: MemoryEntryKind | string
  text: string
  fact_key: string | null
  destination: MemoryDestination
  source_chunk_id: string | null
  source_version: number | null
  source_document_id?: string | null
  existing_entries: { id: string; text: string; status: string }[]
  expires_at: string | null
  created_at: string | null
  decided_at: string | null
  entry_id: string | null
}

export interface MemoryConfirmResult {
  entry: MemoryEntry
  document_id: string | null
  duplicate: boolean
  conflict_detected: boolean
  superseded_ids?: string[]
  classification?: string
}

export interface MemoryFeedbackState {
  answer_id: string
  rating: AnswerFeedbackRating | string
  route: string
  dataset_id: string
  created_at: string | null
}

export interface MemoryOverview {
  settings: MemorySettings
  sessions: MemorySession[]
  entries: MemoryEntry[]
  conflicts: MemoryConflict[]
  learning_jobs: LearningJob[]
  feedback: MemoryFeedbackState[]
  counts: {
    sessions: number
    entries: number
    conflicts: number
    learning_jobs: number
    feedback: number
  }
}

export interface MemoryCorrection {
  id: string
  project_id: string
  dataset_id: string
  previous_entry_id: string
  corrected_entry_id: string
  corrected_by_user_id: string
  reason: string | null
  source_document_id: string | null
  source_version: number | null
  created_at: string
}

export interface MemoryCorrectionResult {
  entry: MemoryEntry
  previous_entry: MemoryEntry
  correction: MemoryCorrection
  document_id: string
  version: number
  chunk_id: string
  rebuilt: boolean
}

export interface EncryptedExportArchive {
  id: string
  export_id: string
  project_id: string
  requested_by_user_id: string
  filename: string
  relative_path: string
  format_version: string
  algorithm: string
  kdf: string
  content_sha256: string
  archive_sha256: string
  byte_size: number
  manifest_counts: Record<string, number>
  created_at: string
}

export interface EncryptedExportVerifyResult {
  export_id: string
  valid: boolean
  format: string
  content_sha256: string
  manifest: {
    format_version?: string
    counts?: Record<string, number>
    includes?: string[]
  }
  verified_counts: Record<string, number>
}

export interface DeletionStageReceipt {
  stage: string
  status: string
  attempts: number
  error_category: string | null
  result: Record<string, unknown>
}

export interface DeletionReceipt {
  id: string
  receipt_id: string
  content_hash: string
  deleted_at: string
  status: string
  stages: DeletionStageReceipt[]
  logical_deletion_complete: boolean
  physical_erasure_complete: boolean
}

export interface RestoreReplayResult {
  replayed_receipts: number
  removed_documents: number
  removed_versions: number
  removed_chunks: number
  removed_files: number
  removed_memory_entries: number
  revoked_sessions: number
  invalidated_datasets: number
  invalidated_users: number
  members_access_ready: boolean
}

const ACTION_BY_CODE: Record<string, string> = {
  model_unavailable: '本地模型尚未就绪。请先在「模型与隐私」检查模型组件状态，或继续使用非 AI 管理功能。',
  consent_required: '此操作需要逐次授权。请确认本次 L2 云端使用范围后再重试。',
  cloud_route_denied: '云端路由被拒绝：L3 高敏资料永不离开本机；如需云端处理 L1，请由空间所有者启用云端路由并单独授权。',
  insufficient_disk: '磁盘空间不足。请清理空间或更改数据、模型、备份目录后重试。',
  self_test_failed: '自检未通过。请查看未通过的检查项，修复后重新运行。',
  model_download_failed: '模型组件下载失败。请检查下载地址与网络连接，已下载进度会保留并支持续传。',
  download_cancelled: '下载已取消，已下载进度会保留，可稍后续传。',
  invalid_credentials: '邮箱或密码不正确，请重新输入。',
  session_invalid: '当前会话已失效，请重新登录本机账号。',
  unauthorized: '未携带有效的启动凭证，请从桌面应用重新打开。',
  forbidden: '当前账号无权执行此操作，请切换到空间所有者账号。',
  conflict: '该操作与当前状态冲突，请刷新后重试。',
  validation_error: '填写内容不符合要求，请检查后重试。',
  secret_detected: '文件中检测到密码、私钥、令牌或恢复码等敏感凭据，已拒绝导入。请移除后重试。',
  unsupported_format: '仅支持 TXT、Markdown、PDF、DOCX 与手动笔记；文件为空、损坏、加密或格式不符时会被拒绝。',
  document_too_large: '单个文档不能超过 20 MB，请拆分或压缩后重试。',
  stale_base_hash: '所基于的版本已过期：资料已被其他更新修改，请刷新后基于最新版本重新提交。',
  source_integrity_failed: '原件校验失败，可能已被篡改或损坏；为避免错误引用已拒绝读取。',
  job_terminal: '该导入任务因格式、权限或来源校验失败而终止，不能重试；请修正文件后重新导入。',
  core_unavailable: '尚未连接本地核心服务。请从桌面应用启动，或先启动本地核心服务后重试。',
  network_error: '无法连接本地核心服务，请确认服务仍在运行后重试。',
}

export function actionForError(code: string, message?: string): string {
  return ACTION_BY_CODE[code] ?? message ?? '操作未完成，请稍后重试。'
}

export interface RoleTemplateSummary {
  name: string
  permissions: string[]
  can_read: boolean
  can_write: boolean
  can_delete: boolean
  can_share: boolean
}

export interface MemberDatasetScope {
  dataset_id: string
  dataset_name: string
  project_name: string | null
  is_private: boolean
  is_inbox: boolean
  source: 'inbox' | 'private' | 'grant' | string
  permissions: string[]
}

export interface MemberSummary {
  id: string
  email: string
  display_name: string
  kind: string
  is_owner: boolean
  disabled: boolean
  permission_version: number
  parent_user_id?: string | null
  datasets: MemberDatasetScope[]
  devices: PairedDeviceSummary[]
  presence: string
  online?: boolean
  private_space_ready?: boolean
  inbox_ready?: boolean
  scope?: { note: string; permissions: string[] }
}

export interface MembersResponse {
  members: MemberSummary[]
  role_templates: RoleTemplateSummary[]
  permission_types: string[]
}

export interface InvitationSummary {
  id: string
  kind: string
  email: string
  display_name: string
  role_template: string | null
  dataset_id: string | null
  status: string
  created_by: string
  created_at: string
  expires_at: string
  used_by: string | null
  used_at: string | null
  revoked_at: string | null
  invite_code?: string
}

export interface PairedDeviceSummary {
  id: string
  user_id: string
  invitation_id: string | null
  device_name: string
  status: string
  created_at: string
  last_seen_at: string
  expires_at: string | null
  revoked_at: string | null
}

export interface RevocationReceipt {
  revoked?: boolean
  disabled?: boolean
  dataset_id?: string
  dataset_name?: string
  target_user_id?: string
  user_id?: string
  removed_permissions?: string[]
  new_access_blocked: boolean
  active_tasks_paused: number
  cache_cleared: number
  sessions_revoked: number
  devices_revoked?: number
  permission_version?: number
  dataset_acl_version?: number
  status: Record<string, string>
  occurred_at?: string
}

export interface LanPresence {
  available: boolean
  state: string
  host_online?: boolean
  message?: string
  error_kind?: string
}

export interface LanStatus {
  enabled: boolean
  bind_host: string
  port: number
  default_enabled: boolean
  state: string
  server_running: boolean
  base_url?: string
  presence: LanPresence
}

export class DushuApiError extends Error {
  readonly code: string
  readonly status: number
  readonly action: string

  constructor(code: string, message?: string, status = 0) {
    super(message || ACTION_BY_CODE[code] || '操作未完成')
    this.name = 'DushuApiError'
    this.code = code
    this.status = status
    this.action = actionForError(code, message)
  }
}

export interface KeyValueStorage {
  getItem(key: string): string | null
  setItem(key: string, value: string): void
  removeItem(key: string): void
}

export const SESSION_STORAGE_KEY = 'dushu.session'
export const SESSION_USER_STORAGE_KEY = 'dushu.session.user'
/** Fired on window when the core rejects the stored session (revoked, expired or invalidated). */
export const DUSHU_SESSION_INVALID_EVENT = 'dushu:session-invalid'

class MemoryStorage implements KeyValueStorage {
  private values = new Map<string, string>()

  getItem(key: string): string | null {
    return this.values.get(key) ?? null
  }

  setItem(key: string, value: string): void {
    this.values.set(key, value)
  }

  removeItem(key: string): void {
    this.values.delete(key)
  }
}

function defaultStorage(): KeyValueStorage {
  if (typeof window !== 'undefined') {
    try {
      if (window.sessionStorage) return window.sessionStorage
    } catch {
      /* private mode / restricted webview: fall back to memory */
    }
  }
  return new MemoryStorage()
}

async function invokeTauri<T>(command: string): Promise<T | null> {
  if (typeof window === 'undefined') return null
  const internals = (window as Window & {
    __TAURI_INTERNALS__?: { invoke?: (cmd: string) => Promise<unknown> }
  }).__TAURI_INTERNALS__
  if (!internals?.invoke) return null
  try {
    return (await internals.invoke(command)) as T
  } catch {
    return null
  }
}

interface HostConnection {
  base_url?: string
  token?: string
}

const sleep = (ms: number) => new Promise<void>((resolve) => setTimeout(resolve, ms))

export async function resolveCoreConnection(): Promise<CoreConnection | null> {
  if (typeof window !== 'undefined') {
    const injected = (window as Window & { __DUSHU_CORE__?: Partial<CoreConnection> }).__DUSHU_CORE__
    if (injected?.baseUrl && injected.launchToken) {
      return { baseUrl: injected.baseUrl, launchToken: injected.launchToken }
    }
  }
  // The desktop shell starts its sidecar on a worker thread so the window can paint
  // immediately. While the host truthfully reports "starting", keep the first-use
  // gate and workspace in their connecting state instead of caching a disconnected null.
  const deadline = Date.now() + 25_000
  for (;;) {
    const fromHost = await invokeTauri<HostConnection | null>('core_connection')
    if (fromHost?.base_url && fromHost.token) {
      return { baseUrl: fromHost.base_url, launchToken: fromHost.token }
    }
    const status = await invokeTauri<{ state?: string } | null>('core_status')
    if (!status) break
    if (status.state !== 'starting') break
    if (Date.now() >= deadline) break
    await sleep(150)
  }
  const envUrl = import.meta.env.VITE_DUSHU_CORE_URL as string | undefined
  const envToken = import.meta.env.VITE_DUSHU_LAUNCH_TOKEN as string | undefined
  if (envUrl && envToken) {
    return { baseUrl: envUrl, launchToken: envToken }
  }
  return null
}

export interface ClientOptions {
  baseUrl: string
  launchToken: string
  fetchImpl?: typeof fetch
  storage?: KeyValueStorage
}

export type TaskStatus =
  | 'queued'
  | 'in_progress'
  | 'waiting_material'
  | 'pending_review'
  | 'returned'
  | 'paused'
  | 'completed'
  | 'rejected'
  | 'canceled'

export interface TaskUserBrief {
  id: string
  display_name: string
  email: string
  kind: string
}

export interface TaskAmbiguity {
  field: string
  reason?: string
  question?: string
  candidates?: Array<{ id?: string; name?: string; email?: string }>
}

export interface TaskDraftParsed {
  title?: string
  task_type?: string
  assignee_user_id?: string | null
  assignee_display_name?: string | null
  article_title?: string | null
  article_document_id?: string | null
  deadline_at?: string | null
  constraints?: string[]
  checklist?: Array<{ id?: string; text: string; done?: boolean }>
  result_destination?: string | null
  network_permission?: boolean
  original_edit_permission?: boolean
  [key: string]: unknown
}

export interface TaskDraft {
  id: string
  project_id: string
  status: string
  parsed: TaskDraftParsed
  ambiguities: TaskAmbiguity[]
  needs_clarification: boolean
  task_created: boolean
  task_id: string | null
  requires_confirmation: boolean
  explicit_authorization_required: boolean
  created_at: string | null
  idempotent_replay?: boolean
}

export interface TaskChecklistItem {
  id?: string
  text: string
  done?: boolean
}

export interface TaskSummary {
  id: string
  project_id: string
  project_name?: string | null
  dataset_id: string
  dataset_name?: string | null
  task_input_dataset_id: string | null
  title: string
  task_type: string
  article_document_id: string | null
  creator_user_id: string
  creator: TaskUserBrief | null
  assignee_user_id: string
  assignee: TaskUserBrief | null
  on_behalf_of_user_id: string | null
  on_behalf_of: TaskUserBrief | null
  constraints: string[]
  checklist: TaskChecklistItem[]
  deadline_at: string | null
  overdue: boolean
  result_destination: string | null
  result_dataset_id: string | null
  network_permission: boolean
  original_edit_permission: boolean
  snapshot_required: boolean
  status: TaskStatus
  version: number
  paused_reason: string | null
  submitted_at: string | null
  reviewed_by: string | null
  reviewed_at: string | null
  review_decision: string | null
  review_note: string | null
  result_summary: string | null
  completed_at: string | null
  canceled_at: string | null
  created_at: string | null
  updated_at: string | null
}

export interface TaskMessage {
  id: string
  task_id: string
  sender_user_id: string
  kind: string
  content: string
  attachments: unknown[]
  idempotency_key: string
  created_at: string | null
}

export interface TaskNotification {
  id: string
  task_id: string | null
  kind: string
  dedup_key: string
  title: string
  body: string
  created_at: string | null
  read_at: string | null
}

export interface TaskActionResult {
  task: TaskSummary
  event_id?: string
  action?: string
  idempotent_replay?: boolean
  command?: string
  resolved_action?: string
  created_event?: boolean
  already_submitted?: boolean
  progress?: {
    status: string
    checklist: TaskChecklistItem[]
    overdue: boolean
  }
  [key: string]: unknown
}

export interface TaskConfirmResult extends TaskActionResult {
  draft: TaskDraft
  explicitly_authorized: boolean
  snapshot_deferred_to_step10: boolean
  snapshot_interface: string
}

export type ReviewSeverity = 'high' | 'medium' | 'low'

export type FindingVerificationStatus = 'verified' | 'unverified' | 'conflicted'

export type FindingDecision = 'pending' | 'accepted' | 'rejected' | 'returned'

export type ReviewGroupKey = 'high' | 'medium' | 'low' | 'unverified'

export interface TaskSnapshotSource {
  role: 'article' | 'reference' | string
  source_document_id: string
  title: string
  version_number: number
  content_hash: string
  snapshot_document_id: string
  snapshot_version_id: string
}

export interface TaskSnapshotReference {
  source_document_id: string
  title: string
  version_number: number
  content_hash: string
  snapshot_document_id: string
  snapshot_version_id: string
}

export interface TaskSnapshot {
  id: string
  task_id: string
  project_id: string
  dataset_id: string
  dataset_display_name: string | null
  article_document_id: string
  article_title: string
  article_version_number: number
  article_content_hash: string
  article_snapshot_document_id: string
  article_snapshot_version_id: string
  reference_document_ids: string[]
  references: TaskSnapshotReference[]
  sources: TaskSnapshotSource[]
  retention_policy: string
  created_by_user_id: string
  created_at: string | null
  revoked_at: string | null
  purged_at: string | null
  acl: {
    assignee_user_id: string | null
    grant_id: string | null
    permissions: string[]
    active: boolean
  }
  idempotent_replay?: boolean
}

export interface ReviewFinding {
  id: string
  task_id: string
  location: string
  excerpt: string
  category: string
  severity: ReviewSeverity
  explanation: string
  suggestion: string | null
  evidence_ids: string[]
  verification_status: FindingVerificationStatus
  required: boolean
  decision: FindingDecision
  decision_note: string | null
  decided_by_user_id: string | null
  decided_at: string | null
  created_at: string | null
  group: ReviewGroupKey
}

export interface TaskAdoption {
  id: string
  task_id: string
  document_id: string
  base_hash: string
  new_version_id: string
  new_version_number: number
  new_hash: string
  accepted_finding_ids: string[]
  actor_user_id: string
  assignee_user_id: string
  note: string | null
  created_at: string | null
}

export interface ReviewClosure {
  finding_count: number
  required_count: number
  required_pending: number
  returned_count: number
  accepted_count: number
  accepted_finding_ids: string[]
  unresolved_required_ids: string[]
  closure_ready: boolean
  adoption: TaskAdoption | null
}

export interface TaskReviewPayload {
  task_id: string
  task_status: TaskStatus
  snapshot: TaskSnapshot | null
  findings: ReviewFinding[]
  groups: Record<ReviewGroupKey, ReviewFinding[]>
  closure: ReviewClosure
  sources: TaskSnapshotSource[]
  created?: number
  idempotent_replay?: boolean
}

export interface TaskAdoptionResult {
  adoption: TaskAdoption
  document: Record<string, unknown>
  version: Record<string, unknown>
  job: Record<string, unknown>
  memory_entry_id: string
  accepted_finding_ids: string[]
  original_version_preserved: boolean
}

export type TaskActionName =
  | 'start'
  | 'progress'
  | 'request_material'
  | 'supplement'
  | 'resume'
  | 'submit'
  | 'review_accept'
  | 'review_return'
  | 'review_reject'
  | 'cancel'
  | 'pause'
  | 'unpause'
  | 'remind'

export class DushuApiClient {
  private readonly baseUrl: string
  private readonly launchToken: string
  private readonly fetchImpl: typeof fetch
  private readonly storage: KeyValueStorage

  constructor(options: ClientOptions) {
    this.baseUrl = options.baseUrl.replace(/\/+$/, '')
    this.launchToken = options.launchToken
    this.fetchImpl = options.fetchImpl ?? ((...args) => fetch(...args))
    this.storage = options.storage ?? defaultStorage()
  }

  get sessionToken(): string | null {
    return this.storage.getItem(SESSION_STORAGE_KEY)
  }

  get sessionUser(): SessionUser | null {
    const raw = this.storage.getItem(SESSION_USER_STORAGE_KEY)
    if (!raw) return null
    try {
      return JSON.parse(raw) as SessionUser
    } catch {
      return null
    }
  }

  setSession(session: SessionResponse): void {
    this.storage.setItem(SESSION_STORAGE_KEY, session.session_token)
    this.storage.setItem(SESSION_USER_STORAGE_KEY, JSON.stringify(session.user))
  }

  setSessionToken(token: string): void {
    this.storage.setItem(SESSION_STORAGE_KEY, token)
  }

  clearSessionToken(): void {
    this.storage.removeItem(SESSION_STORAGE_KEY)
    this.storage.removeItem(SESSION_USER_STORAGE_KEY)
  }

  private async request<T>(
    path: string,
    init: { method?: string; body?: unknown; form?: FormData; session?: 'header' | 'none' } = {},
  ): Promise<T> {
    const headers: Record<string, string> = {
      Authorization: `Bearer ${this.launchToken}`,
    }
    if (init.body !== undefined) headers['Content-Type'] = 'application/json'
    if (init.session === 'header' && this.sessionToken) {
      headers['X-Dushu-Session'] = this.sessionToken
    }
    let response: Response
    try {
      response = await this.fetchImpl(`${this.baseUrl}${path}`, {
        method: init.method ?? 'GET',
        headers,
        body: init.form ?? (init.body === undefined ? undefined : JSON.stringify(init.body)),
      })
    } catch {
      throw new DushuApiError('network_error')
    }
    let payload: unknown = null
    try {
      payload = await response.json()
    } catch {
      payload = null
    }
    if (!response.ok) {
      const envelope = payload as { error?: { code?: string; message?: string } } | null
      const code = envelope?.error?.code ?? `http_${response.status}`
      if (code === 'session_invalid') {
        // 会话被撤销、过期或因权限变更失效：清掉本窗口残留的会话并通知外壳回到登录页。
        this.clearSessionToken()
        if (typeof window !== 'undefined') {
          window.dispatchEvent(new Event(DUSHU_SESSION_INVALID_EVENT))
        }
      }
      throw new DushuApiError(code, envelope?.error?.message, response.status)
    }
    return payload as T
  }

  getOnboardingStatus(): Promise<OnboardingStatus> {
    return this.request<OnboardingStatus>('/onboarding/status')
  }

  initialize(payload: InitializePayload): Promise<InitializeResult> {
    return this.request<InitializeResult>('/onboarding/initialize', {
      method: 'POST',
      body: payload,
    })
  }

  async login(email: string, password: string): Promise<SessionResponse> {
    const session = await this.request<SessionResponse>('/account/login', {
      method: 'POST',
      body: { email, password },
    })
    this.setSession(session)
    return session
  }

  async logout(): Promise<boolean> {
    const token = this.sessionToken
    if (!token) return false
    try {
      const result = await this.request<{ revoked: boolean }>('/account/logout', {
        method: 'POST',
        body: { session_token: token },
      })
      return result.revoked
    } finally {
      this.clearSessionToken()
    }
  }

  async switchAccount(email: string, password: string): Promise<SessionResponse> {
    const previous = this.sessionToken
    try {
      const session = await this.request<SessionResponse>('/account/switch', {
        method: 'POST',
        body: { previous_token: previous, email, password },
      })
      this.setSession(session)
      return session
    } catch (error) {
      // The core revokes the previous session before authenticating; never keep a dead token.
      this.clearSessionToken()
      throw error
    }
  }

  createMember(payload: {
    email: string
    password: string
    display_name: string
  }): Promise<{ id: string; email: string; display_name: string; kind: string }> {
    return this.request('/account/members', {
      method: 'POST',
      body: { session_token: this.sessionToken ?? '', ...payload },
    })
  }

  getPrivacySummary(): Promise<PrivacySummary> {
    return this.request<PrivacySummary>('/privacy/summary', { session: 'header' })
  }

  updatePrivacySettings(patch: PrivacySettingsPatch): Promise<PrivacySummary> {
    return this.request<PrivacySummary>('/privacy/settings', {
      method: 'PATCH',
      session: 'header',
      body: { session_token: this.sessionToken ?? '', ...patch },
    })
  }

  setBackupDir(backupDir: string): Promise<PrivacySummary> {
    return this.request<PrivacySummary>('/storage/backup-dir', {
      method: 'PATCH',
      session: 'header',
      body: { session_token: this.sessionToken ?? '', backup_dir: backupDir },
    })
  }

  getConnectorPolicy(): Promise<ConnectorPolicyStatus> {
    return this.request<ConnectorPolicyStatus>('/connectors/policy', { session: 'header' })
  }

  updateConnectorPolicy(localDirectoryAllowlist: string[]): Promise<ConnectorPolicyStatus> {
    return this.request<ConnectorPolicyStatus>('/connectors/policy', {
      method: 'PATCH',
      session: 'header',
      body: {
        session_token: this.sessionToken ?? '',
        local_directory_allowlist: localDirectoryAllowlist,
      },
    })
  }

  listModelComponents(): Promise<{
    components: ModelComponentSummary[]
    local_model_usable?: boolean
  }> {
    return this.request('/models/components', { session: 'header' })
  }

  downloadModelComponent(componentId: string): Promise<{ component_id: string }> {
    return this.request(`/models/components/${componentId}/download`, {
      method: 'POST',
      body: { session_token: this.sessionToken ?? '' },
    })
  }

  cancelModelComponent(componentId: string): Promise<{
    cancelled: boolean
    component: ModelComponentSummary
  }> {
    return this.request(`/models/components/${componentId}/cancel`, {
      method: 'POST',
      body: { session_token: this.sessionToken ?? '' },
    })
  }

  getBackupSchedule(): Promise<BackupScheduleStatus> {
    return this.request<BackupScheduleStatus>('/backups/schedule', { session: 'header' })
  }

  updateBackupSchedule(patch: {
    enabled?: boolean
    paused?: boolean
    daily_time_utc?: string
    weekly_day?: number
  }): Promise<BackupScheduleStatus> {
    return this.request<BackupScheduleStatus>('/backups/schedule', {
      method: 'PATCH',
      session: 'header',
      body: { session_token: this.sessionToken ?? '', ...patch },
    })
  }

  runBackupSchedule(): Promise<Record<string, unknown>> {
    return this.request('/backups/schedule/run', {
      method: 'POST',
      body: { session_token: this.sessionToken ?? '' },
    })
  }

  listDesktopNotifications(limit = 20): Promise<{ notifications: TaskNotification[] }> {
    return this.request<{ notifications: TaskNotification[] }>(
      `/notifications/desktop?limit=${limit}`,
      { session: 'header' },
    )
  }

  acknowledgeDesktopNotification(notificationId: string): Promise<Record<string, unknown>> {
    return this.request(`/notifications/desktop/${notificationId}/ack`, {
      method: 'POST',
      body: { session_token: this.sessionToken ?? '' },
    })
  }

  getUpdateConfig(): Promise<UpdateConfigStatus> {
    return this.request<UpdateConfigStatus>('/updates/config', { session: 'header' })
  }

  verifyUpdate(bundleDir: string): Promise<UpdateVerificationResult> {
    return this.request<UpdateVerificationResult>('/updates/verify', {
      method: 'POST',
      body: { session_token: this.sessionToken ?? '', bundle_dir: bundleDir },
    })
  }

  applyUpdate(bundleDir: string, activeAppDir: string): Promise<UpdateApplyResult> {
    return this.request<UpdateApplyResult>('/updates/apply', {
      method: 'POST',
      body: {
        session_token: this.sessionToken ?? '',
        bundle_dir: bundleDir,
        active_app_dir: activeAppDir,
      },
    })
  }

  listProjects(): Promise<ProjectsResponse> {
    return this.request<ProjectsResponse>('/projects', { session: 'header' })
  }

  createProject(name: string): Promise<{ id: string; name: string }> {
    return this.request('/projects', {
      method: 'POST',
      body: { session_token: this.sessionToken ?? '', name },
    })
  }

  createDataset(
    projectId: string,
    displayName: string,
    isPrivate = true,
  ): Promise<{ id: string; project_id: string; display_name: string; is_private: boolean }> {
    return this.request(`/projects/${projectId}/datasets`, {
      method: 'POST',
      body: {
        session_token: this.sessionToken ?? '',
        display_name: displayName,
        is_private: isPrivate,
      },
    })
  }

  listDocuments(datasetId: string): Promise<{ documents: DocumentSummary[] }> {
    return this.request(`/datasets/${datasetId}/documents`, { session: 'header' })
  }

  getDocument(documentId: string): Promise<DocumentDetail> {
    return this.request(`/documents/${documentId}`, { session: 'header' })
  }

  listJobs(datasetId: string): Promise<{ jobs: ImportJob[] }> {
    return this.request(`/datasets/${datasetId}/jobs`, { session: 'header' })
  }

  uploadDocument(
    datasetId: string,
    file: File,
    options: { dataClass?: DataClass; title?: string } = {},
  ): Promise<ImportSubmission> {
    const form = new FormData()
    form.set('session_token', this.sessionToken ?? '')
    form.set('file', file)
    if (options.dataClass) form.set('data_class', options.dataClass)
    if (options.title) form.set('title', options.title)
    return this.request(`/datasets/${datasetId}/documents/import`, { method: 'POST', form })
  }

  createNote(
    datasetId: string,
    title: string,
    text: string,
    dataClass: DataClass = 'L2',
  ): Promise<ImportSubmission> {
    return this.request(`/datasets/${datasetId}/notes`, {
      method: 'POST',
      body: {
        session_token: this.sessionToken ?? '',
        title,
        text,
        data_class: dataClass,
      },
    })
  }

  uploadDocumentVersion(
    documentId: string,
    file: File,
    baseHash: string,
    options: { dataClass?: DataClass; title?: string } = {},
  ): Promise<ImportSubmission> {
    const form = new FormData()
    form.set('session_token', this.sessionToken ?? '')
    form.set('base_hash', baseHash)
    form.set('file', file)
    if (options.dataClass) form.set('data_class', options.dataClass)
    if (options.title) form.set('title', options.title)
    return this.request(`/documents/${documentId}/versions`, { method: 'POST', form })
  }

  retryJob(jobId: string): Promise<ImportJob> {
    return this.request(`/jobs/${jobId}/retry`, {
      method: 'POST',
      body: { session_token: this.sessionToken ?? '' },
    })
  }

  cancelJob(jobId: string): Promise<ImportJob> {
    return this.request(`/jobs/${jobId}/cancel`, {
      method: 'POST',
      body: { session_token: this.sessionToken ?? '' },
    })
  }

  resolveChunk(chunkId: string): Promise<ChunkMapping> {
    return this.request(`/chunks/${chunkId}`, { session: 'header' })
  }

  getChunkSource(chunkId: string): Promise<{ text: string }> {
    return this.request(`/chunks/${chunkId}/source`, { session: 'header' })
  }

  answer(payload: {
    projectId: string
    datasetId: string
    query: string
    sessionMode?: SessionMode
    contextTokens?: number
    memorySessionId?: string
  }): Promise<AnswerResult> {
    return this.request<AnswerResult>('/chat/answer', {
      method: 'POST',
      body: {
        session_token: this.sessionToken ?? '',
        project_id: payload.projectId,
        dataset_ids: [payload.datasetId],
        query: payload.query,
        session_mode: payload.sessionMode ?? 'standard',
        ...(payload.contextTokens ? { context_tokens: payload.contextTokens } : {}),
        ...(payload.memorySessionId ? { memory_session_id: payload.memorySessionId } : {}),
      },
    })
  }

  submitAnswerFeedback(
    answerId: string,
    rating: AnswerFeedbackRating,
  ): Promise<AnswerFeedbackResult> {
    return this.request<AnswerFeedbackResult>(`/answers/${answerId}/feedback`, {
      method: 'POST',
      body: { session_token: this.sessionToken ?? '', rating },
    })
  }

  getContinuation(projectId: string, datasetId?: string): Promise<ContinuityState> {
    const query = datasetId ? `?dataset_id=${encodeURIComponent(datasetId)}` : ''
    return this.request<ContinuityState>(`/projects/${projectId}/continuation${query}`, {
      session: 'header',
    })
  }

  recordContinuityItem(
    projectId: string,
    payload: {
      kind: ContinuityKind
      text: string
      status?: ContinuityStatus
      datasetId?: string
      sourceChunkId?: string
      supersedesId?: string
    },
  ): Promise<ContinuityItem> {
    return this.request<ContinuityItem>(`/projects/${projectId}/continuation/items`, {
      method: 'POST',
      body: {
        session_token: this.sessionToken ?? '',
        kind: payload.kind,
        text: payload.text,
        status: payload.status ?? 'current',
        ...(payload.datasetId ? { dataset_id: payload.datasetId } : {}),
        ...(payload.sourceChunkId ? { source_chunk_id: payload.sourceChunkId } : {}),
        ...(payload.supersedesId ? { supersedes_id: payload.supersedesId } : {}),
      },
    })
  }

  continueWork(projectId: string, datasetId?: string): Promise<ContinuationResult> {
    return this.request<ContinuationResult>(`/projects/${projectId}/continue`, {
      method: 'POST',
      body: {
        session_token: this.sessionToken ?? '',
        ...(datasetId ? { dataset_id: datasetId } : {}),
      },
    })
  }

  getMemoryOverview(projectId?: string): Promise<MemoryOverview> {
    const query = projectId ? `?project_id=${encodeURIComponent(projectId)}` : ''
    return this.request<MemoryOverview>(`/memory/overview${query}`, { session: 'header' })
  }

  getMemorySettings(): Promise<MemorySettings> {
    return this.request<MemorySettings>('/memory/settings', { session: 'header' })
  }

  setLearningConsent(consent: boolean): Promise<MemorySettings> {
    return this.request<MemorySettings>('/memory/settings/consent', {
      method: 'POST',
      body: { session_token: this.sessionToken ?? '', consent },
    })
  }

  createMemorySession(payload: {
    projectId: string
    datasetId: string
    mode: MemoryMode
  }): Promise<MemorySession> {
    return this.request<MemorySession>('/memory/sessions', {
      method: 'POST',
      body: {
        session_token: this.sessionToken ?? '',
        project_id: payload.projectId,
        dataset_id: payload.datasetId,
        mode: payload.mode,
      },
    })
  }

  listMemorySessions(projectId?: string): Promise<{ sessions: MemorySession[] }> {
    const query = projectId ? `?project_id=${encodeURIComponent(projectId)}` : ''
    return this.request<{ sessions: MemorySession[] }>(`/memory/sessions${query}`, {
      session: 'header',
    })
  }

  getMemorySession(sessionId: string): Promise<MemorySessionDetail> {
    return this.request<MemorySessionDetail>(`/memory/sessions/${sessionId}`, {
      session: 'header',
    })
  }

  recordMemoryExchange(
    sessionId: string,
    payload: { question: string; answer: string; citationIds?: string[] },
  ): Promise<MemoryExchangeResult> {
    return this.request<MemoryExchangeResult>(`/memory/sessions/${sessionId}/messages`, {
      method: 'POST',
      body: {
        session_token: this.sessionToken ?? '',
        question: payload.question,
        answer: payload.answer,
        citation_ids: payload.citationIds ?? [],
      },
    })
  }

  endMemorySession(sessionId: string): Promise<{
    session: MemorySession
    learning_job: LearningJob | null
  }> {
    return this.request(`/memory/sessions/${sessionId}/end`, {
      method: 'POST',
      body: { session_token: this.sessionToken ?? '' },
    })
  }

  cleanupMemory(): Promise<{ expired_sessions: number; purged_messages: number }> {
    return this.request('/memory/cleanup', {
      method: 'POST',
      body: { session_token: this.sessionToken ?? '' },
    })
  }

  listMemoryEntries(projectId?: string): Promise<{ entries: MemoryEntry[] }> {
    const query = projectId ? `?project_id=${encodeURIComponent(projectId)}` : ''
    return this.request<{ entries: MemoryEntry[] }>(`/memory/entries${query}`, {
      session: 'header',
    })
  }

  listMemoryConflicts(projectId?: string): Promise<{ conflicts: MemoryConflict[] }> {
    const query = projectId ? `?project_id=${encodeURIComponent(projectId)}` : ''
    return this.request<{ conflicts: MemoryConflict[] }>(`/memory/conflicts${query}`, {
      session: 'header',
    })
  }

  previewMemorySave(payload: {
    projectId: string
    datasetId: string
    kind: MemoryEntryKind
    text: string
    factKey?: string
    sourceChunkId?: string
  }): Promise<MemorySavePreview> {
    return this.request<MemorySavePreview>('/memory/save-preview', {
      method: 'POST',
      body: {
        session_token: this.sessionToken ?? '',
        project_id: payload.projectId,
        dataset_id: payload.datasetId,
        kind: payload.kind,
        text: payload.text,
        ...(payload.factKey ? { fact_key: payload.factKey } : {}),
        ...(payload.sourceChunkId ? { source_chunk_id: payload.sourceChunkId } : {}),
      },
    })
  }

  confirmMemorySave(previewId: string, supersedesId?: string): Promise<MemoryConfirmResult> {
    return this.request<MemoryConfirmResult>(`/memory/previews/${previewId}/confirm`, {
      method: 'POST',
      body: {
        session_token: this.sessionToken ?? '',
        ...(supersedesId ? { supersedes_id: supersedesId } : {}),
      },
    })
  }

  cancelMemorySave(previewId: string): Promise<MemorySavePreview> {
    return this.request<MemorySavePreview>(`/memory/previews/${previewId}/cancel`, {
      method: 'POST',
      body: { session_token: this.sessionToken ?? '' },
    })
  }

  reindexMemory(projectId: string): Promise<{
    project_id: string
    entries: number
    conflicts: number
    changed: number
    preserved: boolean
  }> {
    return this.request('/memory/reindex', {
      method: 'POST',
      body: { session_token: this.sessionToken ?? '', project_id: projectId },
    })
  }

  correctMemoryEntry(
    entryId: string,
    newText: string,
    reason?: string,
  ): Promise<MemoryCorrectionResult> {
    return this.request<MemoryCorrectionResult>(`/memory/entries/${entryId}/correct`, {
      method: 'POST',
      body: {
        session_token: this.sessionToken ?? '',
        new_text: newText,
        ...(reason ? { reason } : {}),
      },
    })
  }

  listMemoryCorrections(projectId?: string): Promise<{ corrections: MemoryCorrection[] }> {
    const query = projectId ? `?project_id=${encodeURIComponent(projectId)}` : ''
    return this.request<{ corrections: MemoryCorrection[] }>(`/memory/corrections${query}`, {
      session: 'header',
    })
  }

  createEncryptedExport(projectId: string, passphrase: string): Promise<EncryptedExportArchive> {
    return this.request<EncryptedExportArchive>('/exports', {
      method: 'POST',
      body: {
        session_token: this.sessionToken ?? '',
        project_id: projectId,
        passphrase,
      },
    })
  }

  listEncryptedExports(projectId?: string): Promise<{ exports: EncryptedExportArchive[] }> {
    const query = projectId ? `?project_id=${encodeURIComponent(projectId)}` : ''
    return this.request<{ exports: EncryptedExportArchive[] }>(`/exports${query}`, {
      session: 'header',
    })
  }

  async downloadEncryptedExport(
    exportId: string,
  ): Promise<{ filename: string; bytes: ArrayBuffer }> {
    const headers: Record<string, string> = { Authorization: `Bearer ${this.launchToken}` }
    if (this.sessionToken) headers['X-Dushu-Session'] = this.sessionToken
    let response: Response
    try {
      response = await this.fetchImpl(`${this.baseUrl}/exports/${exportId}/download`, {
        method: 'GET',
        headers,
      })
    } catch {
      throw new DushuApiError('network_error')
    }
    if (!response.ok) {
      let payload: { error?: { code?: string; message?: string } } | null = null
      try {
        payload = (await response.json()) as { error?: { code?: string; message?: string } }
      } catch {
        payload = null
      }
      throw new DushuApiError(
        payload?.error?.code ?? `http_${response.status}`,
        payload?.error?.message,
        response.status,
      )
    }
    const disposition = response.headers.get('Content-Disposition') ?? ''
    const match = /filename="?([^";]+)"?/.exec(disposition)
    return {
      filename: match?.[1] ?? `export-${exportId}.dushuenc`,
      bytes: await response.arrayBuffer(),
    }
  }

  verifyEncryptedExport(
    exportId: string,
    passphrase: string,
  ): Promise<EncryptedExportVerifyResult> {
    return this.request<EncryptedExportVerifyResult>(`/exports/${exportId}/verify`, {
      method: 'POST',
      body: { session_token: this.sessionToken ?? '', passphrase },
    })
  }

  deleteDocument(documentId: string): Promise<DeletionReceipt> {
    return this.request<DeletionReceipt>(`/documents/${documentId}/delete`, {
      method: 'POST',
      body: { session_token: this.sessionToken ?? '' },
    })
  }

  listDeletionReceipts(): Promise<{ receipts: DeletionReceipt[] }> {
    return this.request<{ receipts: DeletionReceipt[] }>('/deletions', { session: 'header' })
  }

  async getDeletionReceipt(receiptId: string): Promise<DeletionReceipt> {
    const result = await this.request<{ receipt: DeletionReceipt }>(
      `/deletions/${receiptId}`,
      { session: 'header' },
    )
    return result.receipt
  }

  retryDeletionReceipt(receiptId: string): Promise<DeletionReceipt> {
    return this.request<DeletionReceipt>(`/deletions/${receiptId}/retry`, {
      method: 'POST',
      body: { session_token: this.sessionToken ?? '' },
    })
  }

  replayDeletionLedger(): Promise<RestoreReplayResult> {
    return this.request<RestoreReplayResult>('/deletions/replay-restore', {
      method: 'POST',
      body: { session_token: this.sessionToken ?? '' },
    })
  }

  recoverLearningJobs(): Promise<{ recovered: number }> {
    return this.request('/memory/learning/recover', {
      method: 'POST',
      body: { session_token: this.sessionToken ?? '' },
    })
  }

  processLearningJobs(): Promise<{ jobs: LearningJob[] }> {
    return this.request('/memory/learning/process', {
      method: 'POST',
      body: { session_token: this.sessionToken ?? '' },
    })
  }

  getMemoryFeedback(): Promise<{ feedback: MemoryFeedbackState[] }> {
    return this.request('/memory/feedback', { session: 'header' })
  }

  listMembers(): Promise<MembersResponse> {
    return this.request<MembersResponse>('/members', { session: 'header' })
  }

  createInvitation(payload: {
    email: string
    display_name?: string
    kind?: 'member_invite' | 'device_pairing'
    role_template?: string | null
    dataset_id?: string | null
    ttl_hours?: number
  }): Promise<InvitationSummary> {
    return this.request<InvitationSummary>('/invitations', {
      method: 'POST',
      body: {
        session_token: this.sessionToken ?? '',
        email: payload.email,
        display_name: payload.display_name ?? '',
        kind: payload.kind ?? 'member_invite',
        role_template: payload.role_template ?? null,
        dataset_id: payload.dataset_id ?? null,
        ttl_hours: payload.ttl_hours ?? 24,
      },
    })
  }

  listInvitations(): Promise<{ invitations: InvitationSummary[] }> {
    return this.request<{ invitations: InvitationSummary[] }>('/invitations', {
      session: 'header',
    })
  }

  revokeInvitation(invitationId: string): Promise<InvitationSummary> {
    return this.request<InvitationSummary>(`/invitations/${invitationId}/revoke`, {
      method: 'POST',
      body: { session_token: this.sessionToken ?? '' },
    })
  }

  acceptInvitation(payload: {
    code: string
    password?: string
    display_name?: string
    device_name?: string
  }): Promise<Record<string, unknown>> {
    return this.request('/invitations/accept', {
      method: 'POST',
      body: payload,
    })
  }

  disableMember(memberId: string): Promise<RevocationReceipt> {
    return this.request<RevocationReceipt>(`/members/${memberId}/disable`, {
      method: 'POST',
      body: { session_token: this.sessionToken ?? '' },
    })
  }

  ensureMemberWorkspace(memberId: string): Promise<Record<string, string>> {
    return this.request(`/members/${memberId}/workspace`, {
      method: 'POST',
      body: { session_token: this.sessionToken ?? '' },
    })
  }

  listDatasetGrants(datasetId: string): Promise<{
    grants: Array<{
      id: string
      dataset_id: string
      user_id: string
      permissions: string[]
      granted_by: string
      granted_at: string
    }>
  }> {
    return this.request(`/datasets/${datasetId}/grants`, { session: 'header' })
  }

  grantDataset(
    datasetId: string,
    payload: { target_user_id: string; role_template?: string | null; permissions?: string[] },
  ): Promise<{ grant: unknown }> {
    return this.request(`/datasets/${datasetId}/grants`, {
      method: 'POST',
      body: {
        session_token: this.sessionToken ?? '',
        target_user_id: payload.target_user_id,
        role_template: payload.role_template ?? null,
        permissions: payload.permissions ?? null,
      },
    })
  }

  revokeDatasetGrant(datasetId: string, userId: string): Promise<RevocationReceipt> {
    return this.request<RevocationReceipt>(
      `/datasets/${datasetId}/grants/${userId}/revoke`,
      {
        method: 'POST',
        body: { session_token: this.sessionToken ?? '' },
      },
    )
  }

  listDevices(memberId?: string): Promise<{ devices: PairedDeviceSummary[] }> {
    const query = memberId ? `?member_id=${encodeURIComponent(memberId)}` : ''
    return this.request<{ devices: PairedDeviceSummary[] }>(`/devices${query}`, {
      session: 'header',
    })
  }

  revokeDevice(deviceId: string): Promise<PairedDeviceSummary> {
    return this.request<PairedDeviceSummary>(`/devices/${deviceId}/revoke`, {
      method: 'POST',
      body: { session_token: this.sessionToken ?? '' },
    })
  }

  getLanSettings(): Promise<LanStatus> {
    return this.request<LanStatus>('/lan/settings', { session: 'header' })
  }

  updateLanSettings(patch: {
    enabled?: boolean
    bind_host?: string
    port?: number
  }): Promise<LanStatus> {
    return this.request<LanStatus>('/lan/settings', {
      method: 'PATCH',
      body: { session_token: this.sessionToken ?? '', ...patch },
    })
  }

  probeLan(baseUrl: string): Promise<LanPresence & { base_url: string }> {
    return this.request(`/lan/probe`, {
      method: 'POST',
      body: { session_token: this.sessionToken ?? '', base_url: baseUrl },
    })
  }

  createTaskDraft(payload: {
    project_id: string
    text: string
    idempotency_key: string
  }): Promise<TaskDraft> {
    return this.request<TaskDraft>('/tasks/drafts', {
      method: 'POST',
      body: { session_token: this.sessionToken ?? '', ...payload },
    })
  }

  listTaskDrafts(projectId?: string): Promise<{ drafts: TaskDraft[] }> {
    const query = projectId ? `?project_id=${encodeURIComponent(projectId)}` : ''
    return this.request<{ drafts: TaskDraft[] }>(`/tasks/drafts${query}`, {
      session: 'header',
    })
  }

  getTaskDraft(draftId: string): Promise<{ draft: TaskDraft }> {
    return this.request<{ draft: TaskDraft }>(`/tasks/drafts/${draftId}`, {
      session: 'header',
    })
  }

  discardTaskDraft(draftId: string): Promise<{ draft: TaskDraft }> {
    return this.request<{ draft: TaskDraft }>(`/tasks/drafts/${draftId}/discard`, {
      method: 'POST',
      body: { session_token: this.sessionToken ?? '' },
    })
  }

  confirmTaskDraft(
    draftId: string,
    payload: { idempotency_key: string; explicit_authorized: boolean },
  ): Promise<TaskConfirmResult> {
    return this.request<TaskConfirmResult>(`/tasks/drafts/${draftId}/confirm`, {
      method: 'POST',
      body: { session_token: this.sessionToken ?? '', ...payload },
    })
  }

  resolveTaskCommand(payload: {
    task_id: string
    command: string
    idempotency_key: string
    result_summary?: string
    note?: string
  }): Promise<TaskActionResult> {
    return this.request<TaskActionResult>('/tasks/resolve-command', {
      method: 'POST',
      body: { session_token: this.sessionToken ?? '', ...payload },
    })
  }

  listTasks(params: { scope?: string; status?: string } = {}): Promise<{ tasks: TaskSummary[] }> {
    const query = new URLSearchParams()
    query.set('scope', params.scope ?? 'all')
    if (params.status) query.set('status', params.status)
    return this.request<{ tasks: TaskSummary[] }>(`/tasks?${query.toString()}`, {
      session: 'header',
    })
  }

  getTask(taskId: string): Promise<{ task: TaskSummary; messages?: TaskMessage[] }> {
    return this.request<{ task: TaskSummary; messages?: TaskMessage[] }>(`/tasks/${taskId}`, {
      session: 'header',
    })
  }

  taskAction(
    taskId: string,
    payload: {
      action: TaskActionName
      idempotency_key: string
      expected_version?: number
      note?: string
      checklist?: TaskChecklistItem[]
      result_summary?: string
    },
  ): Promise<TaskActionResult> {
    return this.request<TaskActionResult>(`/tasks/${taskId}/actions`, {
      method: 'POST',
      body: { session_token: this.sessionToken ?? '', ...payload },
    })
  }

  listTaskMessages(taskId: string): Promise<{ messages: TaskMessage[] }> {
    return this.request<{ messages: TaskMessage[] }>(`/tasks/${taskId}/messages`, {
      session: 'header',
    })
  }

  postTaskMessage(
    taskId: string,
    payload: {
      content: string
      idempotency_key: string
      kind?: string
      attachments?: unknown[]
    },
  ): Promise<TaskMessage> {
    return this.request<TaskMessage>(`/tasks/${taskId}/messages`, {
      method: 'POST',
      body: { session_token: this.sessionToken ?? '', ...payload },
    })
  }

  claimAiTask(payload: {
    ai_user_id: string
    idempotency_key?: string
  }): Promise<Record<string, unknown>> {
    return this.request('/tasks/ai/claim', {
      method: 'POST',
      body: { session_token: this.sessionToken ?? '', ...payload },
    })
  }

  processAiTaskAction(
    taskId: string,
    payload: {
      ai_user_id: string
      action: string
      idempotency_key: string
      note?: string
      checklist?: TaskChecklistItem[]
      result_summary?: string
    },
  ): Promise<TaskActionResult> {
    return this.request<TaskActionResult>(`/tasks/${taskId}/ai-actions`, {
      method: 'POST',
      body: { session_token: this.sessionToken ?? '', ...payload },
    })
  }

  scanTaskTimers(): Promise<{ enqueued: number; delivered: number }> {
    return this.request<{ enqueued: number; delivered: number }>('/tasks/timers/scan', {
      method: 'POST',
      body: { session_token: this.sessionToken ?? '' },
    })
  }

  listNotifications(params: { unreadOnly?: boolean; limit?: number } = {}): Promise<{
    notifications: TaskNotification[]
  }> {
    const query = new URLSearchParams()
    if (params.unreadOnly) query.set('unread_only', 'true')
    if (params.limit) query.set('limit', String(params.limit))
    const suffix = query.toString() ? `?${query.toString()}` : ''
    return this.request<{ notifications: TaskNotification[] }>(`/notifications${suffix}`, {
      session: 'header',
    })
  }

  markNotificationRead(notificationId: string): Promise<{ notification: TaskNotification }> {
    return this.request<{ notification: TaskNotification }>(
      `/notifications/${notificationId}/read`,
      {
        method: 'POST',
        body: { session_token: this.sessionToken ?? '' },
      },
    )
  }

  prepareTaskSnapshot(
    taskId: string,
    payload: { reference_document_ids?: string[]; retention_policy?: string } = {},
  ): Promise<TaskSnapshot> {
    return this.request<TaskSnapshot>(`/tasks/${taskId}/snapshot`, {
      method: 'POST',
      body: { session_token: this.sessionToken ?? '', ...payload },
    })
  }

  getTaskSnapshot(taskId: string): Promise<{ snapshot: TaskSnapshot }> {
    return this.request<{ snapshot: TaskSnapshot }>(`/tasks/${taskId}/snapshot`, {
      session: 'header',
    })
  }

  getTaskReview(taskId: string): Promise<TaskReviewPayload> {
    return this.request<TaskReviewPayload>(`/tasks/${taskId}/review`, {
      session: 'header',
    })
  }

  analyzeTaskReview(taskId: string): Promise<TaskReviewPayload> {
    return this.request<TaskReviewPayload>(`/tasks/${taskId}/review/analyze`, {
      method: 'POST',
      body: { session_token: this.sessionToken ?? '' },
    })
  }

  createTaskFinding(
    taskId: string,
    payload: {
      location: string
      excerpt: string
      category: string
      severity: ReviewSeverity
      explanation: string
      suggestion?: string
      evidence_ids: string[]
      verification_status?: FindingVerificationStatus
    },
  ): Promise<{ finding: ReviewFinding }> {
    return this.request<{ finding: ReviewFinding }>(`/tasks/${taskId}/review/findings`, {
      method: 'POST',
      body: { session_token: this.sessionToken ?? '', ...payload },
    })
  }

  decideTaskFinding(
    taskId: string,
    findingId: string,
    payload: { decision: 'accept' | 'reject' | 'return'; note?: string },
  ): Promise<{ finding: ReviewFinding; closure: ReviewClosure }> {
    return this.request<{ finding: ReviewFinding; closure: ReviewClosure }>(
      `/tasks/${taskId}/review/findings/${findingId}/decision`,
      {
        method: 'POST',
        body: { session_token: this.sessionToken ?? '', ...payload },
      },
    )
  }

  adoptTaskReview(
    taskId: string,
    payload: { base_hash: string; new_text: string; note?: string },
  ): Promise<TaskAdoptionResult> {
    return this.request<TaskAdoptionResult>(`/tasks/${taskId}/review/adopt`, {
      method: 'POST',
      body: { session_token: this.sessionToken ?? '', ...payload },
    })
  }
}

let cachedClient: Promise<DushuApiClient | null> | null = null

export function getApiClient(): Promise<DushuApiClient | null> {
  if (!cachedClient) {
    const pending = resolveCoreConnection()
      .then((connection) =>
        connection
          ? new DushuApiClient({
              baseUrl: connection.baseUrl,
              launchToken: connection.launchToken,
            })
          : null,
      )
      .catch(() => null)
    cachedClient = pending
    // Never cache a failed discovery: once the core is up, a later call should connect
    // without the user having to press "reconnect".
    void pending.then((client) => {
      if (!client && cachedClient === pending) cachedClient = null
    })
  }
  return cachedClient
}

export function reconnectApiClient(): Promise<DushuApiClient | null> {
  cachedClient = null
  return getApiClient()
}

/** Test helper: forget the cached discovery result and any in-window session. */
export function resetApiClientForTests(): void {
  cachedClient = null
  if (typeof window !== 'undefined') {
    try {
      window.sessionStorage.removeItem(SESSION_STORAGE_KEY)
      window.sessionStorage.removeItem(SESSION_USER_STORAGE_KEY)
    } catch {
      /* ignore */
    }
  }
}