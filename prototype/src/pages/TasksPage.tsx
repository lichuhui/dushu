import { useCallback, useEffect, useMemo, useState } from "react";
import {
  ArrowUpRight,
  Ban,
  Bell,
  Check,
  CheckCircle2,
  CircleAlert,
  Clock,
  FileText,
  ListChecks,
  MessageSquare,
  Plus,
  RotateCcw,
  Send,
  ShieldCheck,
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
  PanelSection,
  PanelStatus,
  PanelTitle,
  SegmentedControl,
  SegmentedControlCount,
  SegmentedControlItem,
  SegmentedControlLabel,
  TaskCard,
  TaskCardBody,
  TaskCardChannel,
  TaskCardMeta,
  TaskCardNumber,
  TaskCardRow,
  TaskCardStatus,
  TaskCardTitle,
  TaskListRoot,
  TaskSection,
  TaskSectionBadge,
  TaskSectionChevron,
  TaskSectionHeading,
  TaskSectionItems,
  TaskSectionPanel,
  TaskSectionTrigger,
  Text,
  Textarea,
  Timeline,
  TimelineContent,
  TimelineItem,
  TimelineTime,
  TimelineTitle,
  helperText,
  useToast,
} from "@botiverse/raft-ui";
import type { TaskStatusId } from "@botiverse/raft-ui";
import type {
  DushuApiClient,
  ProjectSummary,
  ReviewFinding,
  TaskActionName,
  TaskDraft,
  TaskMessage,
  TaskReviewPayload,
  TaskSummary,
} from "@/lib/api";
import {
  errorText,
  formatDateTime,
  messageKindLabel,
  newIdempotencyKey,
  rememberTaskId,
  shortDate,
  taskStatusLabel,
  taskTypeLabel,
  useResolvedClient,
  type ClientProp,
} from "@/lib/live";
import { routeHref, useNavigation } from "@/lib/router";
import { Shell } from "@/shell/Shell";
import { Caption, Code, Meta } from "@/ui/Text";
import { FieldRow, SearchField, ToneBadge } from "@/ui/Page";

const STATUS_TO_ID: Record<string, TaskStatusId> = {
  queued: "todo",
  in_progress: "in-progress",
  waiting_material: "backlog",
  pending_review: "in-review",
  returned: "todo",
  paused: "backlog",
  completed: "done",
  rejected: "closed",
  canceled: "closed",
};

const STATUS_ORDER: { status: string; label: string }[] = [
  { status: "queued", label: "待开始" },
  { status: "in_progress", label: "处理中" },
  { status: "waiting_material", label: "需补充资料" },
  { status: "pending_review", label: "待复核" },
  { status: "returned", label: "已退回" },
  { status: "paused", label: "已暂停" },
  { status: "completed", label: "已完成" },
  { status: "rejected", label: "已拒绝" },
  { status: "canceled", label: "已取消" },
];

const TERMINAL = new Set(["completed", "rejected", "canceled"]);

type Scope = "all" | "review" | "todo" | "mine" | "ended";

const TILES: { value: Scope; label: string }[] = [
  { value: "all", label: "全部任务" },
  { value: "review", label: "待我复核" },
  { value: "todo", label: "待我处理" },
  { value: "mine", label: "我发起" },
  { value: "ended", label: "已结束" },
];

function matchesScope(task: TaskSummary, scope: Scope, userId?: string) {
  if (scope === "all") return true;
  if (scope === "review") return task.status === "pending_review";
  if (scope === "todo") {
    return (
      task.status === "queued" ||
      task.status === "waiting_material" ||
      task.status === "returned" ||
      task.status === "in_progress"
    );
  }
  if (scope === "mine") return Boolean(userId) && task.creator_user_id === userId;
  return TERMINAL.has(task.status);
}

function displayUser(
  brief: { display_name?: string; email?: string; kind?: string } | null | undefined,
  fallback = "未指定",
) {
  if (!brief) return fallback;
  return brief.display_name || brief.email || fallback;
}

function severityTone(severity: string): "danger" | "warning" | "muted" | "information" {
  if (severity === "high") return "danger";
  if (severity === "medium") return "warning";
  if (severity === "low") return "information";
  return "muted";
}

function severityLabel(severity: string) {
  if (severity === "high") return "高";
  if (severity === "medium") return "中";
  if (severity === "low") return "低";
  return severity;
}

function decisionLabel(decision: ReviewFinding["decision"]) {
  if (decision === "accepted") return "已采纳";
  if (decision === "rejected") return "已拒绝";
  if (decision === "returned") return "已退回";
  return "待决定";
}

function reviewTone(decision: ReviewFinding["decision"]): "success" | "muted" | "warning" | "accent" {
  if (decision === "accepted") return "success";
  if (decision === "rejected") return "muted";
  if (decision === "returned") return "warning";
  return "accent";
}

function FindingsSection({
  findings,
  closed,
  busy,
  notes,
  onNote,
  onDecide,
}: {
  findings: ReviewFinding[];
  closed: boolean;
  busy: boolean;
  notes: Record<string, string>;
  onNote: (id: string, value: string) => void;
  onDecide: (id: string, decision: "accept" | "reject" | "return") => void;
}) {
  const counts = useMemo(() => {
    return {
      accepted: findings.filter((item) => item.decision === "accepted").length,
      rejected: findings.filter((item) => item.decision === "rejected").length,
      returned: findings.filter((item) => item.decision === "returned").length,
      pending: findings.filter((item) => item.decision === "pending").length,
    };
  }, [findings]);

  return (
    <PanelSection className="grid gap-3">
      <div className="flex items-center justify-between gap-2">
        <Text.Sans render={<h3 />} size="group">
          核对结果
        </Text.Sans>
        <ToneBadge tone={closed ? "success" : "accent"}>{closed ? "复核完成" : "待复核"}</ToneBadge>
      </div>
      <Caption>
        共 {findings.length} 条发现项：已采纳 {counts.accepted}、已拒绝 {counts.rejected}、
        已退回 {counts.returned}、待决定 {counts.pending}。原文不会被自动修改。
      </Caption>

      {findings.length === 0 ? (
        <div className="rounded-container border border-dashed border-line-seam px-4 py-6 text-center">
          <Caption>还没有发现项。可以先准备单篇任务快照，再生成核对发现项。</Caption>
        </div>
      ) : (
        <ol className="m-0 grid list-none gap-2.5 p-0">
          {findings.map((finding) => (
            <li
              key={finding.id}
              className={`grid gap-2 rounded-container border p-3 ${
                finding.decision === "accepted"
                  ? "border-line-strong bg-fill-medium"
                  : finding.decision === "rejected"
                    ? "border-line-hairline bg-fill-subtle opacity-80"
                    : "border-line-hairline bg-layer-card"
              }`}
            >
              <div className="flex flex-wrap items-center gap-2">
                <ToneBadge tone={severityTone(finding.severity)}>
                  严重度 {severityLabel(finding.severity)}
                </ToneBadge>
                {finding.required ? <ToneBadge tone="warning">必需处理</ToneBadge> : null}
                {finding.verification_status === "unverified" ? (
                  <ToneBadge tone="muted">未核验</ToneBadge>
                ) : finding.verification_status === "conflicted" ? (
                  <ToneBadge tone="danger">证据冲突</ToneBadge>
                ) : (
                  <ToneBadge tone="information">已核验</ToneBadge>
                )}
                <ToneBadge tone={reviewTone(finding.decision)}>{decisionLabel(finding.decision)}</ToneBadge>
              </div>
              <Text.Sans size="small" className="font-bold">
                {finding.category || "核对发现"}
              </Text.Sans>
              <Text.Sans size="small">{finding.explanation}</Text.Sans>
              <dl className="m-0 grid gap-1 rounded-control bg-fill-subtle p-2">
                <div className="grid grid-cols-[36px_minmax(0,1fr)] gap-2 text-caption">
                  <dt className="m-0"><Caption>位置</Caption></dt>
                  <dd className="m-0 font-mono text-mono-meta text-foreground">{finding.location || "—"}</dd>
                </div>
                {finding.excerpt ? (
                  <div className="grid grid-cols-[36px_minmax(0,1fr)] gap-2 text-caption">
                    <dt className="m-0"><Caption>摘录</Caption></dt>
                    <dd className="m-0 text-foreground">{finding.excerpt}</dd>
                  </div>
                ) : null}
                {finding.evidence_ids.length > 0 ? (
                  <div className="grid grid-cols-[36px_minmax(0,1fr)] gap-2 text-caption">
                    <dt className="m-0"><Caption>依据</Caption></dt>
                    <dd className="m-0 font-mono text-mono-meta text-foreground">
                      {finding.evidence_ids.join(" · ")}
                    </dd>
                  </div>
                ) : null}
              </dl>
              {finding.suggestion ? (
                <Caption>
                  <span className="font-bold text-foreground">建议修改：</span>
                  {finding.suggestion}
                </Caption>
              ) : null}
              {finding.decision !== "pending" && finding.decision_note ? (
                <Caption>
                  <span className="font-bold text-foreground">复核意见：</span>
                  {finding.decision_note}
                </Caption>
              ) : null}
              {finding.decision === "pending" && !closed ? (
                <>
                  <Textarea
                    aria-label={`复核意见（${finding.category || "发现项"}）`}
                    placeholder="退回或拒绝时填写理由（退回必填）"
                    value={notes[finding.id] ?? ""}
                    onChange={(event) => onNote(finding.id, event.target.value)}
                    className="min-h-16"
                  />
                  <div className="flex flex-wrap items-center gap-2">
                    <Button
                      variant="primary"
                      size="compact"
                      disabled={busy}
                      onClick={() => onDecide(finding.id, "accept")}
                    >
                      <Check />
                      采纳
                    </Button>
                    <Button
                      variant="outline"
                      size="compact"
                      disabled={busy}
                      onClick={() => onDecide(finding.id, "reject")}
                    >
                      <X />
                      拒绝
                    </Button>
                    <Button
                      variant="ghost"
                      size="compact"
                      disabled={busy || !(notes[finding.id] ?? "").trim()}
                      onClick={() => onDecide(finding.id, "return")}
                    >
                      <RotateCcw />
                      退回此项
                    </Button>
                  </div>
                </>
              ) : null}
            </li>
          ))}
        </ol>
      )}

      <div className="flex items-start gap-2 rounded-control border border-line-hairline bg-fill-subtle p-3">
        <ShieldCheck className="mt-0.5 size-4 shrink-0 text-foreground-hint" aria-hidden />
        <Caption>
          采纳后另存为新版本，原版本不变；拒绝或退回会记录决定与时间，不会修改核对报告原文。
        </Caption>
      </div>
    </PanelSection>
  );
}

