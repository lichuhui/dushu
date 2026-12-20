import { useCallback, useEffect, useMemo, useState } from "react";
import {
  Brain,
  Check,
  Clock,
  Download,
  FileCheck2,
  Info,
  Loader2,
  MessagesSquare,
  Pencil,
  Plus,
  RefreshCw,
  RotateCcw,
  ShieldAlert,
  Trash2,
  X,
} from "lucide-react";
import {
  Badge,
  Button,
  Dialog,
  DialogBody,
  DialogClose,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
  Panel,
  PanelAction,
  PanelActions,
  PanelBody,
  PanelHeader,
  PanelHeaderContent,
  PanelHeaderIcon,
  PanelHeading,
  PanelMeta,
  PanelScrollContent,
  PanelScrollViewport,
  PanelTitle,
  ScrollArea,
  SegmentedControl,
  SegmentedControlItem,
  SegmentedControlLabel,
  Switch,
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
  TableScroll,
  Text,
  Textarea,
  helperText,
  useToast,
} from "@botiverse/raft-ui";
import type {
  DeletionReceipt,
  EncryptedExportArchive,
  MemoryConflict,
  MemoryCorrection,
  MemoryEntry,
  MemoryEntryKind,
  MemoryMode,
  MemoryOverview,
  MemorySavePreview,
  MemorySession,
  MemorySessionDetail,
  ProjectSummary,
  RestoreReplayResult,
} from "@/lib/api";
import { errorText, formatDateTime, useResolvedClient } from "@/lib/live";
import { Shell } from "@/shell/Shell";
import { MemorySidebar } from "@/shell/Sidebars";
import { Caption, Code, Meta } from "@/ui/Text";
import { SectionLabel, ToneBadge } from "@/ui/Page";

const MODE_COPY: { mode: MemoryMode; label: string; description: string }[] = [
  { mode: "temporary", label: "临时会话", description: "结束后不保留任何会话记忆；适合一次性问答。" },
  { mode: "standard", label: "标准会话", description: "会话记忆按过期时间自动清理；适合短期上下文接续。" },
  { mode: "learning", label: "学习会话", description: "需要你先同意；会话结束后进入学习队列，写入长期记忆前仍需预览确认。" },
];

const KIND_LABELS: Record<string, string> = {
  decision: "决定",
  preference: "偏好",
  event: "事件",
  task: "任务",
  fact: "事实",
};

const STATUS_LABELS: Record<string, string> = {
  current: "生效中",
  superseded: "已被取代",
  disputed: "争议中",
};

const SESSION_STATUS_LABELS: Record<string, string> = {
  active: "进行中",
  ended: "已结束",
  expired: "已过期",
};

const STAGE_LABELS: Record<string, string> = {
  logical_delete: "逻辑删除",
  index_cleanup: "索引与缓存清理",
  file_cleanup: "原件清理",
  backup_rotation: "备份轮换",
  physical_erasure: "物理擦除",
};

function entryTone(entry: MemoryEntry) {
  if (entry.status === "current") return "success" as const;
  if (entry.status === "disputed") return "warning" as const;
  return "muted" as const;
}

function sourceLabel(entry: MemoryEntry): string {
  const parts: string[] = [];
  if (entry.origin) parts.push(entry.origin);
  if (entry.source_version !== null && entry.source_version !== undefined) parts.push(`v${entry.source_version}`);
  if (entry.source_chunk_id) parts.push(`切片 ${entry.source_chunk_id.slice(0, 8)}`);
  if (entry.source_learning_job_id) parts.push(`学习任务 ${entry.source_learning_job_id.slice(0, 8)}`);
  return parts.join(" · ") || "手动记录";
}

function scopeLabel(entry: MemoryEntry): string {
  const project = entry.project_name ?? entry.project_id.slice(0, 8);
  const dataset = entry.dataset_name ?? entry.dataset_id.slice(0, 8);
  return `${project} / ${dataset}`;
}

function EntryCard({
  entry,
  onCorrect,
}: {
  entry: MemoryEntry;
  onCorrect: (entry: MemoryEntry) => void;
}) {
  return (
    <article className="grid gap-2 rounded-container border border-line-hairline bg-layer-card p-4">
      <div className="flex flex-wrap items-center gap-2">
        <ToneBadge tone={entryTone(entry)}>{STATUS_LABELS[entry.status] ?? entry.status}</ToneBadge>
        <Badge appearance="outline" variant="muted">
          {KIND_LABELS[entry.kind] ?? entry.kind}
        </Badge>
        {entry.fact_key ? (
          <Badge appearance="outline" variant="muted">
            <Code>{entry.fact_key}</Code>
          </Badge>
        ) : null}
        <Meta className="ms-auto">更新 {formatDateTime(entry.updated_at)}</Meta>
      </div>
      <Text.Sans size="body">{entry.text}</Text.Sans>
      <dl className="m-0 grid gap-1 rounded-control bg-fill-subtle p-2.5 text-caption">
        <div className="flex gap-2">
          <dt className="m-0 w-10 shrink-0"><Caption>范围</Caption></dt>
          <dd className="m-0 min-w-0 flex-1">{scopeLabel(entry)}</dd>
        </div>
        <div className="flex gap-2">
          <dt className="m-0 w-10 shrink-0"><Caption>来源</Caption></dt>
          <dd className="m-0 min-w-0 flex-1">{sourceLabel(entry)}</dd>
        </div>
        {entry.supersedes_id ? (
          <div className="flex gap-2">
            <dt className="m-0 w-10 shrink-0"><Caption>取代</Caption></dt>
            <dd className="m-0 min-w-0 flex-1 font-mono">{entry.supersedes_id.slice(0, 12)}</dd>
          </div>
        ) : null}
      </dl>
      {entry.status === "current" && entry.conflict_with_ids.length === 0 ? (
        <div className="flex flex-wrap gap-2">
          <Button variant="ghost" size="compact" onClick={() => onCorrect(entry)}>
            <Pencil />
            纠正
          </Button>
        </div>
      ) : entry.conflict_with_ids.length > 0 ? (
        <Caption>与其他条目存在事实冲突（{entry.conflict_with_ids.length} 条），请在「冲突与待确认」中裁决。</Caption>
      ) : null}
    </article>
  );
}

function PreviewConfirmBody({
  preview,
  supersedesId,
  setSupersedesId,
}: {
  preview: MemorySavePreview;
  supersedesId: string;
  setSupersedesId: (id: string) => void;
}) {
  return (
    <div className="grid gap-3">
      <div className="grid gap-2 rounded-container border border-line-hairline bg-layer-card p-3">
        <div className="flex flex-wrap items-center gap-2">
          <ToneBadge tone="information">{KIND_LABELS[preview.kind] ?? preview.kind}</ToneBadge>
          <Meta>
            目标：{preview.destination.project_name} / {preview.destination.dataset_name}
            {preview.destination.is_private ? " · 私有" : ""}
          </Meta>
        </div>
        <Text.Sans size="small" className="font-bold">
          {preview.text}
        </Text.Sans>
        <Meta>
          预览 ID {preview.preview_id.slice(0, 12)}
          {preview.fact_key ? ` · 事实键 ${preview.fact_key}` : ""}
          {preview.expires_at ? ` · 过期 ${formatDateTime(preview.expires_at)}` : ""}
        </Meta>
        <Caption>确认前不会写入任何内容；取消预览不会创建文档或记忆条目。</Caption>
      </div>
      {preview.existing_entries.length > 0 ? (
        <label className="grid gap-1.5">
          <span className="text-footnote font-medium">被取代的旧条目（可选）</span>
          <select
            aria-label="选择被取代的旧条目"
            value={supersedesId}
            onChange={(event) => setSupersedesId(event.target.value)}
            className="h-control rounded-control border-[1.5px] border-line-field bg-layer-card px-3 text-body outline-none focus:shadow-focus"
          >
            <option value="">不指定（由服务端判断冲突）</option>
            {preview.existing_entries.map((item) => (
              <option key={item.id} value={item.id}>
                {`${STATUS_LABELS[item.status] ?? item.status} · ${item.text.slice(0, 28)}`}
              </option>
            ))}
          </select>
          <Caption>被取代的旧条目会保留为历史，不会删除。</Caption>
        </label>
      ) : (
        <Caption>目标数据集里没有相同事实键的已有条目，本次会写入为新条目。</Caption>
      )}
    </div>
  );
}