function TaskDetailPanel({
  api,
  taskId,
  view,
  onClose,
  onChanged,
}: {
  api: DushuApiClient | null;
  taskId: string;
  view?: string;
  onClose: () => void;
  onChanged: () => void;
}) {
  const toast = useToast();
  const [task, setTask] = useState<TaskSummary | null>(null);
  const [messages, setMessages] = useState<TaskMessage[]>([]);
  const [review, setReview] = useState<TaskReviewPayload | null>(null);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [findNote, setFindNote] = useState<Record<string, string>>({});
  const [finishOpen, setFinishOpen] = useState(false);
  const [returnOpen, setReturnOpen] = useState(false);
  const [rejectOpen, setRejectOpen] = useState(false);
  const [returnReason, setReturnReason] = useState("");
  const [rejectReason, setRejectReason] = useState("");
  const [reviewNote, setReviewNote] = useState("");
  const [supplementNote, setSupplementNote] = useState("");
  const [messageText, setMessageText] = useState("");
  const [resultSummary, setResultSummary] = useState("");
  const [submitOpen, setSubmitOpen] = useState(false);
  const [adoptOpen, setAdoptOpen] = useState(false);
  const [adoptText, setAdoptText] = useState("");
  const [adoptNote, setAdoptNote] = useState("");
  const [adoptConfirmed, setAdoptConfirmed] = useState(false);

  const load = useCallback(
    async (silent = false) => {
      if (!api) {
        setTask(null);
        setLoading(false);
        return;
      }
      if (!silent) setLoading(true);
      try {
        const [taskRes, messageRes, reviewRes] = await Promise.all([
          api.getTask(taskId),
          api.listTaskMessages(taskId).catch(() => ({ messages: [] as TaskMessage[] })),
          api.getTaskReview(taskId).catch(() => null),
        ]);
        setTask(taskRes.task);
        setMessages(taskRes.messages ?? messageRes.messages ?? []);
        setReview(reviewRes);
        setError(null);
      } catch (err) {
        setError(errorText(err));
      } finally {
        setLoading(false);
      }
    },
    [api, taskId],
  );

  useEffect(() => {
    rememberTaskId(taskId);
    void load();
  }, [taskId, load]);

  const run = async (action: () => Promise<void>, successMessage?: string) => {
    if (!api) return;
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      await action();
      if (successMessage) toast.success(successMessage);
    } catch (err) {
      const text = errorText(err);
      setError(text);
      toast.error("操作未完成", { description: text });
    } finally {
      setBusy(false);
    }
  };

  const refreshAfterMutation = async (id = taskId) => {
    if (!api) return;
    const [taskRes, messageRes, reviewRes] = await Promise.all([
      api.getTask(id),
      api.listTaskMessages(id).catch(() => ({ messages: [] as TaskMessage[] })),
      api.getTaskReview(id).catch(() => null),
    ]);
    setTask(taskRes.task);
    setMessages(taskRes.messages ?? messageRes.messages ?? []);
    setReview(reviewRes);
    onChanged();
  };

  const runTaskAction = (
    action: TaskActionName,
    extras: { note?: string; result_summary?: string } = {},
  ) =>
    run(async () => {
      if (!api || !task) return;
      const result = await api.taskAction(taskId, {
        action,
        idempotency_key: newIdempotencyKey(`task-${action}`),
        expected_version: task.version,
        ...extras,
      });
      await refreshAfterMutation(result.task?.id ?? taskId);
      const label = taskStatusLabel(result.task?.status);
      setNotice(`任务已更新：${label} · 版本 v${result.task?.version ?? task.version}`);
    }, "任务已更新");

  const sendMessage = () =>
    run(async () => {
      if (!api || !messageText.trim()) return;
      const message = await api.postTaskMessage(taskId, {
        content: messageText.trim(),
        idempotency_key: newIdempotencyKey("task-message"),
        kind: "message",
      });
      setMessages((prev) => (prev.some((row) => row.id === message.id) ? prev : [...prev, message]));
      setMessageText("");
    }, "留言已发送");

  const prepareSnapshot = () =>
    run(async () => {
      if (!api) return;
      const snapshot = await api.prepareTaskSnapshot(taskId, { reference_document_ids: [] });
      setNotice(`单篇任务快照已准备：${snapshot.id}（仅授权 task_input 数据集）。`);
      await refreshAfterMutation();
    }, "任务快照已准备");

  const analyzeReview = () =>
    run(async () => {
      if (!api) return;
      const payload = await api.analyzeTaskReview(taskId);
      setReview(payload);
      setNotice(`已生成 ${payload.findings.length} 条核对发现项；未核验项与已核验错误分开标记。`);
      await refreshAfterMutation();
    }, "核对分析完成");

  const decideFinding = (findingId: string, decision: "accept" | "reject" | "return") =>
    run(async () => {
      if (!api) return;
      const note = (findNote[findingId] ?? "").trim();
      if (decision === "return" && !note) {
        setError("逐项退回时必须填写复核意见。");
        return;
      }
      await api.decideTaskFinding(taskId, findingId, { decision, note: note || undefined });
      await refreshAfterMutation();
      setFindNote((prev) => {
        const next = { ...prev };
        delete next[findingId];
        return next;
      });
      setNotice(
        `发现项已${decision === "accept" ? "采纳" : decision === "reject" ? "拒绝" : "退回"}。`,
      );
    });

  const submitReview = async (action: "review_accept" | "review_return" | "review_reject") => {
    if (!api || !task) return;
    const note = action === "review_return" ? returnReason.trim() : action === "review_reject" ? rejectReason.trim() : reviewNote.trim();
    if (action === "review_return" && !note) {
      setError("退回重做必须填写退回理由。");
      return;
    }
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      const result = await api.taskAction(taskId, {
        action,
        idempotency_key: newIdempotencyKey(`review-${action}`),
        expected_version: task.version,
        note: note || undefined,
      });
      await refreshAfterMutation(result.task?.id ?? taskId);
      setFinishOpen(false);
      setReturnOpen(false);
      setRejectOpen(false);
      setReturnReason("");
      setRejectReason("");
      setReviewNote("");
      setNotice(
        action === "review_accept"
          ? "复核已通过并关闭任务；临时快照访问已撤销并按保留策略处理。"
          : action === "review_return"
            ? "任务已退回执行人重做，未标记完成。"
            : "任务已按拒绝处理，历史记录保留。",
      );
      toast.success(
        action === "review_accept" ? "复核已完成，任务关闭" : action === "review_return" ? "任务已退回" : "任务已拒绝",
      );
    } catch (err) {
      const text = errorText(err);
      setError(text);
      toast.error("复核未完成", { description: text });
    } finally {
      setBusy(false);
    }
  };

  const adoptReview = () =>
    run(async () => {
      if (!api || !review?.snapshot) return;
      if (!adoptConfirmed || !adoptText.trim()) {
        setError("采纳前必须填写修订文本并勾选确认生成新版本。");
        return;
      }
      const result = await api.adoptTaskReview(taskId, {
        base_hash: review.snapshot.article_content_hash,
        new_text: adoptText,
        note: adoptNote.trim() || undefined,
      });
      setNotice(
        `已采纳并生成文档新版本 v${result.version?.version ?? result.adoption?.new_version_number ?? ""}；原版本保持不变${
          result.memory_entry_id ? "，仅采纳内容写入项目记忆" : ""
        }。`,
      );
      setAdoptOpen(false);
      setAdoptText("");
      setAdoptNote("");
      setAdoptConfirmed(false);
      await refreshAfterMutation();
    }, "已采纳并生成新版本");

  if (!task) {
    return (
      <Panel edge="attached" className="flex size-full min-h-0 flex-col bg-layer-canvas">
        <PanelHeader>
          <PanelHeaderContent>
            <PanelHeading>
              <PanelTitle>任务详情</PanelTitle>
            </PanelHeading>
            <PanelMeta>
              <Meta>{taskId}</Meta>
            </PanelMeta>
          </PanelHeaderContent>
          <PanelActions>
            <PanelAction aria-label="关闭详情" onClick={onClose}>
              <X />
            </PanelAction>
          </PanelActions>
        </PanelHeader>
        <PanelBody>
          <PanelScrollContent className="grid gap-3">
            {loading ? (
              <Caption>正在读取任务…</Caption>
            ) : error ? (
              <div className="grid gap-2 rounded-container border border-line-hairline bg-fill-subtle p-4">
                <Text.Sans size="small" className="font-bold">
                  无法读取该任务
                </Text.Sans>
                <Caption>{error}</Caption>
              </div>
            ) : (
              <Caption>未找到这项任务，或本地核心服务尚未连接。</Caption>
            )}
          </PanelScrollContent>
        </PanelBody>
      </Panel>
    );
  }

  const status = task.status;
  const isTerminal = TERMINAL.has(status);
  const isReview = status === "pending_review";
  const needsSupplement = status === "waiting_material";
  const findings = review?.findings ?? [];
  const closure = review?.closure ?? null;
  const pendingRequired = closure?.required_pending ?? 0;
  const acceptedCount = findings.filter((item) => item.decision === "accepted").length;
  const snapshot = review?.snapshot ?? null;
  const creatorName = displayUser(task.creator, "创建者");
  const assigneeName = displayUser(task.assignee, "未指派");
  const canFinishReview = Boolean(closure?.closure_ready) && pendingRequired === 0;

  return (
    <Panel edge="attached" className="flex size-full min-h-0 flex-col bg-layer-canvas">
      <PanelHeader>
        <PanelHeaderContent>
          <PanelHeading>
            <PanelTitle className="truncate">{task.title}</PanelTitle>
            <PanelStatus>
              <Badge
                appearance="soft"
                variant={
                  status === "completed"
                    ? "success"
                    : status === "rejected" || status === "canceled"
                      ? "danger"
                      : status === "pending_review"
                        ? "accent"
                        : "information"
                }
              >
                {taskStatusLabel(status)}
              </Badge>
            </PanelStatus>
          </PanelHeading>
          <PanelMeta>
            <Meta>
              {task.id} · {task.project_id} · {taskTypeLabel(task.task_type)} · v{task.version}
            </Meta>
          </PanelMeta>
        </PanelHeaderContent>
        <PanelActions>
          <PanelAction
            aria-label="刷新任务"
            onClick={() => {
              void load(true);
            }}
          >
            <Clock />
          </PanelAction>
          <PanelAction aria-label="关闭详情" onClick={onClose}>
            <X />
          </PanelAction>
        </PanelActions>
      </PanelHeader>

      <PanelBody>
        <PanelScrollViewport>
          <PanelScrollContent>
            {error ? (
              <div className="rounded-container border border-line-hairline bg-fill-subtle p-3">
                <Caption>{error}</Caption>
              </div>
            ) : null}
            {notice ? (
              <div className="rounded-container border border-line-hairline bg-fill-subtle p-3">
                <Caption>{notice}</Caption>
              </div>
            ) : null}

            {isTerminal ? (
              <PanelSection className="grid gap-2">
                <div className="flex items-center gap-2">
                  {status === "completed" ? (
                    <CheckCircle2 className="size-4 text-foreground-hint" aria-hidden />
                  ) : (
                    <Ban className="size-4 text-foreground-hint" aria-hidden />
                  )}
                  <Text.Sans size="small" className="font-bold">
                    {status === "completed"
                      ? "任务已关闭并自动撤权"
                      : status === "rejected"
                        ? "任务已被拒绝"
                        : "任务已取消"}
                  </Text.Sans>
                </div>
                <Caption>
                  {status === "completed"
                    ? `${assigneeName} 不再能读取 task_input 快照；已完成的任务不会静默重开。`
                    : "已拒绝或取消的任务不会静默重开；历史状态与回执保留，如需继续可新建任务。"}
                </Caption>
                {task.result_summary ? (
                  <div className="rounded-control border border-line-hairline bg-fill-subtle p-3">
                    <Meta className="mb-1 block">结果摘要</Meta>
                    <Text.Sans size="small">{task.result_summary}</Text.Sans>
                  </div>
                ) : null}
              </PanelSection>
            ) : null}

            {!isTerminal ? (
              <PanelSection className="grid gap-3">
                <Text.Sans render={<h3 />} size="group">
                  任务约定
                </Text.Sans>
                <dl className="m-0 grid gap-2">
                  <FieldRow label="执行者">{assigneeName}</FieldRow>
                  <FieldRow label="创建者">{creatorName}</FieldRow>
                  <FieldRow label="截止时间">
                    {formatDateTime(task.deadline_at)}{" "}
                    {task.overdue ? <Meta>· 已逾期（仅标记，不会自动取消）</Meta> : null}
                  </FieldRow>
                  <FieldRow label="资料范围">
                    {task.project_name && task.dataset_name
                      ? `${task.project_name} / ${task.dataset_name}`
                      : (task.dataset_name ??
                        task.project_name ??
                        snapshot?.dataset_display_name ??
                        "未指定")}
                  </FieldRow>
                  <FieldRow label="执行权限">
                    仅比对授权资料 · {task.network_permission ? "允许联网" : "不联网"} ·{" "}
                    {task.original_edit_permission ? "可改原件" : "不写回原资料"}
                  </FieldRow>
                  <FieldRow label="权限版本" mono>
                    v{task.version}
                    {task.task_input_dataset_id ? ` · ${task.task_input_dataset_id}` : ""}
                  </FieldRow>
                  {task.paused_reason ? (
                    <FieldRow label="暂停原因">{task.paused_reason}</FieldRow>
                  ) : null}
                </dl>
                {task.checklist.length > 0 ? (
                  <div className="grid gap-1.5">
                    <Meta>核对清单</Meta>
                    <ul className="m-0 grid list-none gap-1.5 p-0">
                      {task.checklist.map((item, index) => (
                        <li
                          key={item.id ?? `${index}-${item.text}`}
                          className="flex items-start gap-2 text-footnote"
                        >
                          <Check className="mt-0.5 size-3.5 shrink-0 text-foreground-hint" aria-hidden />
                          {item.done ? (
                            <Text.Sans size="small" variant="note" render={<span />} className="line-through">
                              {item.text}
                            </Text.Sans>
                          ) : (
                            <span>{item.text}</span>
                          )}
                        </li>
                      ))}
                    </ul>
                  </div>
                ) : null}
                {task.constraints.length > 0 ? (
                  <Caption>约束：{task.constraints.join("；")}</Caption>
                ) : null}
                {task.result_summary ? (
                  <div className="rounded-control border border-line-hairline bg-fill-subtle p-3">
                    <Meta className="mb-1 block">结果摘要</Meta>
                    <Text.Sans size="small">{task.result_summary}</Text.Sans>
                  </div>
                ) : null}
              </PanelSection>
            ) : null}

            {needsSupplement || view === "supplement" ? (
              <PanelSection className="grid gap-3">
                <div className="flex items-center justify-between gap-2">
                  <Text.Sans render={<h3 />} size="group">
                    补充资料
                  </Text.Sans>
                  <ToneBadge tone={needsSupplement ? "warning" : "success"}>
                    {needsSupplement ? "等待你补充" : "当前不缺资料"}
                  </ToneBadge>
                </div>
                <Caption>
                  执行者请求了补充材料。补充说明只写入本次任务快照（task_input 数据集），不改变项目资料。
                </Caption>
                {needsSupplement && !isTerminal ? (
                  <>
                    <Textarea
                      aria-label="补充说明"
                      placeholder="说明补充了哪份材料、放在哪里，或需要澄清的范围…"
                      value={supplementNote}
                      onChange={(event) => setSupplementNote(event.target.value)}
                      className="min-h-20"
                    />
                    <div className="flex flex-wrap items-center gap-2">
                      <Button
                        variant="primary"
                        size="md"
                        disabled={busy || !supplementNote.trim()}
                        onClick={() => {
                          const note = supplementNote.trim();
                          setSupplementNote("");
                          void runTaskAction("supplement", { note });
                        }}
                      >
                        <Send />
                        提交补充资料
                      </Button>
                      <Button
                        variant="ghost"
                        size="md"
                        disabled={busy}
                        onClick={() => void runTaskAction("cancel")}
                      >
                        取消任务
                      </Button>
                    </div>
                  </>
                ) : null}
              </PanelSection>
            ) : null}

            {snapshot ? (
              <PanelSection className="grid gap-2">
                <Text.Sans render={<h3 />} size="group">
                  单篇任务快照
                </Text.Sans>
                <dl className="m-0 grid gap-2">
                  <FieldRow label="快照编号" mono>
                    {snapshot.id}
                  </FieldRow>
                  <FieldRow label="数据集">{snapshot.dataset_display_name}</FieldRow>
                  <FieldRow label="文章">
                    {snapshot.article_title} · v{snapshot.article_version_number}
                  </FieldRow>
                  <FieldRow label="内容哈希" mono>
                    {snapshot.article_content_hash.slice(0, 16)}…
                  </FieldRow>
                  <FieldRow label="保留策略">{snapshot.retention_policy}</FieldRow>
                  <FieldRow label="执行者权限">
                    {snapshot.acl.active ? snapshot.acl.permissions.join(" · ") : "已撤销"}
                  </FieldRow>
                </dl>
                {snapshot.sources.length > 0 ? (
                  <ul className="m-0 grid list-none gap-1 p-0">
                    {snapshot.sources.map((source) => (
                      <li key={`${source.role}-${source.snapshot_document_id}`} className="flex items-start gap-2 text-caption">
                        <FileText className="mt-0.5 size-3.5 shrink-0 text-foreground-hint" aria-hidden />
                        <span>
                          {source.role === "article" ? "原文" : "参考"} · {source.title} · v{source.version_number}
                        </span>
                      </li>
                    ))}
                  </ul>
                ) : null}
                {snapshot.revoked_at ? <Caption>访问已于 {formatDateTime(snapshot.revoked_at)} 撤销。</Caption> : null}
              </PanelSection>
            ) : isReview ? (
              <PanelSection className="grid gap-2">
                <Button variant="outline" size="md" disabled={busy} onClick={() => void prepareSnapshot()}>
                  <ShieldCheck />
                  准备单篇任务快照
                </Button>
                <Caption>准备快照后，临时执行人只获得该快照的只读权限。</Caption>
              </PanelSection>
            ) : null}

            {isReview ? (
              <>
                <PanelSection className="grid gap-2">
                  <div className="flex flex-wrap items-center gap-2">
                    <Button
                      variant="outline"
                      size="md"
                      disabled={busy || !review?.snapshot}
                      onClick={() => void analyzeReview()}
                    >
                      <ListChecks />
                      生成核对发现项
                    </Button>
                    {review?.snapshot ? (
                      <Button
                        variant="primary"
                        size="md"
                        disabled={busy}
                        onClick={() => setAdoptOpen(true)}
                      >
                        采纳并另存新版本
                      </Button>
                    ) : null}
                  </div>
                  {review?.closure?.adoption ? (
                    <Caption>
                      已生成新版本 v{review.closure.adoption.new_version_number}（
                      <Code>{review.closure.adoption.new_hash.slice(0, 12)}…</Code>），原版本保持不变。
                    </Caption>
                  ) : (
                    <Caption>提交不等于完成：只有你的复核才能关闭任务。</Caption>
                  )}
                </PanelSection>

                <FindingsSection
                  findings={findings}
                  closed={false}
                  busy={busy}
                  notes={findNote}
                  onNote={(id, value) => setFindNote((prev) => ({ ...prev, [id]: value }))}
                  onDecide={(id, decision) => void decideFinding(id, decision)}
                />
              </>
            ) : findings.length > 0 ? (
              <FindingsSection
                findings={findings}
                closed={isTerminal}
                busy={busy}
                notes={findNote}
                onNote={(id, value) => setFindNote((prev) => ({ ...prev, [id]: value }))}
                onDecide={(id, decision) => void decideFinding(id, decision)}
              />
            ) : null}

            {closure ? (
              <PanelSection className="grid gap-2">
                <Text.Sans render={<h3 />} size="group">
                  复核收口
                </Text.Sans>
                <div className="flex flex-wrap gap-x-3 gap-y-1">
                  <Meta>发现项 {closure.finding_count}</Meta>
                  <Meta>必需 {closure.required_count}</Meta>
                  <Meta>待处理 {closure.required_pending}</Meta>
                  <Meta>已采纳 {closure.accepted_count}</Meta>
                  <Meta>已退回 {closure.returned_count}</Meta>
                </div>
                {!isTerminal && closure.unresolved_required_ids.length > 0 ? (
                  <Caption>还有 {closure.unresolved_required_ids.length} 条必需发现项待决定。</Caption>
                ) : null}
              </PanelSection>
            ) : null}

            {!isTerminal ? (
              <PanelSection className="grid gap-3">
                <div className="flex items-center justify-between gap-2">
                  <Text.Sans render={<h3 />} size="group">
                    任务线程
                  </Text.Sans>
                  <Meta>{messages.length} 条</Meta>
                </div>
                {messages.length === 0 ? (
                  <Caption>还没有留言。</Caption>
                ) : (
                  <Timeline size="sm">
                    {messages.map((message) => (
                      <TimelineItem key={message.id} taskStatus="in-progress">
                        <TimelineTime>{shortDate(message.created_at)}</TimelineTime>
                        <TimelineTitle>
                          {messageKindLabel(message.kind)} · {message.sender_user_id.slice(0, 8)}
                        </TimelineTitle>
                        <TimelineContent>{message.content}</TimelineContent>
                      </TimelineItem>
                    ))}
                  </Timeline>
                )}
                <div className="grid gap-2">
                  <Textarea
                    aria-label="任务留言"
                    placeholder="给任务线程留言（不会改变任务状态）…"
                    value={messageText}
                    onChange={(event) => setMessageText(event.target.value)}
                    className="min-h-16"
                  />
                  <div>
                    <Button
                      variant="outline"
                      size="compact"
                      disabled={busy || !messageText.trim()}
                      onClick={() => void sendMessage()}
                    >
                      <MessageSquare />
                      发送留言
                    </Button>
                  </div>
                </div>
              </PanelSection>
            ) : null}

            {status === "queued" ? (
              <PanelSection className="grid gap-2">
                <div className="flex flex-wrap items-center gap-2">
                  <Button variant="primary" size="md" disabled={busy} onClick={() => void runTaskAction("start")}>
                    <Check />
                    开始处理
                  </Button>
                  <Button variant="outline" size="md" disabled={busy} onClick={() => void runTaskAction("remind")}>
                    <Bell />
                    催办
                  </Button>
                  <Button variant="ghost" size="md" disabled={busy} onClick={() => void runTaskAction("cancel")}>
                    取消任务
                  </Button>
                </div>
                <Caption>开始后任务进入处理中；取消会成为终态并保留历史。</Caption>
              </PanelSection>
            ) : null}

            {status === "in_progress" ? (
              <PanelSection className="grid gap-2">
                <div className="flex flex-wrap items-center gap-2">
                  <Button
                    variant="primary"
                    size="md"
                    disabled={busy}
                    onClick={() => setSubmitOpen(true)}
                  >
                    <Send />
                    提交结果
                  </Button>
                  <Button variant="outline" size="md" disabled={busy} onClick={() => void runTaskAction("remind")}>
                    <Bell />
                    催办
                  </Button>
                  <Button variant="outline" size="md" disabled={busy} onClick={() => void runTaskAction("pause")}>
                    暂停
                  </Button>
                  <Button variant="ghost" size="md" disabled={busy} onClick={() => void runTaskAction("cancel")}>
                    取消任务
                  </Button>
                </div>
                <Caption>提交后进入待复核，不等于完成；催办只产生当前任务的提醒。</Caption>
              </PanelSection>
            ) : null}

            {status === "paused" ? (
              <PanelSection className="grid gap-2">
                <div className="flex flex-wrap items-center gap-2">
                  <Button variant="primary" size="md" disabled={busy} onClick={() => void runTaskAction("unpause")}>
                    恢复任务
                  </Button>
                  <Button variant="ghost" size="md" disabled={busy} onClick={() => void runTaskAction("cancel")}>
                    取消任务
                  </Button>
                </div>
                <Caption>恢复后任务回到暂停前的处理状态。</Caption>
              </PanelSection>
            ) : null}

            {status === "returned" ? (
              <PanelSection className="grid gap-2">
                <div className="flex flex-wrap items-center gap-2">
                  <Button variant="primary" size="md" disabled={busy} onClick={() => void runTaskAction("resume")}>
                    <RotateCcw />
                    继续处理
                  </Button>
                  <Button variant="ghost" size="md" disabled={busy} onClick={() => void runTaskAction("cancel")}>
                    取消任务
                  </Button>
                </div>
                <Caption>退回的任务不会自动重开；继续处理后回到处理中。</Caption>
              </PanelSection>
            ) : null}

            {isReview ? (
              <PanelSection className="grid gap-2">
                <div className="flex flex-wrap items-center gap-2">
                  <Button
                    variant="primary"
                    size="md"
                    disabled={busy || !canFinishReview}
                    onClick={() => setFinishOpen(true)}
                  >
                    完成复核并关闭任务
                  </Button>
                  <Button variant="danger-outline" size="md" disabled={busy} onClick={() => setReturnOpen(true)}>
                    <RotateCcw />
                    退回重做
                  </Button>
                  <Button variant="ghost" size="md" disabled={busy} onClick={() => setRejectOpen(true)}>
                    拒绝任务
                  </Button>
                </div>
                {!canFinishReview ? (
                  <Caption>
                    {pendingRequired > 0
                      ? `还有 ${pendingRequired} 条必需发现项待决定；全部处理并完成采纳后才能关闭任务。`
                      : "还没有完成收口：请先处理发现项并采纳生成新版本（或确认无需采纳）。"}
                  </Caption>
                ) : (
                  <Caption>提交不等于完成：只有你的复核才能关闭任务。退回会把任务送回处理中。</Caption>
                )}
              </PanelSection>
            ) : null}
          </PanelScrollContent>
        </PanelScrollViewport>
      </PanelBody>

      <Dialog open={submitOpen} onOpenChange={setSubmitOpen}>
        <DialogContent size="md">
          <DialogHeader>
            <DialogTitle>提交任务结果</DialogTitle>
            <DialogClose />
          </DialogHeader>
          <DialogBody className="grid gap-3">
            <DialogDescription>
              {helperText("提交后任务进入待复核，由所有者复核后才会关闭。", {
                why: "consequence",
                about: "task",
              })}
            </DialogDescription>
            <Textarea
              aria-label="结果摘要"
              placeholder="概述完成的工作、关键结论与仍需所有者确认的事项…"
              value={resultSummary}
              onChange={(event) => setResultSummary(event.target.value)}
              className="min-h-24"
            />
          </DialogBody>
          <DialogFooter>
            <Button variant="ghost" onClick={() => setSubmitOpen(false)}>
              取消
            </Button>
            <Button
              variant="primary"
              disabled={busy || !resultSummary.trim()}
              onClick={() => {
                const summary = resultSummary.trim();
                setSubmitOpen(false);
                setResultSummary("");
                void runTaskAction("submit", { result_summary: summary });
              }}
            >
              提交结果
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>

      <Dialog
        open={finishOpen}
        onOpenChange={(open) => {
          setFinishOpen(open);
          if (!open) setReviewNote("");
        }}
      >
        <DialogContent size="md">
          <DialogHeader>
            <DialogTitle>完成复核并关闭任务？</DialogTitle>
            <DialogClose />
          </DialogHeader>
          <DialogBody className="grid gap-3">
            <DialogDescription>
              {helperText("关闭后任务不能静默重开；执行者对任务快照的访问会立即撤销。", {
                why: "consequence",
                about: "task",
              })}
            </DialogDescription>
            <ul className="m-0 grid list-disc gap-1.5 ps-5 text-subhead">
              <li>已采纳 {acceptedCount} 项会记录到复核收口与采纳记录中；原版本保持不变。</li>
              <li>已拒绝 {findings.filter((item) => item.decision === "rejected").length} 项会记录决定与时间，不修改核对报告原文。</li>
              <li>任务关闭后，{assigneeName} 立即失去 task_input 快照访问权限。</li>
            </ul>
            <Textarea
              aria-label="复核意见"
              placeholder="可选的复核意见…"
              value={reviewNote}
              onChange={(event) => setReviewNote(event.target.value)}
              className="min-h-16"
            />
          </DialogBody>
          <DialogFooter>
            <Button
              variant="ghost"
              onClick={() => {
                setReviewNote("");
                setFinishOpen(false);
              }}
            >
              再看看
            </Button>
            <Button variant="primary" disabled={busy} onClick={() => void submitReview("review_accept")}>
              完成复核
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>

      <Dialog
        open={returnOpen}
        onOpenChange={(open) => {
          setReturnOpen(open);
          if (!open) setReturnReason("");
        }}
      >
        <DialogContent size="md">
          <DialogHeader>
            <DialogTitle>退回这项任务？</DialogTitle>
            <DialogClose />
          </DialogHeader>
          <DialogBody className="grid gap-3">
            <DialogDescription>
              {helperText("退回会把任务送回处理中，执行者会根据理由重做；任务不会关闭，也不需要新建任务。", {
                why: "consequence",
                about: "task",
              })}
            </DialogDescription>
            <Textarea
              aria-label="退回理由"
              placeholder="说明需要重做的部分，例如：第 2.3 节请同时核对预备费口径…"
              value={returnReason}
              onChange={(event) => setReturnReason(event.target.value)}
              className="min-h-24"
            />
          </DialogBody>
          <DialogFooter>
            <Button
              variant="ghost"
              onClick={() => {
                setReturnReason("");
                setReturnOpen(false);
              }}
            >
              取消
            </Button>
            <Button variant="danger" disabled={busy || !returnReason.trim()} onClick={() => void submitReview("review_return")}>
              确认退回
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>

      <Dialog
        open={rejectOpen}
        onOpenChange={(open) => {
          setRejectOpen(open);
          if (!open) setRejectReason("");
        }}
      >
        <DialogContent size="md">
          <DialogHeader>
            <DialogTitle>拒绝这项任务？</DialogTitle>
            <DialogClose />
          </DialogHeader>
          <DialogBody className="grid gap-3">
            <DialogDescription>
              {helperText("拒绝会成为终态，任务不会静默重开；历史记录和结果仍会保留。", {
                why: "consequence",
                about: "task",
              })}
            </DialogDescription>
            <Textarea
              aria-label="拒绝理由"
              placeholder="说明拒绝的原因…"
              value={rejectReason}
              onChange={(event) => setRejectReason(event.target.value)}
              className="min-h-20"
            />
          </DialogBody>
          <DialogFooter>
            <Button
              variant="ghost"
              onClick={() => {
                setRejectReason("");
                setRejectOpen(false);
              }}
            >
              取消
            </Button>
            <Button variant="danger" disabled={busy || !rejectReason.trim()} onClick={() => void submitReview("review_reject")}>
              确认拒绝
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>

      <Dialog open={adoptOpen} onOpenChange={setAdoptOpen}>
        <DialogContent size="lg">
          <DialogHeader>
            <DialogTitle>采纳并另存为新版本</DialogTitle>
            <DialogClose />
          </DialogHeader>
          <DialogBody className="grid gap-3">
            <DialogDescription>
              {helperText("采纳只会生成新的文档版本，原版本保持不变；基础哈希不匹配时服务端会拒绝提交。", {
                why: "consequence",
                about: "task",
              })}
            </DialogDescription>
            {snapshot ? (
              <div className="rounded-control border border-line-hairline bg-fill-subtle p-3">
                <Meta className="mb-1 block">基础版本</Meta>
                <Caption>
                  {snapshot.article_title} · v{snapshot.article_version_number} ·{" "}
                  <Code>{snapshot.article_content_hash.slice(0, 16)}…</Code>
                </Caption>
              </div>
            ) : null}
            <Textarea
              aria-label="修订后全文"
              placeholder="粘贴或填写合并已采纳建议后的修订文本…"
              value={adoptText}
              onChange={(event) => setAdoptText(event.target.value)}
              className="min-h-40"
            />
            <Textarea
              aria-label="采纳说明"
              placeholder="可选的采纳说明…"
              value={adoptNote}
              onChange={(event) => setAdoptNote(event.target.value)}
              className="min-h-16"
            />
            <label className="flex items-start gap-2 text-footnote">
              <input
                type="checkbox"
                checked={adoptConfirmed}
                onChange={(event) => setAdoptConfirmed(event.target.checked)}
                className="mt-0.5"
              />
              <span>我确认另存为新版本，原版本保持不变；仅已采纳内容写入项目记忆。</span>
            </label>
          </DialogBody>
          <DialogFooter>
            <Button variant="ghost" onClick={() => setAdoptOpen(false)}>
              取消
            </Button>
            <Button
              variant="primary"
              disabled={busy || !adoptConfirmed || !adoptText.trim()}
              onClick={() => void adoptReview()}
            >
              采纳并生成新版本
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </Panel>
  );
}

function TaskCardItem({ task, selected }: { task: TaskSummary; selected: boolean }) {
  const { navigate } = useNavigation();
  const statusLabel = taskStatusLabel(task.status);
  return (
    <TaskCard
      onClick={() => navigate(routeHref("tasks", { task: task.id }))}
      className={selected ? "border-sticker-ink" : undefined}
      aria-current={selected ? "true" : undefined}
    >
      <TaskCardRow>
        <TaskCardStatus
          status={STATUS_TO_ID[task.status] ?? "todo"}
          aria-label={statusLabel}
          onClick={(event) => event.stopPropagation()}
        />
        <TaskCardBody>
          <TaskCardMeta>
            <TaskCardNumber>{task.id.slice(0, 14)}</TaskCardNumber>
            <span aria-hidden>·</span>
            <TaskCardChannel>{statusLabel}</TaskCardChannel>
            <span aria-hidden>·</span>
            <TaskCardChannel>{displayUser(task.assignee, "未指派")}</TaskCardChannel>
          </TaskCardMeta>
          <TaskCardTitle>{task.title}</TaskCardTitle>
          <div className="mt-1 flex flex-wrap items-center gap-x-3 gap-y-1">
            <Meta>
              {task.deadline_at ? `截止 ${shortDate(task.deadline_at)}` : "未设截止"}
              {task.overdue ? " · 已逾期" : ""}
            </Meta>
            {task.result_summary ? <Meta className="line-clamp-1">{task.result_summary}</Meta> : null}
          </div>
        </TaskCardBody>
        {task.status === "pending_review" ? (
          <span
            aria-label="等待复核"
            className="mt-1 inline-block size-2 shrink-0 rounded-[2px] border-[1.5px] border-sticker-ink bg-attention-400"
          />
        ) : null}
      </TaskCardRow>
      {selected ? (
        <div className="mt-2 flex items-center justify-end border-t border-line-hairline pt-2">
          <span className="inline-flex items-center gap-1">
            <Caption>已在右侧打开</Caption>
            <ArrowUpRight className="size-3.5" aria-hidden />
          </span>
        </div>
      ) : null}
    </TaskCard>
  );
}