function LongTermView({
  entries,
  onCorrect,
  onChanged,
  projectId,
}: {
  entries: MemoryEntry[];
  onCorrect: (entry: MemoryEntry) => void;
  onChanged: () => Promise<void>;
  projectId: string;
}) {
  const { api } = useResolvedClient();
  const toast = useToast();
  const [busy, setBusy] = useState(false);
  const current = entries.filter((entry) => entry.status === "current").length;
  const disputed = entries.filter((entry) => entry.status === "disputed").length;
  const superseded = entries.filter((entry) => entry.status === "superseded").length;

  const reindex = async () => {
    if (!api || !projectId) return;
    setBusy(true);
    try {
      const result = await api.reindexMemory(projectId);
      toast.success("已重新检查记忆一致性", {
        description: `检查 ${result.entries} 条记忆：${result.conflicts} 组事实状态，${result.changed} 条标记为争议，未覆盖或删除任何历史。`,
      });
      await onChanged();
    } catch (err) {
      toast.error("检查未完成", { description: errorText(err) });
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="grid gap-3">
      <div className="flex flex-wrap items-center gap-x-4 gap-y-1">
        <Meta>
          共 {entries.length} 条 · 生效 {current} · 争议 {disputed} · 历史 {superseded}
        </Meta>
        <Button
          variant="outline"
          size="compact"
          disabled={!api || busy || !projectId}
          onClick={() => void reindex()}
        >
          {busy ? <Loader2 className="animate-spin" /> : <ShieldAlert />}
          重新检查当前项目冲突
        </Button>
        {!projectId ? <Meta>先在上方选择项目，才能按项目重新检查。</Meta> : null}
      </div>
      <div className="flex items-start gap-2 rounded-container border border-line-hairline bg-fill-subtle p-3">
        <Info className="mt-0.5 size-4 shrink-0 text-foreground-hint" aria-hidden />
        <Caption>
          显式保存需先预览并确认；助手不会把对话自动写入长期记忆。每条记忆都带有来源、范围与版本，被替换的旧值保留为历史。
        </Caption>
      </div>
      {entries.length === 0 ? (
        <div className="grid place-items-center gap-2 rounded-container border border-dashed border-line-seam px-6 py-14 text-center">
          <Text.Sans size="small" className="font-bold">
            还没有长期记忆
          </Text.Sans>
          <Caption>点击右上角「新建记忆」手动保存偏好或事实；保存前会先预览确认。</Caption>
        </div>
      ) : (
        <div className="grid gap-2">
          {entries.map((entry) => (
            <EntryCard key={entry.id} entry={entry} onCorrect={onCorrect} />
          ))}
        </div>
      )}
    </div>
  );
}

function SessionView({
  sessions,
  learningJobs,
  settings,
  projects,
  projectId,
  onChanged,
}: {
  sessions: MemorySession[];
  learningJobs: MemoryOverview["learning_jobs"];
  settings: MemoryOverview["settings"] | null;
  projects: ProjectSummary[];
  projectId: string;
  onChanged: () => Promise<void>;
}) {
  const { api } = useResolvedClient();
  const toast = useToast();
  const [busy, setBusy] = useState<string | null>(null);
  const [mode, setMode] = useState<MemoryMode>("standard");
  const [sessionProjectId, setSessionProjectId] = useState(projectId || projects[0]?.id || "");
  const [datasetId, setDatasetId] = useState(
    projects.find((p) => p.id === (projectId || projects[0]?.id))?.datasets[0]?.id ?? "",
  );
  const [detail, setDetail] = useState<MemorySessionDetail | null>(null);

  useEffect(() => {
    if (projectId) setSessionProjectId(projectId);
  }, [projectId]);

  useEffect(() => {
    const project = projects.find((item) => item.id === sessionProjectId);
    if (!project?.datasets.some((dataset) => dataset.id === datasetId)) {
      setDatasetId(project?.datasets[0]?.id ?? "");
    }
  }, [projects, sessionProjectId, datasetId]);

  const selectedProject = projects.find((item) => item.id === sessionProjectId) ?? null;
  const activeMode = MODE_COPY.find((item) => item.mode === mode) ?? MODE_COPY[1];
  const consent = settings?.learning_consent ?? false;

  const run = async (key: string, action: () => Promise<void>) => {
    setBusy(key);
    try {
      await action();
      await onChanged();
    } catch (err) {
      toast.error("操作未完成", { description: errorText(err) });
    } finally {
      setBusy(null);
    }
  };

  const toggleConsent = () =>
    run("consent", async () => {
      if (!api) return;
      const result = await api.setLearningConsent(!consent);
      toast.success(result.learning_consent ? "已授权学习模式" : "已撤回学习同意", {
        description: result.learning_consent
          ? "会话结束后可执行受授权的学习任务；写入长期记忆前仍需预览确认。"
          : `已取消 ${result.cancelled_jobs?.length ?? 0} 个排队中的学习任务，新会话不能再进入学习模式。`,
      });
    });

  const createSession = () =>
    run("create", async () => {
      if (!api || !sessionProjectId || !datasetId) return;
      const created = await api.createMemorySession({ projectId: sessionProjectId, datasetId, mode });
      toast.success(`已创建${MODE_COPY.find((item) => item.mode === created.mode)?.label ?? created.mode}`, {
        description: created.scope_label,
      });
    });

  const endSession = (session: MemorySession) =>
    run(`end-${session.id}`, async () => {
      if (!api) return;
      const result = await api.endMemorySession(session.id);
      toast.success("会话已结束", {
        description: result.learning_job
          ? `学习任务 ${result.learning_job.id.slice(0, 8)} 状态：${result.learning_job.status}`
          : "临时或标准模式未产生学习任务。",
      });
    });

  const viewMessages = async (session: MemorySession) => {
    if (!api) return;
    setBusy(`view-${session.id}`);
    try {
      setDetail(await api.getMemorySession(session.id));
    } catch (err) {
      toast.error("读取会话消息未完成", { description: errorText(err) });
    } finally {
      setBusy(null);
    }
  };

  const cleanup = () =>
    run("cleanup", async () => {
      if (!api) return;
      const result = await api.cleanupMemory();
      toast.success("已清理过期会话", {
        description: `清理 ${result.expired_sessions} 个过期会话，清除 ${result.purged_messages} 条短期消息。`,
      });
    });

  const processLearning = () =>
    run("learning", async () => {
      if (!api) return;
      const result = await api.processLearningJobs();
      toast.success("已处理学习队列", { description: `处理 ${result.jobs.length} 个学习任务。` });
    });

  return (
    <div className="grid gap-5">
      <section className="grid gap-2">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <Text.Sans render={<h3 />} size="group">
            记忆模式
          </Text.Sans>
          <label className="flex items-center gap-2.5 rounded-control border border-line-hairline bg-layer-card px-3 py-1.5">
            <span className="text-footnote font-medium">允许学习模式</span>
            <Switch
              checked={consent}
              disabled={!api || busy !== null || !settings}
              onCheckedChange={() => void toggleConsent()}
              aria-label="允许学习模式"
            />
          </label>
        </div>
        <SegmentedControl aria-label="记忆模式" value={mode} onValueChange={(value) => setMode(value as MemoryMode)}>
          {MODE_COPY.map((item) => (
            <SegmentedControlItem key={item.mode} value={item.mode}>
              <SegmentedControlLabel>{item.label}</SegmentedControlLabel>
            </SegmentedControlItem>
          ))}
        </SegmentedControl>
        <div className="grid gap-1 rounded-container border border-line-hairline bg-layer-card p-3">
          <Text.Sans size="small" className="font-bold">
            {activeMode.label}
          </Text.Sans>
          <Caption>{activeMode.description}</Caption>
          {mode === "learning" && !consent ? (
            <Caption className="font-bold">
              学习模式需要你事前同意：未同意时不能创建学习会话，也不会把对话写入长期记忆。
            </Caption>
          ) : null}
          {settings?.modes && settings.modes.length > 0 ? (
            <Meta>
              {settings.modes
                .map((item) => {
                  const label = MODE_COPY.find((copy) => copy.mode === item.mode)?.label ?? item.mode;
                  return `${label}：${item.scope_label}`;
                })
                .join(" · ")}
            </Meta>
          ) : null}
        </div>
        <div className="grid gap-2 rounded-container border border-line-hairline bg-layer-card p-3 sm:grid-cols-[1fr_1fr_auto] sm:items-end">
          <label className="grid gap-1">
            <Caption>项目</Caption>
            <select
              aria-label="会话项目"
              value={sessionProjectId}
              onChange={(event) => setSessionProjectId(event.target.value)}
              className="h-control rounded-control border-[1.5px] border-line-field bg-layer-card px-3 text-body outline-none focus:shadow-focus"
            >
              {projects.length === 0 ? <option value="">尚无项目</option> : null}
              {projects.map((project) => (
                <option key={project.id} value={project.id}>
                  {project.name}
                </option>
              ))}
            </select>
          </label>
          <label className="grid gap-1">
            <Caption>数据集</Caption>
            <select
              aria-label="会话数据集"
              value={datasetId}
              onChange={(event) => setDatasetId(event.target.value)}
              className="h-control rounded-control border-[1.5px] border-line-field bg-layer-card px-3 text-body outline-none focus:shadow-focus"
            >
              {selectedProject?.datasets.length ? null : <option value="">尚无数据集</option>}
              {selectedProject?.datasets.map((dataset) => (
                <option key={dataset.id} value={dataset.id}>
                  {dataset.display_name}
                  {dataset.is_inbox ? "（提交箱）" : ""}
                </option>
              ))}
            </select>
          </label>
          <Button
            variant="primary"
            disabled={!api || busy !== null || !sessionProjectId || !datasetId || (mode === "learning" && !consent)}
            onClick={() => void createSession()}
          >
            {busy === "create" ? <Loader2 className="animate-spin" /> : <Plus />}
            开始会话
          </Button>
        </div>
      </section>

      <section className="grid gap-2">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <Text.Sans render={<h3 />} size="group">
            最近的会话记忆
          </Text.Sans>
          <div className="flex items-center gap-2">
            <Meta>到期自动清理，不留副本</Meta>
            <Button variant="outline" size="compact" disabled={!api || busy !== null} onClick={() => void cleanup()}>
              {busy === "cleanup" ? <Loader2 className="animate-spin" /> : <Trash2 />}
              清理过期会话
            </Button>
          </div>
        </div>
        {sessions.length === 0 ? (
          <div className="grid place-items-center gap-2 rounded-container border border-dashed border-line-seam px-6 py-10 text-center">
            <Caption>还没有会话记忆。用上方表单开始一段会话。</Caption>
          </div>
        ) : (
          <div className="grid gap-2">
            {sessions.map((session) => {
              const projectName = projects.find((item) => item.id === session.project_id)?.name ?? session.project_id.slice(0, 8);
              const ended = session.status === "ended" || session.status === "expired";
              return (
                <article
                  key={session.id}
                  className="flex flex-wrap items-start gap-3 rounded-container border border-line-hairline bg-layer-card p-3"
                >
                  <MessagesSquare className="mt-0.5 size-4 shrink-0 text-foreground-hint" aria-hidden />
                  <div className="min-w-0 flex-1">
                    <div className="flex flex-wrap items-center gap-2">
                      <Text.Sans size="small" className="font-bold">
                        {session.scope_label || `${projectName} 会话`}
                      </Text.Sans>
                      <ToneBadge tone={session.status === "active" ? "success" : "muted"}>
                        {SESSION_STATUS_LABELS[session.status] ?? session.status}
                      </ToneBadge>
                      <Badge appearance="outline" variant="muted">
                        {MODE_COPY.find((item) => item.mode === session.mode)?.label ?? session.mode}
                      </Badge>
                    </div>
                    <Meta>
                      {projectName} · {session.message_count} 条消息 · 创建 {formatDateTime(session.created_at)}
                      {session.expires_at ? ` · 到期 ${formatDateTime(session.expires_at)}` : ""}
                    </Meta>
                  </div>
                  <div className="flex flex-wrap items-center gap-2">
                    <Button
                      variant="outline"
                      size="compact"
                      disabled={!api || busy !== null}
                      onClick={() => void viewMessages(session)}
                    >
                      {busy === `view-${session.id}` ? <Loader2 className="animate-spin" /> : null}
                      查看消息
                    </Button>
                    {!ended ? (
                      <Button
                        variant="ghost"
                        size="compact"
                        disabled={!api || busy !== null}
                        onClick={() => void endSession(session)}
                      >
                        <X />
                        结束会话
                      </Button>
                    ) : null}
                  </div>
                </article>
              );
            })}
          </div>
        )}
      </section>

      <section className="grid gap-2">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <Text.Sans render={<h3 />} size="group">
            学习任务队列
          </Text.Sans>
          <Button
            variant="outline"
            size="compact"
            disabled={!api || busy !== null}
            onClick={() => void processLearning()}
          >
            {busy === "learning" ? <Loader2 className="animate-spin" /> : <RefreshCw />}
            处理学习任务
          </Button>
        </div>
        {learningJobs.length === 0 ? (
          <Caption>暂无学习任务。开启同意并结束一段学习会话后，会在这里出现任务。</Caption>
        ) : (
          <div className="overflow-hidden rounded-container border border-line-hairline bg-layer-card">
            <TableScroll>
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead>任务</TableHead>
                    <TableHead>状态</TableHead>
                    <TableHead>尝试</TableHead>
                    <TableHead>错误</TableHead>
                    <TableHead>更新时间</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {learningJobs.map((job) => (
                    <TableRow key={job.id}>
                      <TableCell className="font-mono text-mono-meta">{job.id.slice(0, 10)}</TableCell>
                      <TableCell>{job.status}</TableCell>
                      <TableCell>
                        {job.attempts}/{job.max_attempts}
                      </TableCell>
                      <TableCell><Caption>{job.error_category ?? "—"}</Caption></TableCell>
                      <TableCell className="whitespace-nowrap">{formatDateTime(job.updated_at)}</TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            </TableScroll>
          </div>
        )}
      </section>

      <Dialog open={Boolean(detail)} onOpenChange={(open) => !open && setDetail(null)}>
        <DialogContent size="lg">
          <DialogHeader>
            <DialogTitle>会话消息</DialogTitle>
            <DialogClose />
          </DialogHeader>
          <DialogBody className="grid gap-3">
            {detail ? (
              <>
                <DialogDescription>
                  {helperText(`${detail.scope_label} · ${detail.messages.length} 条已持久化消息`, {
                    why: "audience",
                    about: "session",
                  })}
                </DialogDescription>
                {detail.messages.length === 0 ? (
                  <Caption>该会话尚无持久化消息；临时模式不保存消息正文。</Caption>
                ) : (
                  <ScrollArea className="max-h-[420px]" contentClassName="grid gap-2">
                    {detail.messages.map((message) => (
                      <div
                        key={message.id}
                        className="grid gap-1 rounded-container border border-line-hairline bg-layer-card p-3"
                      >
                        <div className="flex items-center justify-between gap-2">
                          <ToneBadge tone={message.role === "assistant" ? "information" : "muted"}>
                            {message.role === "assistant" ? "助手" : message.role === "user" ? "你" : message.role}
                          </ToneBadge>
                          <Meta>{formatDateTime(message.created_at)}</Meta>
                        </div>
                        <Text.Sans size="small">{message.content}</Text.Sans>
                        {message.citation_ids.length > 0 ? (
                          <Meta>引用：{message.citation_ids.slice(0, 4).join("、")}</Meta>
                        ) : null}
                      </div>
                    ))}
                  </ScrollArea>
                )}
              </>
            ) : null}
          </DialogBody>
          <DialogFooter>
            <Button variant="primary" onClick={() => setDetail(null)}>
              关闭
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </div>
  );
}

function ConflictsView({
  conflicts,
  onChanged,
}: {
  conflicts: MemoryConflict[];
  onChanged: () => Promise<void>;
}) {
  const { api } = useResolvedClient();
  const toast = useToast();
  const [busy, setBusy] = useState<string | null>(null);
  const [resolveTarget, setResolveTarget] = useState<{ group: MemoryConflict; entry: MemoryEntry } | null>(null);
  const [preview, setPreview] = useState<MemorySavePreview | null>(null);
  const [supersedesId, setSupersedesId] = useState("");

  const openResolve = async (group: MemoryConflict, entry: MemoryEntry) => {
    if (!api) return;
    setBusy(`preview-${entry.id}`);
    try {
      const created = await api.previewMemorySave({
        projectId: entry.project_id,
        datasetId: entry.dataset_id,
        kind: entry.kind as MemoryEntryKind,
        text: entry.text,
        factKey: entry.fact_key ?? undefined,
        sourceChunkId: entry.source_chunk_id ?? undefined,
      });
      setPreview(created);
      setSupersedesId("");
      setResolveTarget({ group, entry });
    } catch (err) {
      toast.error("生成裁决预览未完成", { description: errorText(err) });
    } finally {
      setBusy(null);
    }
  };

  const confirmResolve = async () => {
    if (!api || !preview) return;
    setBusy("confirm");
    try {
      const result = await api.confirmMemorySave(preview.preview_id, supersedesId || undefined);
      setResolveTarget(null);
      setPreview(null);
      setSupersedesId("");
      toast.success("裁决已写入", {
        description: result.duplicate
          ? "已存在相同事实文本，未重复写入新条目。"
          : result.conflict_detected
            ? "已写入并将新条目标记为争议；原有条目保持不被覆盖。"
            : supersedesId
              ? "已写入新版本并将旧条目标记为已被取代，历史保留可查。"
              : "已确认写入并生成来源链接。",
      });
      await onChanged();
    } catch (err) {
      toast.error("裁决未完成", { description: errorText(err) });
    } finally {
      setBusy(null);
    }
  };

  return (
    <div className="grid gap-3">
      <div className="flex items-start gap-2 rounded-container border border-line-hairline bg-fill-subtle p-3">
        <ShieldAlert className="mt-0.5 size-4 shrink-0 text-foreground-hint" aria-hidden />
        <Caption>
          发现矛盾时不会擅自覆盖任何一方：两种来源都保留，并在这里等你裁决。裁决会写成带来源的新记录，旧记录保留为历史。
        </Caption>
      </div>
      {conflicts.length === 0 ? (
        <div className="grid place-items-center gap-2 rounded-container border border-dashed border-line-seam px-6 py-14 text-center">
          <Text.Sans size="small" className="font-bold">
            没有冲突组
          </Text.Sans>
          <Caption>当同一事实键出现不一致的当前版本时，会在这里按组显示。</Caption>
        </div>
      ) : (
        conflicts.map((group) => (
          <section
            key={`${group.project_id}-${group.fact_key}`}
            className="grid gap-3 rounded-container border border-line-hairline bg-layer-card p-4"
          >
            <div className="flex flex-wrap items-center gap-2">
              <Text.Sans size="body" className="font-bold">
                {group.fact_key}
              </Text.Sans>
              {group.has_dispute ? <ToneBadge tone="warning">存在争议</ToneBadge> : <ToneBadge tone="success">已一致</ToneBadge>}
              <Badge appearance="outline" variant="muted">
                生效 {group.statuses.current} · 争议 {group.statuses.disputed} · 历史 {group.statuses.superseded}
              </Badge>
            </div>
            <div className="grid gap-2">
              {group.entries.map((entry) => (
                <div
                  key={entry.id}
                  className="grid gap-1.5 rounded-container border border-line-hairline bg-layer-card p-3"
                >
                  <div className="flex flex-wrap items-center gap-2">
                    <ToneBadge tone={entryTone(entry)}>{STATUS_LABELS[entry.status] ?? entry.status}</ToneBadge>
                    <Badge appearance="outline" variant="muted">
                      {KIND_LABELS[entry.kind] ?? entry.kind}
                    </Badge>
                    <Meta className="ms-auto">{scopeLabel(entry)}</Meta>
                  </div>
                  <Text.Sans size="small">{entry.text}</Text.Sans>
                  <div className="flex flex-wrap items-center gap-2">
                    <Meta>来源：{sourceLabel(entry)}</Meta>
                    {entry.status !== "superseded" ? (
                      <Button
                        variant="outline"
                        size="compact"
                        className="ms-auto"
                        disabled={!api || busy !== null}
                        onClick={() => void openResolve(group, entry)}
                      >
                        {busy === `preview-${entry.id}` ? <Loader2 className="animate-spin" /> : <Check />}
                        以这条为准
                      </Button>
                    ) : null}
                  </div>
                </div>
              ))}
            </div>
          </section>
        ))
      )}

      <Dialog
        open={Boolean(resolveTarget)}
        onOpenChange={(open) => {
          if (!open) {
            setResolveTarget(null);
            setPreview(null);
          }
        }}
      >
        <DialogContent size="md">
          <DialogHeader>
            <DialogTitle>确认裁决</DialogTitle>
            <DialogClose />
          </DialogHeader>
          <DialogBody className="grid gap-3">
            <DialogDescription>
              {helperText("确认后会写入一条带来源的新记录；如有被取代的旧条目会保留为历史，不会删除。", {
                why: "consequence",
                about: "memory",
              })}
            </DialogDescription>
            {preview ? (
              <PreviewConfirmBody preview={preview} supersedesId={supersedesId} setSupersedesId={setSupersedesId} />
            ) : null}
          </DialogBody>
          <DialogFooter>
            <Button
              variant="ghost"
              onClick={() => {
                setResolveTarget(null);
                setPreview(null);
              }}
            >
              取消
            </Button>
            <Button variant="primary" disabled={busy === "confirm" || !preview} onClick={() => void confirmResolve()}>
              {busy === "confirm" ? <Loader2 className="animate-spin" /> : <Check />}
              确认写入
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </div>
  );
}

function DeletionView({
  receipts,
  corrections,
  exportsList,
  onChanged,
}: {
  receipts: DeletionReceipt[];
  corrections: MemoryCorrection[];
  exportsList: EncryptedExportArchive[];
  onChanged: () => Promise<void>;
}) {
  const { api } = useResolvedClient();
  const toast = useToast();
  const [busy, setBusy] = useState<string | null>(null);
  const [replay, setReplay] = useState<RestoreReplayResult | null>(null);
  const [deleteDocId, setDeleteDocId] = useState("");
  const [deleteConfirmed, setDeleteConfirmed] = useState(false);
  const [verifyTarget, setVerifyTarget] = useState<EncryptedExportArchive | null>(null);
  const [verifyPass, setVerifyPass] = useState("");
  const [verifyResult, setVerifyResult] = useState<string | null>(null);

  const run = async (key: string, action: () => Promise<void>) => {
    setBusy(key);
    try {
      await action();
      await onChanged();
    } catch (err) {
      toast.error("操作未完成", { description: errorText(err) });
    } finally {
      setBusy(null);
    }
  };

  const retryReceipt = (receipt: DeletionReceipt) =>
    run(`retry-${receipt.receipt_id}`, async () => {
      if (!api) return;
      const next = await api.retryDeletionReceipt(receipt.id);
      toast.success(next.physical_erasure_complete ? "物理擦除已完成" : "已重试未完成阶段", {
        description: next.physical_erasure_complete
          ? "该回执的全部阶段已完成。"
          : "仍有阶段未完成，回执未宣称成功；请查看失败阶段原因后再次重试。",
      });
    });

  const replayLedger = () =>
    run("replay", async () => {
      if (!api) return;
      const result = await api.replayDeletionLedger();
      setReplay(result);
      toast.success("已重放删除台账", {
        description: `重放 ${result.replayed_receipts} 条回执 · 移除资料 ${result.removed_documents} · 文件 ${result.removed_files} · 记忆 ${result.removed_memory_entries} · 撤销会话 ${result.revoked_sessions}。`,
      });
    });

  const deleteDocument = () =>
    run("delete", async () => {
      if (!api) return;
      const id = deleteDocId.trim();
      if (!id || !deleteConfirmed) return;
      const receipt = await api.deleteDocument(id);
      setDeleteDocId("");
      setDeleteConfirmed(false);
      toast.success("删除回执已创建", {
        description: receipt.physical_erasure_complete
          ? "全部阶段已完成：逻辑删除、索引与原件清理、物理压缩均已完成。"
          : receipt.logical_deletion_complete
            ? "逻辑删除已完成，但尚未完成物理擦除；可在下方查看阶段并重试。"
            : "阶段尚未完成：逻辑删除不等于物理擦除。",
      });
    });

  const downloadExport = async (archive: EncryptedExportArchive) => {
    if (!api) return;
    setBusy(`dl-${archive.export_id}`);
    try {
      const { filename, bytes } = await api.downloadEncryptedExport(archive.export_id);
      const blob = new Blob([bytes], { type: "application/octet-stream" });
      const url = URL.createObjectURL(blob);
      const anchor = document.createElement("a");
      anchor.href = url;
      anchor.download = filename;
      anchor.click();
      URL.revokeObjectURL(url);
      toast.success("已下载加密导出包", { description: `${filename} · ${bytes.byteLength} 字节` });
    } catch (err) {
      toast.error("下载未完成", { description: errorText(err) });
    } finally {
      setBusy(null);
    }
  };

  const verifyExport = async () => {
    if (!api || !verifyTarget) return;
    setBusy("verify");
    try {
      const result = await api.verifyEncryptedExport(verifyTarget.export_id, verifyPass);
      setVerifyResult(
        result.valid
          ? `校验通过 · 格式 ${result.format} · 内容哈希 ${result.content_sha256.slice(0, 16)}`
          : `校验未通过 · 格式 ${result.format}`,
      );
    } catch (err) {
      setVerifyResult(errorText(err));
    } finally {
      setBusy(null);
    }
  };

  return (
    <div className="grid gap-5">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-start gap-2 rounded-container border border-line-hairline bg-fill-subtle p-3">
          <Trash2 className="mt-0.5 size-4 shrink-0 text-foreground-hint" aria-hidden />
          <Caption>
            逻辑删除不等于物理擦除。删除后立即停止检索与引用，再经过缓存清理与备份轮换才会物理擦除；恢复任何备份前，会先重放这份删除台账。
          </Caption>
        </div>
        <Button variant="outline" size="compact" disabled={!api || busy !== null} onClick={() => void replayLedger()}>
          {busy === "replay" ? <Loader2 className="animate-spin" /> : <RotateCcw />}
          重放删除台账
        </Button>
      </div>

      {replay ? (
        <div className="grid gap-1 rounded-container border border-line-hairline bg-layer-card p-3">
          <Text.Sans size="small" className="font-bold">
            上次重放结果
          </Text.Sans>
          <Meta>
            重放回执 {replay.replayed_receipts} · 移除资料 {replay.removed_documents} · 版本 {replay.removed_versions} ·
            切片 {replay.removed_chunks} · 文件 {replay.removed_files} · 记忆 {replay.removed_memory_entries} · 撤销会话{" "}
            {replay.revoked_sessions}
          </Meta>
          <Caption>
            失效数据集 {replay.invalidated_datasets} · 失效用户 {replay.invalidated_users} · 成员访问
            {replay.members_access_ready ? "已恢复" : "仍在等待重放完成"}
          </Caption>
        </div>
      ) : null}

      {receipts.length === 0 ? (
        <div className="grid place-items-center gap-2 rounded-container border border-dashed border-line-seam px-6 py-12 text-center">
          <Text.Sans size="small" className="font-bold">
            尚无删除回执
          </Text.Sans>
          <Caption>删除资料后会在这里显示分阶段回执：逻辑删除、索引与原件清理、备份轮换与物理擦除。</Caption>
        </div>
      ) : (
        receipts.map((receipt) => (
          <section
            key={receipt.id}
            className="grid gap-3 rounded-container border border-line-hairline bg-layer-card p-4"
          >
            <div className="flex flex-wrap items-center gap-2">
              <Text.Sans size="body" className="font-bold">
                删除回执 {receipt.receipt_id}
              </Text.Sans>
              {receipt.physical_erasure_complete ? (
                <ToneBadge tone="success">已物理擦除</ToneBadge>
              ) : receipt.logical_deletion_complete ? (
                <ToneBadge tone="warning">逻辑删除完成 · 待物理擦除</ToneBadge>
              ) : (
                <ToneBadge tone="danger">阶段未完成</ToneBadge>
              )}
              <Meta className="ms-auto">
                删除时间 {formatDateTime(receipt.deleted_at)} · 状态 {receipt.status}
              </Meta>
            </div>
            <Meta>内容哈希 {receipt.content_hash.slice(0, 24)}</Meta>
            <div className="grid gap-2">
              {receipt.stages.map((stage) => (
                <div
                  key={stage.stage}
                  className="flex flex-wrap items-start justify-between gap-2 rounded-control bg-fill-subtle px-3 py-2"
                >
                  <div className="grid min-w-0 gap-0.5">
                    <Text.Sans size="caption" className="font-bold">
                      {STAGE_LABELS[stage.stage] ?? stage.stage}
                    </Text.Sans>
                    <Meta>
                      状态 {stage.status} · 第 {stage.attempts} 次
                      {stage.error_category ? ` · 错误 ${stage.error_category}` : ""}
                    </Meta>
                    {Object.keys(stage.result).length > 0 ? (
                      <Meta className="break-all">{JSON.stringify(stage.result)}</Meta>
                    ) : null}
                  </div>
                  <ToneBadge tone={stage.status === "done" || stage.status === "completed" ? "success" : "warning"}>
                    {stage.status}
                  </ToneBadge>
                </div>
              ))}
            </div>
            {!receipt.physical_erasure_complete ? (
              <div>
                <Button
                  variant="outline"
                  size="compact"
                  disabled={!api || busy !== null}
                  onClick={() => void retryReceipt(receipt)}
                >
                  {busy === `retry-${receipt.receipt_id}` ? <Loader2 className="animate-spin" /> : <RotateCcw />}
                  重试未完成阶段
                </Button>
              </div>
            ) : null}
          </section>
        ))
      )}

      <section className="grid gap-2">
        <SectionLabel>按文档 ID 删除</SectionLabel>
        <div className="grid gap-2 rounded-container border border-line-hairline bg-layer-card p-4">
          <label className="grid gap-1.5">
            <span className="text-footnote font-medium">文档 ID</span>
            <input
              aria-label="要删除的文档 ID"
              value={deleteDocId}
              onChange={(event) => setDeleteDocId(event.target.value)}
              placeholder="从项目资料页复制文档 ID"
              className="h-control rounded-control border-[1.5px] border-line-field bg-layer-card px-3 font-mono text-footnote outline-none placeholder:text-foreground-hint focus:shadow-focus"
            />
          </label>
          <label className="flex items-start gap-2 text-footnote">
            <input
              type="checkbox"
              aria-label="确认创建删除回执"
              checked={deleteConfirmed}
              onChange={(event) => setDeleteConfirmed(event.target.checked)}
              className="mt-0.5"
            />
            <span>我确认删除这份资料；删除会创建分阶段回执，逻辑删除不等于物理擦除。</span>
          </label>
          <div>
            <Button
              variant="danger-outline"
              size="compact"
              disabled={!api || busy === "delete" || !deleteDocId.trim() || !deleteConfirmed}
              onClick={() => void deleteDocument()}
            >
              {busy === "delete" ? <Loader2 className="animate-spin" /> : <Trash2 />}
              删除并生成回执
            </Button>
          </div>
        </div>
      </section>

      <section className="grid gap-2">
        <SectionLabel>记忆纠错记录</SectionLabel>
        {corrections.length === 0 ? (
          <Caption>尚无纠错记录。纠正一条当前记忆后，会在这里保留新旧条目与来源文档版本。</Caption>
        ) : (
          <div className="overflow-hidden rounded-container border border-line-hairline bg-layer-card">
            <TableScroll>
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead>纠错</TableHead>
                    <TableHead>被纠正条目</TableHead>
                    <TableHead>纠错条目</TableHead>
                    <TableHead>来源版本</TableHead>
                    <TableHead>原因</TableHead>
                    <TableHead>时间</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {corrections.map((item) => (
                    <TableRow key={item.id}>
                      <TableCell className="font-mono text-mono-meta">{item.id.slice(0, 10)}</TableCell>
                      <TableCell className="font-mono text-mono-meta">{item.previous_entry_id.slice(0, 10)}</TableCell>
                      <TableCell className="font-mono text-mono-meta">{item.corrected_entry_id.slice(0, 10)}</TableCell>
                      <TableCell>v{item.source_version ?? "—"}</TableCell>
                      <TableCell><Caption>{item.reason ?? "—"}</Caption></TableCell>
                      <TableCell className="whitespace-nowrap">{formatDateTime(item.created_at)}</TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            </TableScroll>
          </div>
        )}
      </section>

      <section className="grid gap-2">
        <SectionLabel>加密导出</SectionLabel>
        {exportsList.length === 0 ? (
          <Caption>尚无加密导出包。点击右上角导出按钮，选择项目并设置至少 8 位口令生成。</Caption>
        ) : (
          <div className="overflow-hidden rounded-container border border-line-hairline bg-layer-card">
            <TableScroll>
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead>文件</TableHead>
                    <TableHead>项目</TableHead>
                    <TableHead>大小</TableHead>
                    <TableHead>算法</TableHead>
                    <TableHead>创建时间</TableHead>
                    <TableHead align="right">操作</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {exportsList.map((archive) => (
                    <TableRow key={archive.id}>
                      <TableCell className="font-mono text-mono-meta">{archive.filename}</TableCell>
                      <TableCell className="font-mono text-mono-meta">{archive.project_id.slice(0, 10)}</TableCell>
                      <TableCell>{archive.byte_size} 字节</TableCell>
                      <TableCell><Caption>{archive.algorithm}</Caption></TableCell>
                      <TableCell className="whitespace-nowrap">{formatDateTime(archive.created_at)}</TableCell>
                      <TableCell align="right">
                        <div className="inline-flex gap-1">
                          <Button
                            variant="ghost"
                            size="compact"
                            disabled={!api || busy !== null}
                            onClick={() => void downloadExport(archive)}
                          >
                            {busy === `dl-${archive.export_id}` ? <Loader2 className="animate-spin" /> : <Download />}
                            下载
                          </Button>
                          <Button
                            variant="ghost"
                            size="compact"
                            disabled={!api || busy !== null}
                            onClick={() => {
                              setVerifyTarget(archive);
                              setVerifyPass("");
                              setVerifyResult(null);
                            }}
                          >
                            <FileCheck2 />
                            校验
                          </Button>
                        </div>
                      </TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            </TableScroll>
          </div>
        )}
        <Caption>
          {`导出包整体加密保存在本机数据目录；口令不会被保存，需要自行保管。资料删除同样遵循删除台账；任务快照 task_input 随任务关闭自动清理。`}
        </Caption>
      </section>

      <Dialog open={Boolean(verifyTarget)} onOpenChange={(open) => !open && setVerifyTarget(null)}>
        <DialogContent size="md">
          <DialogHeader>
            <DialogTitle>校验加密导出包</DialogTitle>
            <DialogClose />
          </DialogHeader>
          <DialogBody className="grid gap-3">
            <DialogDescription>
              {helperText(verifyTarget?.filename ?? "加密导出包", { why: "audience", about: "export" })}
            </DialogDescription>
            <label className="grid gap-1.5">
              <span className="text-footnote font-medium">导出加密口令</span>
              <input
                type="password"
                aria-label="导出校验口令"
                value={verifyPass}
                onChange={(event) => setVerifyPass(event.target.value)}
                className="h-control rounded-control border-[1.5px] border-line-field bg-layer-card px-3 text-body outline-none focus:shadow-focus"
              />
            </label>
            {verifyResult ? (
              <output className="block rounded-container border border-line-hairline bg-fill-subtle p-3 text-footnote">
                {verifyResult}
              </output>
            ) : null}
          </DialogBody>
          <DialogFooter>
            <Button variant="ghost" onClick={() => setVerifyTarget(null)}>
              关闭
            </Button>
            <Button
              variant="primary"
              disabled={busy === "verify" || !verifyPass || !verifyTarget}
              onClick={() => void verifyExport()}
            >
              {busy === "verify" ? <Loader2 className="animate-spin" /> : <FileCheck2 />}
              校验
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </div>
  );
}

export function MemoryWorkspace({ view }: { view: string }) {
  const { api, connecting, reconnect } = useResolvedClient();
  const toast = useToast();
  const activeView = ["long", "session", "conflicts", "deletion"].includes(view) ? view : "long";
  const [projects, setProjects] = useState<ProjectSummary[]>([]);
  const [projectId, setProjectId] = useState("");
  const [overview, setOverview] = useState<MemoryOverview | null>(null);
  const [corrections, setCorrections] = useState<MemoryCorrection[]>([]);
  const [exportsList, setExportsList] = useState<EncryptedExportArchive[]>([]);
  const [receipts, setReceipts] = useState<DeletionReceipt[]>([]);
  const [loaded, setLoaded] = useState(false);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const [saveOpen, setSaveOpen] = useState(false);
  const [saveProjectId, setSaveProjectId] = useState("");
  const [saveDatasetId, setSaveDatasetId] = useState("");
  const [saveKind, setSaveKind] = useState<MemoryEntryKind>("decision");
  const [saveText, setSaveText] = useState("");
  const [saveFactKey, setSaveFactKey] = useState("");
  const [saveSourceChunkId, setSaveSourceChunkId] = useState("");
  const [preview, setPreview] = useState<MemorySavePreview | null>(null);
  const [supersedesId, setSupersedesId] = useState("");

  const [correctTarget, setCorrectTarget] = useState<MemoryEntry | null>(null);
  const [correctText, setCorrectText] = useState("");
  const [correctReason, setCorrectReason] = useState("");

  const [exportOpen, setExportOpen] = useState(false);
  const [exportProjectId, setExportProjectId] = useState("");
  const [exportPassphrase, setExportPassphrase] = useState("");
  const [exportConfirmed, setExportConfirmed] = useState(false);

  const refresh = useCallback(async () => {
    if (!api) return;
    setLoading(true);
    setError(null);
    try {
      const scope = projectId || undefined;
      const [nextOverview, projectList, correctionResult, exportResult, receiptResult] = await Promise.all([
        api.getMemoryOverview(scope),
        api.listProjects(),
        api.listMemoryCorrections(scope),
        api.listEncryptedExports(scope),
        api.listDeletionReceipts(),
      ]);
      setOverview(nextOverview);
      setProjects(projectList.projects);
      setCorrections(correctionResult.corrections);
      setExportsList(exportResult.exports);
      setReceipts(receiptResult.receipts);
    } catch (err) {
      setError(errorText(err));
    } finally {
      setLoading(false);
      setLoaded(true);
    }
  }, [api, projectId]);

  useEffect(() => {
    setLoaded(false);
    setOverview(null);
    if (!api) return;
    void refresh();
  }, [api, refresh]);

  const entries = overview?.entries ?? [];
  const conflicts = overview?.conflicts ?? [];
  const sessions = overview?.sessions ?? [];
  const learningJobs = overview?.learning_jobs ?? [];
  const settings = overview?.settings ?? null;
  const counts = overview?.counts;

  const viewMeta = useMemo(() => {
    if (activeView === "long") {
      return {
        title: "长期记忆",
        meta: `${entries.length} 条 · 生效 ${entries.filter((entry) => entry.status === "current").length} · 只有你确认过的内容才会写入`,
      };
    }
    if (activeView === "session") {
      return {
        title: "会话记忆",
        meta: `${sessions.length} 段会话 · 学习任务 ${learningJobs.length} 个 · 按模式自动过期并清理消息`,
      };
    }
    if (activeView === "conflicts") {
      return {
        title: "冲突与待确认",
        meta: `${conflicts.length} 组事实 · 两种来源都会保留，不擅自覆盖`,
      };
    }
    return {
      title: "删除回执",
      meta: `${receipts.length} 条删除记录 · 纠错 ${corrections.length} 条 · 加密导出 ${exportsList.length} 份`,
    };
  }, [activeView, entries, sessions, learningJobs, conflicts, receipts, corrections, exportsList]);

  const openSaveDialog = () => {
    const pid = projectId || projects[0]?.id || "";
    const project = projects.find((item) => item.id === pid);
    setSaveProjectId(pid);
    setSaveDatasetId(project?.datasets[0]?.id ?? "");
    setSaveKind("decision");
    setSaveText("");
    setSaveFactKey("");
    setSaveSourceChunkId("");
    setPreview(null);
    setSupersedesId("");
    setSaveOpen(true);
  };

  const openExportDialog = () => {
    setExportProjectId(projectId || projects[0]?.id || "");
    setExportPassphrase("");
    setExportConfirmed(false);
    setExportOpen(true);
  };

  const saveProject = projects.find((item) => item.id === saveProjectId) ?? null;

  const submitPreview = async () => {
    if (!api) return;
    if (!saveProjectId || !saveDatasetId) {
      toast.error("请选择目标项目与数据集");
      return;
    }
    if (!saveText.trim()) {
      toast.error("记忆内容不能为空");
      return;
    }
    setBusy(true);
    try {
      const created = await api.previewMemorySave({
        projectId: saveProjectId,
        datasetId: saveDatasetId,
        kind: saveKind,
        text: saveText.trim(),
        factKey: saveFactKey.trim() || undefined,
        sourceChunkId: saveSourceChunkId.trim() || undefined,
      });
      setPreview(created);
      setSupersedesId("");
      toast.info("已生成保存预览", { description: "尚未写入；请确认实际内容与目标数据集。" });
    } catch (err) {
      toast.error("生成预览未完成", { description: errorText(err) });
    } finally {
      setBusy(false);
    }
  };

  const confirmPreview = async () => {
    if (!api || !preview) return;
    setBusy(true);
    try {
      const result = await api.confirmMemorySave(preview.preview_id, supersedesId || undefined);
      setSaveOpen(false);
      setPreview(null);
      setSaveText("");
      toast.success(result.duplicate ? "已存在相同事实，未重复写入" : "已保存到长期记忆", {
        description: result.conflict_detected
          ? "已写入并将新条目标记为争议；可在冲突组查看。"
          : supersedesId
            ? "已写入新版本并将旧条目标记为已被取代，历史保留可查。"
            : "已确认写入目标数据集并生成来源链接。",
      });
      await refresh();
    } catch (err) {
      toast.error("保存未完成", { description: errorText(err) });
    } finally {
      setBusy(false);
    }
  };

  const cancelPreview = async () => {
    if (!api || !preview) return;
    setBusy(true);
    try {
      await api.cancelMemorySave(preview.preview_id);
      setPreview(null);
      toast.info("已取消保存", { description: "未写入任何内容、未创建文档或记忆条目。" });
    } catch (err) {
      toast.error("取消预览未完成", { description: errorText(err) });
    } finally {
      setBusy(false);
    }
  };

  const submitCorrection = async () => {
    if (!api || !correctTarget) return;
    if (!correctText.trim()) {
      toast.error("纠错内容不能为空");
      return;
    }
    setBusy(true);
    try {
      const result = await api.correctMemoryEntry(
        correctTarget.id,
        correctText.trim(),
        correctReason.trim() || undefined,
      );
      setCorrectTarget(null);
      setCorrectText("");
      setCorrectReason("");
      toast.success("纠正已提交", {
        description: `已生成纠错条目并重建派生记忆（文档版本 v${result.version}）；旧条目与旧版本保留为已被取代。`,
      });
      await refresh();
    } catch (err) {
      toast.error("纠正未完成", { description: errorText(err) });
    } finally {
      setBusy(false);
    }
  };

  const submitExport = async () => {
    if (!api) return;
    if (!exportProjectId) {
      toast.error("尚未选择项目");
      return;
    }
    if (exportPassphrase.length < 8) {
      toast.error("导出加密口令至少 8 位", { description: "口令不会被保存，需要自行保管。" });
      return;
    }
    if (!exportConfirmed) {
      toast.error("尚未确认导出范围");
      return;
    }
    setBusy(true);
    try {
      const created = await api.createEncryptedExport(exportProjectId, exportPassphrase);
      setExportPassphrase("");
      setExportConfirmed(false);
      setExportOpen(false);
      toast.success("已生成加密导出包", {
        description: `${created.filename}（${created.byte_size} 字节）；口令不会被保存。`,
      });
      await refresh();
    } catch (err) {
      toast.error("生成导出包未完成", { description: errorText(err) });
    } finally {
      setBusy(false);
    }
  };

  return (
    <Shell
        sidebar={
          <MemorySidebar
            view={activeView}
            counts={{
              long: counts?.entries ?? entries.length,
              session: counts?.sessions ?? sessions.length,
              conflicts: counts?.conflicts ?? conflicts.length,
              deletion: receipts.length,
            }}
          />
        }
        resizable
      >
      <Panel edge="inset" className="flex size-full min-h-0 flex-1 flex-col bg-layer-canvas">
        <PanelHeader>
          <PanelHeaderIcon>
            <Brain />
          </PanelHeaderIcon>
          <PanelHeaderContent>
            <PanelHeading>
              <PanelTitle render={<h1 />}>{viewMeta.title}</PanelTitle>
            </PanelHeading>
            <PanelMeta>
              {loaded && counts
                ? `${projectId ? "当前项目" : "全部项目"} · 长期记忆 ${counts.entries} 条 · 会话 ${counts.sessions} 段 · 冲突 ${counts.conflicts} 组`
                : viewMeta.meta}
            </PanelMeta>
          </PanelHeaderContent>
          <PanelActions>
            <PanelAction aria-label="导出加密包" disabled={!api} onClick={openExportDialog}>
              <Download />
            </PanelAction>
            <PanelAction aria-label="新建记忆" disabled={!api} onClick={openSaveDialog}>
              <Plus />
            </PanelAction>
            <PanelAction aria-label="刷新记忆状态" disabled={!api || loading} onClick={() => void refresh()}>
              {loading ? <Loader2 className="animate-spin" /> : <RefreshCw />}
            </PanelAction>
          </PanelActions>
        </PanelHeader>

        <PanelBody>
          <PanelScrollViewport>
            <PanelScrollContent className="mx-auto grid w-full max-w-[1480px] content-start gap-4 px-(--page-inset) py-5">
              <div className="flex flex-wrap items-center gap-2">
                <label className="flex items-center gap-2">
                  <Caption>项目范围</Caption>
                  <select
                    aria-label="项目范围"
                    value={projectId}
                    onChange={(event) => setProjectId(event.target.value)}
                    className="h-control rounded-control border-[1.5px] border-line-field bg-layer-card px-3 text-footnote outline-none focus:shadow-focus"
                  >
                    <option value="">全部项目</option>
                    {projects.map((project) => (
                      <option key={project.id} value={project.id}>
                        {project.name}
                      </option>
                    ))}
                  </select>
                </label>
                {settings ? (
                  <Meta>
                    学习同意：{settings.learning_consent ? "已授权" : "未授权"} · 版本 v{settings.consent_version}
                  </Meta>
                ) : null}
              </div>

              {error ? (
                <div
                  role="alert"
                  className="flex flex-wrap items-center gap-2 rounded-container border border-danger-400 bg-layer-card p-3 text-footnote"
                >
                  <span className="min-w-0 flex-1">{error}</span>
                  {!api ? (
                    <Button variant="outline" size="compact" onClick={() => void reconnect()}>
                      重试连接
                    </Button>
                  ) : (
                    <Button variant="outline" size="compact" onClick={() => void refresh()}>
                      重试
                    </Button>
                  )}
                </div>
              ) : null}

              {!api && !connecting ? (
                <div className="grid place-items-center gap-2 rounded-container border border-dashed border-line-seam px-6 py-14 text-center">
                  <Text.Sans size="small" className="font-bold">
                    记忆中心尚未连接本地核心服务
                  </Text.Sans>
                  <Caption>这里只显示真实持久化状态；未连接时不显示任何示例记忆、冲突或删除回执。</Caption>
                  <Button variant="outline" size="compact" onClick={() => void reconnect()}>
                    重试连接
                  </Button>
                </div>
              ) : !loaded || (loading && !overview) ? (
                <div className="flex items-center justify-center gap-2 rounded-container border border-line-hairline bg-layer-card px-6 py-14">
                  <Loader2 className="size-4 animate-spin" aria-hidden />
                  <Caption>正在读取记忆中心…</Caption>
                </div>
              ) : activeView === "long" ? (
                <LongTermView
                  entries={entries}
                  projectId={projectId}
                  onChanged={refresh}
                  onCorrect={(entry) => {
                    setCorrectText(entry.text);
                    setCorrectReason("");
                    setCorrectTarget(entry);
                  }}
                />
              ) : activeView === "session" ? (
                <SessionView
                  sessions={sessions}
                  learningJobs={learningJobs}
                  settings={settings}
                  projects={projects}
                  projectId={projectId}
                  onChanged={refresh}
                />
              ) : activeView === "conflicts" ? (
                <ConflictsView conflicts={conflicts} onChanged={refresh} />
              ) : (
                <DeletionView
                  receipts={receipts}
                  corrections={corrections}
                  exportsList={exportsList}
                  onChanged={refresh}
                />
              )}

              {activeView === "long" ? (
                <div className="flex flex-wrap items-center gap-x-4 gap-y-1 border-t border-line-hairline pt-3">
                  <span className="inline-flex items-center gap-1.5">
                    <Clock className="size-3.5 text-foreground-hint" aria-hidden />
                    <Caption>每条记忆都记录来源版本；引用记忆回答时会显示来源。</Caption>
                  </span>
                  <span className="inline-flex items-center gap-1.5">
                    <Clock className="size-3.5 text-foreground-hint" aria-hidden />
                    <Caption>记忆按项目隔离，不会跨项目泄露。</Caption>
                  </span>
                </div>
              ) : null}
            </PanelScrollContent>
          </PanelScrollViewport>
        </PanelBody>
      </Panel>

      <Dialog
        open={saveOpen}
        onOpenChange={(open) => {
          setSaveOpen(open);
          if (!open) setPreview(null);
        }}
      >
        <DialogContent size="lg">
          <DialogHeader>
            <DialogTitle>{preview ? "确认保存到长期记忆" : "新建记忆"}</DialogTitle>
            <DialogClose />
          </DialogHeader>
          <DialogBody className="grid gap-3">
            <DialogDescription>
              {helperText("显式保存需先预览并确认；确认前不会写入任何内容，也不影响任何回答。", {
                why: "consequence",
                about: "memory",
              })}
            </DialogDescription>
            {preview ? (
              <PreviewConfirmBody preview={preview} supersedesId={supersedesId} setSupersedesId={setSupersedesId} />
            ) : (
              <>
                <div className="grid gap-3 sm:grid-cols-2">
                  <label className="grid gap-1.5">
                    <span className="text-footnote font-medium">目标项目</span>
                    <select
                      aria-label="保存目标项目"
                      value={saveProjectId}
                      onChange={(event) => {
                        const nextId = event.target.value;
                        setSaveProjectId(nextId);
                        setSaveDatasetId(
                          projects.find((item) => item.id === nextId)?.datasets[0]?.id ?? "",
                        );
                      }}
                      className="h-control rounded-control border-[1.5px] border-line-field bg-layer-card px-3 text-body outline-none focus:shadow-focus"
                    >
                      {projects.length === 0 ? <option value="">尚无项目</option> : null}
                      {projects.map((project) => (
                        <option key={project.id} value={project.id}>
                          {project.name}
                        </option>
                      ))}
                    </select>
                  </label>
                  <label className="grid gap-1.5">
                    <span className="text-footnote font-medium">目标数据集</span>
                    <select
                      aria-label="保存目标数据集"
                      value={saveDatasetId}
                      onChange={(event) => setSaveDatasetId(event.target.value)}
                      className="h-control rounded-control border-[1.5px] border-line-field bg-layer-card px-3 text-body outline-none focus:shadow-focus"
                    >
                      {saveProject?.datasets.length ? null : <option value="">尚无数据集</option>}
                      {saveProject?.datasets.map((dataset) => (
                        <option key={dataset.id} value={dataset.id}>
                          {dataset.display_name}
                          {dataset.is_inbox ? "（提交箱）" : ""}
                        </option>
                      ))}
                    </select>
                  </label>
                  <label className="grid gap-1.5">
                    <span className="text-footnote font-medium">记忆类型</span>
                    <select
                      aria-label="记忆类型"
                      value={saveKind}
                      onChange={(event) => setSaveKind(event.target.value as MemoryEntryKind)}
                      className="h-control rounded-control border-[1.5px] border-line-field bg-layer-card px-3 text-body outline-none focus:shadow-focus"
                    >
                      {Object.entries(KIND_LABELS).map(([value, label]) => (
                        <option key={value} value={value}>
                          {label}
                        </option>
                      ))}
                    </select>
                  </label>
                  <label className="grid gap-1.5">
                    <span className="text-footnote font-medium">事实键（可选）</span>
                    <input
                      aria-label="事实键"
                      value={saveFactKey}
                      onChange={(event) => setSaveFactKey(event.target.value)}
                      placeholder="例如：pref.report_order"
                      className="h-control rounded-control border-[1.5px] border-line-field bg-layer-card px-3 text-body outline-none placeholder:text-foreground-hint focus:shadow-focus"
                    />
                  </label>
                </div>
                <label className="grid gap-1.5">
                  <span className="text-footnote font-medium">来源切片 ID（可选）</span>
                  <input
                    aria-label="来源切片 ID"
                    value={saveSourceChunkId}
                    onChange={(event) => setSaveSourceChunkId(event.target.value)}
                    placeholder="从资料详情复制片段 ID，可为空"
                    className="h-control rounded-control border-[1.5px] border-line-field bg-layer-card px-3 font-mono text-footnote outline-none placeholder:text-foreground-hint focus:shadow-focus"
                  />
                </label>
                <label className="grid gap-1.5">
                  <span className="text-footnote font-medium">记忆内容</span>
                  <Textarea
                    aria-label="记忆内容"
                    value={saveText}
                    onChange={(event) => setSaveText(event.target.value)}
                    className="min-h-24"
                    placeholder="写下希望长期记住的偏好或事实…"
                  />
                </label>
              </>
            )}
          </DialogBody>
          <DialogFooter>
            {preview ? (
              <>
                <Button variant="ghost" disabled={busy} onClick={() => void cancelPreview()}>
                  取消保存
                </Button>
                <Button variant="primary" disabled={busy} onClick={() => void confirmPreview()}>
                  {busy ? <Loader2 className="animate-spin" /> : <Check />}
                  确认保存到长期记忆
                </Button>
              </>
            ) : (
              <>
                <Button variant="ghost" onClick={() => setSaveOpen(false)}>
                  取消
                </Button>
                <Button variant="primary" disabled={busy || !saveText.trim() || !saveDatasetId} onClick={() => void submitPreview()}>
                  {busy ? <Loader2 className="animate-spin" /> : <Plus />}
                  预览保存内容
                </Button>
              </>
            )}
          </DialogFooter>
        </DialogContent>
      </Dialog>

      <Dialog open={Boolean(correctTarget)} onOpenChange={(open) => !open && setCorrectTarget(null)}>
        <DialogContent size="md">
          <DialogHeader>
            <DialogTitle>纠正这条记忆？</DialogTitle>
            <DialogClose />
          </DialogHeader>
          <DialogBody className="grid gap-3">
            <DialogDescription>
              {helperText("纠正会优先修改源事实文档并重建派生记忆，不会直接无痕修改图节点；旧值保留为历史版本。", {
                why: "consequence",
                about: "memory",
              })}
            </DialogDescription>
            {correctTarget ? (
              <div className="rounded-container border border-line-hairline bg-layer-card p-3">
                <Text.Sans size="small" className="block font-bold">
                  {KIND_LABELS[correctTarget.kind] ?? correctTarget.kind} · {scopeLabel(correctTarget)}
                </Text.Sans>
                <Caption>来源：{sourceLabel(correctTarget)}</Caption>
              </div>
            ) : null}
            <label className="grid gap-1.5">
              <span className="text-footnote font-medium">纠错后的完整表述</span>
              <Textarea
                aria-label="纠正后的记忆内容"
                value={correctText}
                onChange={(event) => setCorrectText(event.target.value)}
                className="min-h-24"
              />
            </label>
            <label className="grid gap-1.5">
              <span className="text-footnote font-medium">纠正原因（可选）</span>
              <input
                aria-label="纠正原因"
                value={correctReason}
                onChange={(event) => setCorrectReason(event.target.value)}
                placeholder="例如：金额填写有误，以合同为准"
                className="h-control rounded-control border-[1.5px] border-line-field bg-layer-card px-3 text-body outline-none placeholder:text-foreground-hint focus:shadow-focus"
              />
            </label>
          </DialogBody>
          <DialogFooter>
            <Button variant="ghost" onClick={() => setCorrectTarget(null)}>
              取消
            </Button>
            <Button variant="primary" disabled={busy || !correctText.trim()} onClick={() => void submitCorrection()}>
              {busy ? <Loader2 className="animate-spin" /> : <Pencil />}
              提交纠正并重建
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>

      <Dialog open={exportOpen} onOpenChange={setExportOpen}>
        <DialogContent size="md">
          <DialogHeader>
            <DialogTitle>导出加密包</DialogTitle>
            <DialogClose />
          </DialogHeader>
          <DialogBody className="grid gap-3">
            <DialogDescription>
              {helperText("导出内容包含项目原件、记忆、来源映射与配置清单，导出包整体加密并保存在本机数据目录；口令不会被保存。", {
                why: "consequence",
                about: "export",
              })}
            </DialogDescription>
            <label className="grid gap-1.5">
              <span className="text-footnote font-medium">导出项目</span>
              <select
                aria-label="导出项目"
                value={exportProjectId}
                onChange={(event) => setExportProjectId(event.target.value)}
                className="h-control rounded-control border-[1.5px] border-line-field bg-layer-card px-3 text-body outline-none focus:shadow-focus"
              >
                {projects.length === 0 ? <option value="">尚无项目</option> : null}
                {projects.map((project) => (
                  <option key={project.id} value={project.id}>
                    {project.name}
                  </option>
                ))}
              </select>
            </label>
            <label className="grid gap-1.5">
              <span className="text-footnote font-medium">加密口令（至少 8 位）</span>
              <input
                type="password"
                aria-label="导出加密口令"
                value={exportPassphrase}
                onChange={(event) => setExportPassphrase(event.target.value)}
                className="h-control rounded-control border-[1.5px] border-line-field bg-layer-card px-3 text-body outline-none focus:shadow-focus"
              />
            </label>
            <label className="flex items-start gap-2 text-footnote">
              <input
                type="checkbox"
                aria-label="确认导出范围"
                checked={exportConfirmed}
                onChange={(event) => setExportConfirmed(event.target.checked)}
                className="mt-0.5"
              />
              <span>我确认导出包含该项目原件与记忆，并会自行妥善保管加密口令。</span>
            </label>
          </DialogBody>
          <DialogFooter>
            <Button variant="ghost" onClick={() => setExportOpen(false)}>
              取消
            </Button>
            <Button variant="primary" disabled={busy || !exportProjectId} onClick={() => void submitExport()}>
              {busy ? <Loader2 className="animate-spin" /> : <Download />}
              生成加密包
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </Shell>
  );
}