function NewTaskDialog({
  api,
  open,
  onOpenChange,
  onCreated,
}: {
  api: DushuApiClient | null;
  open: boolean;
  onOpenChange: (open: boolean) => void;
  onCreated: (task: TaskSummary) => void;
}) {
  const toast = useToast();
  const [projects, setProjects] = useState<ProjectSummary[]>([]);
  const [projectId, setProjectId] = useState("");
  const [text, setText] = useState("");
  const [drafts, setDrafts] = useState<TaskDraft[]>([]);
  const [draft, setDraft] = useState<TaskDraft | null>(null);
  const [authorized, setAuthorized] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!open || !api) return;
    let active = true;
    Promise.all([api.listProjects(), api.listTaskDrafts().catch(() => ({ drafts: [] as TaskDraft[] }))])
      .then(([projectRes, draftRes]) => {
        if (!active) return;
        setProjects(projectRes.projects);
        setDrafts(draftRes.drafts.filter((item) => item.status === "draft" || item.status === "needs_clarification"));
        setProjectId((prev) => prev || projectRes.projects[0]?.id || "");
        setError(null);
      })
      .catch((err) => {
        if (active) setError(errorText(err));
      });
    return () => {
      active = false;
    };
  }, [open, api]);

  const createDraft = async () => {
    if (!api || !projectId || !text.trim()) return;
    setBusy(true);
    setError(null);
    try {
      const next = await api.createTaskDraft({
        project_id: projectId,
        text: text.trim(),
        idempotency_key: newIdempotencyKey("task-draft"),
      });
      setDraft(next);
      setAuthorized(false);
      setDrafts((prev) => [next, ...prev.filter((item) => item.id !== next.id)]);
      toast.info("草稿已生成", { description: "请确认解析结果、资料范围与授权后再分派。" });
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  };

  const confirmDraft = async () => {
    if (!api || !draft) return;
    if (draft.requires_confirmation && !authorized) {
      setError("请先勾选确认资料范围与授权。");
      return;
    }
    setBusy(true);
    setError(null);
    try {
      const result = await api.confirmTaskDraft(draft.id, {
        idempotency_key: newIdempotencyKey("task-confirm"),
        explicit_authorized: draft.explicit_authorization_required ? authorized : true,
      });
      toast.success("任务已创建", {
        description: `${result.task.title} · 执行者 ${displayUser(result.task.assignee, "未指派")}`,
      });
      reset();
      onOpenChange(false);
      onCreated(result.task);
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  };

  const discardDraft = async (target: TaskDraft) => {
    if (!api) return;
    setBusy(true);
    setError(null);
    try {
      await api.discardTaskDraft(target.id);
      setDrafts((prev) => prev.filter((item) => item.id !== target.id));
      if (draft?.id === target.id) setDraft(null);
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  };

  const reset = () => {
    setText("");
    setDraft(null);
    setAuthorized(false);
    setError(null);
  };

  const parsed = draft?.parsed;
  const rawChecklist: unknown = parsed?.checklist;
  const rawConstraints: unknown = parsed?.constraints;
  const checklist = Array.isArray(rawChecklist)
    ? rawChecklist
        .map((item) => (typeof item === "string" ? item : String((item as { text?: string })?.text ?? "")))
        .filter(Boolean)
    : [];
  const constraints = Array.isArray(rawConstraints) ? rawConstraints.map(String).filter(Boolean) : [];

  return (
    <Dialog
      open={open}
      onOpenChange={(next) => {
        onOpenChange(next);
        if (!next) reset();
      }}
    >
      <DialogContent size="lg">
        <DialogHeader>
          <DialogTitle>新建任务</DialogTitle>
          <DialogClose />
        </DialogHeader>
        <DialogBody className="grid gap-4">
          <DialogDescription>
            {helperText("先用一句话描述任务，系统会解析成草稿；确认资料范围与授权后才会分派给执行者。", {
              why: "audience",
              about: "task",
            })}
          </DialogDescription>

          {error ? (
            <div className="rounded-control border border-line-hairline bg-fill-subtle p-3">
              <Caption>{error}</Caption>
            </div>
          ) : null}

          {!draft ? (
            <>
              {drafts.length > 0 ? (
                <div className="grid gap-1.5">
                  <Meta>待确认草稿</Meta>
                  <ul className="m-0 grid list-none gap-1.5 p-0">
                    {drafts.map((item) => (
                      <li
                        key={item.id}
                        className="flex items-center gap-2 rounded-control border border-line-hairline bg-fill-subtle p-2"
                      >
                        <button
                          type="button"
                          className="min-w-0 flex-1 truncate text-start text-footnote font-medium hover:underline"
                          onClick={() => setDraft(item)}
                        >
                          {item.parsed?.title || "未命名草稿"}
                          {item.needs_clarification ? " · 需澄清" : ""}
                        </button>
                        <Button variant="ghost" size="compact" disabled={busy} onClick={() => void discardDraft(item)}>
                          丢弃
                        </Button>
                      </li>
                    ))}
                  </ul>
                </div>
              ) : null}
              <label className="grid gap-1.5">
                <span className="text-footnote font-medium">项目</span>
                <select
                  value={projectId}
                  onChange={(event) => setProjectId(event.target.value)}
                  className="h-control rounded-control border-[1.5px] border-line-field bg-layer-card px-3 text-body outline-none focus:shadow-focus"
                >
                  {projects.length === 0 ? <option value="">暂无项目</option> : null}
                  {projects.map((project) => (
                    <option key={project.id} value={project.id}>
                      {project.name}
                    </option>
                  ))}
                </select>
              </label>
              <label className="grid gap-1.5">
                <span className="text-footnote font-medium">任务描述</span>
                <Textarea
                  value={text}
                  onChange={(event) => setText(event.target.value)}
                  placeholder="例如：核对《客户回访问题清单》中的数字引用，12月26日前给我结论"
                  className="min-h-28"
                />
              </label>
              <div className="flex items-start gap-2 rounded-control border border-line-hairline bg-fill-subtle p-3">
                <ShieldCheck className="mt-0.5 size-4 shrink-0 text-foreground-hint" aria-hidden />
                <Caption>
                  任务只会获得单篇快照数据集 task_input，不会自动成为项目成员；执行者不能删除资料、不能再次分享。
                </Caption>
              </div>
            </>
          ) : (
            <div className="grid gap-3">
              {draft.parsed?.title ? (
                <div className="grid gap-1">
                  <Meta>解析到的任务</Meta>
                  <Text.Sans size="small" className="font-bold">
                    {draft.parsed.title}
                  </Text.Sans>
                </div>
              ) : null}
              <dl className="m-0 grid gap-2">
                <FieldRow label="任务类型">{taskTypeLabel(parsed?.task_type)}</FieldRow>
                {parsed?.assignee_user_id || parsed?.assignee_display_name ? (
                  <FieldRow label="执行者">
                    {parsed?.assignee_display_name || parsed?.assignee_user_id || "未指定"}
                  </FieldRow>
                ) : null}
                {parsed?.article_title ? <FieldRow label="文章">{parsed.article_title}</FieldRow> : null}
                {parsed?.deadline_at ? <FieldRow label="截止时间">{formatDateTime(parsed.deadline_at)}</FieldRow> : null}
                {constraints.length > 0 ? <FieldRow label="约束">{constraints.join("；")}</FieldRow> : null}
              </dl>
              {checklist.length > 0 ? (
                <div className="grid gap-1.5">
                  <Meta>核对清单</Meta>
                  <ul className="m-0 grid list-none gap-1.5 p-0">
                    {checklist.map((item, index) => (
                      <li key={`${index}-${item}`} className="flex items-start gap-2 text-footnote">
                        <Check className="mt-0.5 size-3.5 shrink-0 text-foreground-hint" aria-hidden />
                        {item}
                      </li>
                    ))}
                  </ul>
                </div>
              ) : null}
              {draft.needs_clarification && draft.ambiguities.length > 0 ? (
                <div className="grid gap-1.5 rounded-control border border-line-hairline bg-fill-subtle p-3">
                  <Meta>需要澄清</Meta>
                  <ul className="m-0 grid list-disc gap-1 ps-5 text-caption">
                    {(draft.ambiguities as unknown[]).map((item, index) => {
                      const record = (item && typeof item === "object" ? item : {}) as Record<string, unknown>;
                      return (
                        <li key={`${index}-${String(record.field ?? "q")}`}>
                          {String(record.question ?? record.field ?? record)}
                        </li>
                      );
                    })}
                  </ul>
                </div>
              ) : null}
              {draft.requires_confirmation ? (
                <label className="flex items-start gap-2 text-footnote">
                  <input
                    type="checkbox"
                    checked={authorized}
                    onChange={(event) => setAuthorized(event.target.checked)}
                    className="mt-0.5"
                  />
                  <span>
                    我已确认该任务的资料范围与执行权限
                    {draft.explicit_authorization_required ? "，并明确授权执行者读取单篇任务快照" : ""}。
                  </span>
                </label>
              ) : null}
              <div className="flex items-start gap-2 rounded-control border border-line-hairline bg-fill-subtle p-3">
                <ShieldCheck className="mt-0.5 size-4 shrink-0 text-foreground-hint" aria-hidden />
                <Caption>
                  确认后只创建 task_input 单篇快照，不授予项目成员权限；提交结果仍必须经你复核。
                </Caption>
              </div>
            </div>
          )}
        </DialogBody>
        <DialogFooter>
          {draft ? (
            <>
              <Button variant="ghost" disabled={busy} onClick={() => setDraft(null)}>
                返回修改
              </Button>
              <Button variant="outline" disabled={busy} onClick={() => void discardDraft(draft)}>
                丢弃草稿
              </Button>
              <Button
                variant="primary"
                disabled={busy || draft.needs_clarification || (draft.requires_confirmation && !authorized)}
                onClick={() => void confirmDraft()}
              >
                确认并分派任务
              </Button>
            </>
          ) : (
            <>
              <Button variant="ghost" onClick={() => onOpenChange(false)}>
                取消
              </Button>
              <Button
                variant="primary"
                disabled={busy || !text.trim() || !projectId}
                onClick={() => void createDraft()}
              >
                解析为草稿
              </Button>
            </>
          )}
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

export function TasksWorkspace({
  taskId,
  view,
  client,
}: {
  taskId?: string;
  view?: string;
  client?: ClientProp;
}) {
  const { navigate } = useNavigation();
  const toast = useToast();
  const { api, connecting, reconnect } = useResolvedClient(client);
  const [scope, setScope] = useState<Scope>("all");
  const [query, setQuery] = useState("");
  const [newOpen, setNewOpen] = useState(false);
  const [tasks, setTasks] = useState<TaskSummary[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [scanning, setScanning] = useState(false);
  const userId = api?.sessionUser?.id;

  const refresh = useCallback(
    async (silent = false) => {
      if (!api) {
        setTasks([]);
        setLoading(false);
        return;
      }
      if (!silent) setLoading(true);
      try {
        const response = await api.listTasks({ scope: "all" });
        setTasks(response.tasks);
        setError(null);
      } catch (err) {
        setError(errorText(err));
      } finally {
        setLoading(false);
      }
    },
    [api],
  );

  useEffect(() => {
    void refresh();
  }, [refresh]);

  const counts = useMemo(
    () => ({
      all: tasks.filter((task) => matchesScope(task, "all", userId)).length,
      review: tasks.filter((task) => matchesScope(task, "review", userId)).length,
      todo: tasks.filter((task) => matchesScope(task, "todo", userId)).length,
      mine: tasks.filter((task) => matchesScope(task, "mine", userId)).length,
      ended: tasks.filter((task) => matchesScope(task, "ended", userId)).length,
    }),
    [tasks, userId],
  );

  const grouped = useMemo(() => {
    const q = query.trim().toLowerCase();
    const visible = tasks.filter((task) => {
      if (!matchesScope(task, scope, userId)) return false;
      if (!q) return true;
      return `${task.title} ${task.id} ${task.project_id} ${displayUser(task.assignee, "")}`
        .toLowerCase()
        .includes(q);
    });
    return STATUS_ORDER.map(({ status, label }) => ({
      status,
      label,
      items: visible.filter((task) => task.status === status),
    })).filter((group) => group.items.length > 0);
  }, [tasks, scope, query, userId]);

  const scanTimers = async () => {
    if (!api) return;
    setScanning(true);
    setError(null);
    try {
      const result = await api.scanTaskTimers();
      await refresh(true);
      toast.success("计时器扫描完成", {
        description: `入队 ${result.enqueued} 条 · 送达 ${result.delivered} 条`,
      });
    } catch (err) {
      setError(errorText(err));
    } finally {
      setScanning(false);
    }
  };

  return (
    <Shell
      panel={
        taskId ? (
          <TaskDetailPanel
            key={taskId}
            api={api}
            taskId={taskId}
            view={view}
            onClose={() => navigate("tasks")}
            onChanged={() => {
              void refresh(true);
            }}
          />
        ) : undefined
      }
      panelClassName="w-[416px]"
    >
      <Panel edge="inset" className="flex size-full min-h-0 flex-1 flex-col bg-layer-canvas">
        <header className="shrink-0 border-b border-line-hairline bg-layer-canvas">
          <div className="mx-auto flex w-full max-w-[1480px] items-center gap-2.5 px-6 pt-4 pb-3">
            <PanelHeaderIcon>
              <ListChecks />
            </PanelHeaderIcon>
            <div className="flex min-w-0 flex-wrap items-baseline gap-x-3 gap-y-0.5">
              <h1 className="m-0 font-sans text-headline text-foreground">任务</h1>
              <Meta>
                {tasks.length} 个任务 · {counts.review} 个待我复核 · 逾期只是标记，不会自动取消
              </Meta>
            </div>
          </div>
        </header>

        <div className="shrink-0 border-b border-line-hairline bg-layer-canvas">
          <div className="mx-auto flex w-full max-w-[1480px] flex-wrap items-center gap-2 px-6 py-1.5">
            <SegmentedControl
              aria-label="任务范围"
              value={scope}
              onValueChange={(value) => setScope(value as Scope)}
              className="shrink-0"
            >
              {TILES.map((item) => (
                <SegmentedControlItem key={item.value} value={item.value}>
                  <SegmentedControlLabel>{item.label}</SegmentedControlLabel>
                  <SegmentedControlCount>{counts[item.value]}</SegmentedControlCount>
                </SegmentedControlItem>
              ))}
            </SegmentedControl>
            <SearchField
              value={query}
              onChange={setQuery}
              placeholder="搜索任务、编号或项目"
              className="min-w-[200px] flex-1"
            />
            <Button variant="ghost" disabled={!api || scanning} onClick={() => void scanTimers()} className="shrink-0">
              <Clock />
              扫描计时器
            </Button>
            <Button variant="primary" disabled={!api} onClick={() => setNewOpen(true)} className="shrink-0">
              <Plus />
              新建任务
            </Button>
          </div>
        </div>

        <PanelBody>
          <PanelScrollViewport>
            <PanelScrollContent className="mx-auto grid w-full max-w-[1480px] content-start gap-5 px-6 py-5">
              {error ? (
                <div className="rounded-container border border-line-hairline bg-fill-subtle p-3">
                  <Caption>{error}</Caption>
                </div>
              ) : null}

              {!api ? (
                <div className="grid place-items-center gap-2 rounded-container border border-dashed border-line-seam px-6 py-16 text-center">
                  <Text.Sans size="small" className="font-bold">
                    {connecting ? "正在连接本地核心服务…" : "尚未连接本地核心服务"}
                  </Text.Sans>
                  <Caption>任务、快照与复核都存在本地核心服务里；连接后会自动加载。</Caption>
                  {!connecting ? (
                    <Button variant="outline" size="sm" onClick={() => void reconnect()}>
                      重新连接
                    </Button>
                  ) : null}
                </div>
              ) : loading && tasks.length === 0 ? (
                <div className="grid place-items-center gap-2 rounded-container border border-dashed border-line-seam px-6 py-16 text-center">
                  <Text.Sans size="small" className="font-bold">
                    正在读取任务…
                  </Text.Sans>
                </div>
              ) : grouped.length === 0 ? (
                <div className="grid place-items-center gap-2 rounded-container border border-dashed border-line-seam px-6 py-16 text-center">
                  <Text.Sans size="small" className="font-bold">
                    没有符合条件的任务
                  </Text.Sans>
                  <Caption>换个关键词，或把范围切回「全部任务」；也可以新建一个任务。</Caption>
                </div>
              ) : (
                <TaskListRoot className="grid grid-cols-1 items-start gap-x-4 gap-y-6 md:grid-cols-2">
                  {grouped.map((group) => (
                    <TaskSection key={group.status} defaultOpen>
                      <TaskSectionTrigger>
                        <TaskSectionHeading>
                          <TaskSectionChevron />
                          <TaskSectionBadge status={STATUS_TO_ID[group.status] ?? "todo"}>
                            {group.label}
                          </TaskSectionBadge>
                          {(() => {
                            const needsYou = group.status === "pending_review" || group.status === "waiting_material";
                            return (
                              <Badge
                                appearance={needsYou ? "solid" : "outline"}
                                variant={needsYou ? "accent" : "default"}
                              >
                                {group.items.length}
                              </Badge>
                            );
                          })()}
                        </TaskSectionHeading>
                      </TaskSectionTrigger>
                      <TaskSectionPanel>
                        <TaskSectionItems>
                          {group.items.map((task) => (
                            <TaskCardItem key={task.id} task={task} selected={task.id === taskId} />
                          ))}
                        </TaskSectionItems>
                      </TaskSectionPanel>
                    </TaskSection>
                  ))}
                </TaskListRoot>
              )}

              <div className="flex flex-wrap items-center gap-x-4 gap-y-1 border-t border-line-hairline pt-3">
                <span className="inline-flex items-center gap-1.5">
                  <Clock className="size-3.5 text-foreground-hint" aria-hidden />
                  <Caption>逾期任务只显示「已逾期」标记，仍由你决定继续、退回或关闭。</Caption>
                </span>
                <span className="inline-flex items-center gap-1.5">
                  <CircleAlert className="size-3.5 text-foreground-hint" aria-hidden />
                  <Caption>提交不等于完成：所有结果都必须经你复核。</Caption>
                </span>
              </div>
            </PanelScrollContent>
          </PanelScrollViewport>
        </PanelBody>
      </Panel>

      <NewTaskDialog
        api={api}
        open={newOpen}
        onOpenChange={setNewOpen}
        onCreated={(task) => {
          void refresh(true);
          navigate(routeHref("tasks", { task: task.id }));
        }}
      />
    </Shell>
  );
}