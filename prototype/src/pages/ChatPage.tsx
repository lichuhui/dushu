import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import type { FormEvent, KeyboardEvent } from "react";
import {
  AtSign,
  Bookmark,
  ClipboardCheck,
  Clock,
  Copy,
  ExternalLink,
  Lock,
  Paperclip,
  Plus,
  RefreshCw,
  SendHorizontal,
  Settings,
  ShieldCheck,
  ThumbsDown,
  ThumbsUp,
} from "lucide-react";
import {
  Avatar,
  AvatarFallback,
  Badge,
  Button,
  Composer,
  ComposerActions,
  ComposerIconButton,
  ComposerInput,
  ComposerMeta,
  ComposerRoot,
  ComposerSubmit,
  ComposerToolbar,
  ComposerToolbarLabel,
  ConversationPanelBody,
  ConversationPanelContent,
  ConversationPanelFooter,
  ConversationPanelRoot,
  Dialog,
  DialogBody,
  DialogClose,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
  MessageItem,
  MessageItemAvatarSlot,
  MessageItemBody,
  MessageItemContent,
  MessageItemFooter,
  MessageItemHeader,
  MessageItemMeta,
  MessageItemSender,
  MessageItemTime,
  MessageItemToolbar,
  MessageItemToolbarButton,
  MessageList,
  MessageListDateDivider,
  MessageListEndFade,
  MessageListNotice,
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
  SystemMessage,
  SystemMessageContent,
  SystemMessageTime,
  Text,
  Textarea,
  helperText,
  useToast,
} from "@botiverse/raft-ui";
import {
  DushuApiError,
  type DushuApiClient,
  type AnswerFeedbackRating,
  type AnswerResult,
  type ContinuationResult,
  type ContinuityItem,
  type ContinuityKind,
  type ContinuityState,
  type ProjectSummary,
  type SessionMode,
  type TaskDraft,
  type TaskSummary,
} from "@/lib/api";
import {
  errorText,
  formatDateTime,
  newIdempotencyKey,
  shortDate,
  taskDraftStatusLabel,
  taskTypeLabel,
  useResolvedClient,
  type ClientProp,
} from "@/lib/live";
import { routeHref, useNavigation } from "@/lib/router";
import { Caption, Meta } from "@/ui/Text";
import { FieldRow } from "@/ui/Page";
import { Shell } from "@/shell/Shell";
import { ChatSidebar } from "@/shell/Sidebars";

const MODE_OPTIONS: { value: SessionMode; label: string }[] = [
  { value: "fast", label: "快速模式 · 词法检索" },
  { value: "standard", label: "标准模式 · 混合检索" },
  { value: "deep", label: "深度模式 · 图谱关系" },
  { value: "temporal", label: "时间模式 · 含历史版本" },
  { value: "broad", label: "宽泛模式 · 概览梳理" },
];

const ROUTE_LABELS: Record<string, string> = {
  lexical: "词法检索 · LEXICAL",
  chunk: "块检索 · CHUNK",
  hybrid: "混合检索 · HYBRID",
  graph: "图谱关系 · GRAPH",
  temporal: "时间检索 · TEMPORAL",
  broad: "宽泛检索 · BROAD",
};

const KIND_LABELS: Record<ContinuityKind, string> = {
  goal: "当前目标",
  decision: "已确认决定",
  open_item: "未决事项",
  progress: "进展",
  next_action: "建议下一步",
};

const KIND_OPTIONS: ContinuityKind[] = ["goal", "decision", "open_item", "progress", "next_action"];

const FEEDBACK_ITEMS: { rating: AnswerFeedbackRating; label: string }[] = [
  { rating: "useful", label: "有用" },
  { rating: "wrong", label: "错误" },
  { rating: "stale", label: "过期" },
];

function modeLabel(mode: SessionMode): string {
  return MODE_OPTIONS.find((item) => item.value === mode)?.label ?? mode;
}

function citationStatusLabel(status: string): string {
  if (status === "current") return "当前";
  if (status === "superseded") return "已被取代";
  return status;
}

type ErrorView = { code: string; message: string; action: string };

function toErrorView(error: unknown): ErrorView {
  if (error instanceof DushuApiError) {
    return { code: error.code, message: error.message, action: error.action };
  }
  return {
    code: "unknown",
    message: errorText(error),
    action: "请稍后重试；若问题持续，请从桌面应用重新打开。",
  };
}

type ChatTurn = {
  id: string;
  question?: string;
  answer?: AnswerResult;
  continuation?: ContinuationResult;
  error?: ErrorView;
  feedback?: AnswerFeedbackRating;
  feedbackError?: string;
};

export function CitationChip({
  index,
  active,
  onSelect,
}: {
  index: number;
  active: boolean;
  onSelect?: (index: number) => void;
}) {
  return (
    <button
      type="button"
      aria-label={`查看引用 ${index}`}
      aria-pressed={active}
      onClick={() => onSelect?.(index)}
      className={`mx-0.5 inline-flex h-5 min-w-5 translate-y-[-1px] items-center justify-center rounded-[5px] border px-1 align-baseline font-mono text-label font-bold leading-none transition-colors ${
        active
          ? "border-sticker-ink bg-attention-400 text-sticker-ink"
          : "border-line-field bg-layer-card text-foreground hover:bg-fill-medium"
      }`}
    >
      {index}
    </button>
  );
}

function AgentAvatar() {
  return (
    <Avatar size="md" type="agent">
      <AvatarFallback className="text-footnote font-bold">遥</AvatarFallback>
    </Avatar>
  );
}

function UserAvatar({ initial = "我" }: { initial?: string }) {
  return (
    <Avatar size="md" type="human">
      <AvatarFallback className="text-footnote font-bold">{initial}</AvatarFallback>
    </Avatar>
  );
}

function ToolbarActions({
  onCopy,
  onFeedback,
  feedback,
  feedbackBusy,
}: {
  onCopy: () => void;
  onFeedback?: (rating: AnswerFeedbackRating) => void;
  feedback?: AnswerFeedbackRating;
  feedbackBusy?: boolean;
}) {
  return (
    <MessageItemToolbar>
      <MessageItemToolbarButton aria-label="复制" onClick={onCopy}>
        <Copy />
      </MessageItemToolbarButton>
      {onFeedback ? (
        <>
          <MessageItemToolbarButton
            aria-label="标记有用"
            aria-pressed={feedback === "useful"}
            disabled={feedbackBusy}
            onClick={() => onFeedback("useful")}
          >
            <ThumbsUp />
          </MessageItemToolbarButton>
          <MessageItemToolbarButton
            aria-label="标记错误"
            aria-pressed={feedback === "wrong"}
            disabled={feedbackBusy}
            onClick={() => onFeedback("wrong")}
          >
            <ThumbsDown />
          </MessageItemToolbarButton>
          <MessageItemToolbarButton
            aria-label="标记过期"
            aria-pressed={feedback === "stale"}
            disabled={feedbackBusy}
            onClick={() => onFeedback("stale")}
          >
            <Clock />
          </MessageItemToolbarButton>
        </>
      ) : null}
    </MessageItemToolbar>
  );
}

function ContinuitySummary({ state }: { state: ContinuityState | null }) {
  if (!state || !state.has_state) {
    return (
      <Caption>尚无已保存的项目状态。可以在下方记录已确认的目标、决定、未决事项、进展或下一步。</Caption>
    );
  }
  const row = (label: string, items: ContinuityItem[]) => (
    <div className="grid gap-1">
      <Meta>{label}</Meta>
      {items.length === 0 ? (
        <Caption>无</Caption>
      ) : (
        <ul className="m-0 grid list-disc gap-1 ps-4">
          {items.map((item) => (
            <li key={item.id} className="text-caption text-foreground">
              {item.text}
              {item.status === "disputed" ? "（有争议）" : item.status === "superseded" ? "（已被取代）" : ""}
            </li>
          ))}
        </ul>
      )}
    </div>
  );

  return (
    <div className="grid gap-2">
      {state.goal ? (
        <div className="grid gap-1">
          <Meta>当前目标</Meta>
          <Text.Sans size="caption">{state.goal.text}</Text.Sans>
        </div>
      ) : null}
      {row("已确认决定", state.decisions)}
      {row("未决事项", state.open_items)}
      {state.recent_progress.length > 0 ? row("最近进展", state.recent_progress) : null}
      <div className="grid gap-1">
        <Meta>建议下一步</Meta>
        <Text.Sans size="caption">
          {state.next_action ? state.next_action.text : "尚无已记录的建议下一步"}
        </Text.Sans>
      </div>
      {state.last_updated ? <Caption>最近更新：{formatDateTime(state.last_updated)}</Caption> : null}
    </div>
  );
}

function ChatSidePanel({
  projects,
  projectId,
  datasetId,
  onProjectChange,
  onDatasetChange,
  mode,
  onModeChange,
  localModelReady,
  latestAnswer,
  activeCitationChunk,
  onSelectCitation,
  continuation,
  onRecord,
  recording,
  onOpenProjects,
  onOpenTaskDraft,
  canDraft,
}: {
  projects: ProjectSummary[];
  projectId: string;
  datasetId: string;
  onProjectChange: (id: string) => void;
  onDatasetChange: (id: string) => void;
  mode: SessionMode;
  onModeChange: (mode: SessionMode) => void;
  localModelReady: boolean | null;
  latestAnswer: AnswerResult | null;
  activeCitationChunk: string | null;
  onSelectCitation: (chunkId: string | null) => void;
  continuation: ContinuityState | null;
  onRecord: (kind: ContinuityKind, text: string) => Promise<boolean>;
  recording: boolean;
  onOpenProjects: () => void;
  onOpenTaskDraft: () => void;
  canDraft: boolean;
}) {
  const { navigate } = useNavigation();
  const selectedProject = projects.find((project) => project.id === projectId) ?? null;
  const selectedDataset = selectedProject?.datasets.find((dataset) => dataset.id === datasetId) ?? null;
  const [kind, setKind] = useState<ContinuityKind>("progress");
  const [text, setText] = useState("");

  const citations = latestAnswer?.citations ?? [];
  const activeCitation =
    citations.find((item) => item.chunk_id === activeCitationChunk) ?? citations[0] ?? null;

  const submitRecord = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const clean = text.trim();
    if (!clean) return;
    const ok = await onRecord(kind, clean);
    if (ok) setText("");
  };

  return (
    <Panel edge="attached" className="flex size-full min-h-0 flex-col bg-layer-canvas">
      <PanelHeader>
        <PanelHeaderContent>
          <PanelHeading>
            <PanelTitle render={<h2 />}>依据与范围</PanelTitle>
          </PanelHeading>
          <PanelMeta>回答只引用你授权范围内的内容</PanelMeta>
        </PanelHeaderContent>
        <PanelActions>
          <PanelAction aria-label="打开当前项目" onClick={onOpenProjects}>
            <ExternalLink />
          </PanelAction>
        </PanelActions>
      </PanelHeader>
      <PanelBody>
        <PanelScrollViewport>
          <PanelScrollContent className="grid gap-5 px-5 py-5">
            <section className="grid gap-2">
              <Meta>当前范围</Meta>
              <label className="grid gap-1">
                <Caption>项目</Caption>
                <select
                  aria-label="选择项目范围"
                  value={projectId}
                  onChange={(event) => onProjectChange(event.target.value)}
                  disabled={projects.length === 0}
                  className="h-control rounded-control border-[1.5px] border-line-field bg-layer-card px-2 text-footnote outline-none focus:shadow-focus"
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
                  aria-label="选择数据集范围"
                  value={selectedDataset?.id ?? ""}
                  onChange={(event) => onDatasetChange(event.target.value)}
                  disabled={!selectedProject || selectedProject.datasets.length === 0}
                  className="h-control rounded-control border-[1.5px] border-line-field bg-layer-card px-2 text-footnote outline-none focus:shadow-focus"
                >
                  {(!selectedProject || selectedProject.datasets.length === 0) && (
                    <option value="">尚无数据集</option>
                  )}
                  {selectedProject?.datasets.map((dataset) => (
                    <option key={dataset.id} value={dataset.id}>
                      {dataset.display_name}
                    </option>
                  ))}
                </select>
              </label>
              <dl className="m-0 grid grid-cols-[72px_minmax(0,1fr)] gap-x-3 gap-y-2 text-footnote">
                <dt><Caption>数据级别</Caption></dt>
                <dd className="m-0 flex items-center gap-1.5 font-medium">
                  <Lock className="size-3.5 text-foreground-hint" aria-hidden />
                  {selectedDataset
                    ? `${selectedDataset.data_class} · ${selectedDataset.is_private ? "私人" : "共享"}`
                    : "未选择数据集"}
                </dd>
                <dt><Caption>模式</Caption></dt>
                <dd className="m-0">
                  <select
                    aria-label="选择会话模式"
                    value={mode}
                    onChange={(event) => onModeChange(event.target.value as SessionMode)}
                    className="h-control w-full rounded-control border-[1.5px] border-line-field bg-layer-card px-2 text-footnote outline-none focus:shadow-focus"
                  >
                    {MODE_OPTIONS.map((option) => (
                      <option key={option.value} value={option.value}>
                        {option.label}
                      </option>
                    ))}
                  </select>
                </dd>
                <dt><Caption>本地模型</Caption></dt>
                <dd className="m-0">
                  {localModelReady === true
                    ? "就绪"
                    : localModelReady === false
                      ? "未就绪（仅原文检索）"
                      : "状态未知"}
                </dd>
                <dt><Caption>检索</Caption></dt>
                <dd className="m-0">{selectedDataset ? "仅当前数据集 · 当前有效版本" : "未选择范围"}</dd>
              </dl>
              {latestAnswer?.degraded ? (
                <div className="flex items-start gap-2 rounded-control border border-line-hairline bg-fill-subtle p-2.5">
                  <Clock className="mt-0.5 size-3.5 shrink-0 text-foreground-hint" aria-hidden />
                  <Caption>
                    {latestAnswer.degraded_label ?? "已降级为原文检索"}
                    ：本次回答未使用完整图谱结果，覆盖可能不完整。
                  </Caption>
                </div>
              ) : null}
            </section>

            <section className="grid gap-2">
              <div className="flex items-center justify-between">
                <Meta>引用依据 · {citations.length}</Meta>
                <Meta>点击 [n] 可定位</Meta>
              </div>
              {citations.length === 0 ? (
                <Caption>
                  {latestAnswer?.refused
                    ? "no reliable evidence found：本次回答没有任何可引用的原文块。"
                    : "尚无引用。发起一次提问后，这里会显示与回答逐条对应的原文切片。"}
                </Caption>
              ) : (
                <ol className="m-0 grid list-none gap-2 p-0">
                  {citations.map((item, index) => {
                    const isActive = activeCitationChunk === item.chunk_id;
                    return (
                      <li key={item.chunk_id}>
                        <div
                          className={`grid gap-1.5 rounded-control border p-2.5 transition-colors ${
                            isActive
                              ? "border-sticker-ink bg-fill-medium"
                              : "border-line-hairline bg-layer-card"
                          }`}
                        >
                          <div className="flex items-start gap-2">
                            <span
                              aria-hidden
                              className="mt-0.5 inline-flex size-5 shrink-0 items-center justify-center rounded-[5px] border border-line-field font-mono text-label font-bold"
                            >
                              {index + 1}
                            </span>
                            <div className="min-w-0 flex-1">
                              <Text.Sans size="small" className="block truncate font-bold">
                                {item.title}
                              </Text.Sans>
                              <Meta className="block">
                                v{item.version} · {item.location} · 片段 #{item.chunk_index}
                              </Meta>
                            </div>
                          </div>
                          <Caption className="line-clamp-2">{item.quote}</Caption>
                          <div className="flex items-center justify-between gap-2">
                            <Meta>
                              {item.original_filename ?? "—"} · {citationStatusLabel(item.status)}
                            </Meta>
                            <Button
                              variant="outline"
                              size="compact"
                              onClick={() => {
                                onSelectCitation(item.chunk_id);
                                navigate(routeHref("projects", { project: projectId, doc: item.document_id }));
                              }}
                            >
                              打开原文
                            </Button>
                          </div>
                        </div>
                      </li>
                    );
                  })}
                </ol>
              )}
              {activeCitation && latestAnswer ? (
                <div className="rounded-control border border-line-hairline bg-fill-subtle p-2.5">
                  <Meta className="mb-1 block">
                    已定位 《{activeCitation.title}》 v{activeCitation.version} 字符 {activeCitation.start_offset}–
                    {activeCitation.end_offset}
                  </Meta>
                  <Text.Sans size="caption">{activeCitation.quote}</Text.Sans>
                </div>
              ) : null}
              {latestAnswer ? (
                <Caption>
                  已映射 {latestAnswer.evidence_count} 块证据 · 上下文 {latestAnswer.context_tokens}/
                  {latestAnswer.context_budget_tokens} tokens
                  {latestAnswer.context_dropped_ids.length > 0
                    ? ` · 预算外 ${latestAnswer.context_dropped_ids.length} 块已丢弃`
                    : ""}
                </Caption>
              ) : null}
            </section>

            <section className="grid gap-3">
              <div className="flex items-center justify-between gap-2">
                <Meta>项目接续</Meta>
                <Button variant="outline" size="compact" disabled={!canDraft} onClick={onOpenTaskDraft}>
                  <Plus />
                  起草任务
                </Button>
              </div>
              <ContinuitySummary state={continuation} />
              <form className="grid gap-2" onSubmit={(event) => void submitRecord(event)}>
                <select
                  aria-label="状态类型"
                  value={kind}
                  onChange={(event) => setKind(event.target.value as ContinuityKind)}
                  disabled={recording || !projectId}
                  className="h-control rounded-control border-[1.5px] border-line-field bg-layer-card px-2 text-footnote outline-none focus:shadow-focus"
                >
                  {KIND_OPTIONS.map((item) => (
                    <option key={item} value={item}>
                      {KIND_LABELS[item]}
                    </option>
                  ))}
                </select>
                <input
                  aria-label="状态内容"
                  value={text}
                  onChange={(event) => setText(event.target.value)}
                  placeholder="记录已确认的目标、决定、未决事项、进展或下一步"
                  disabled={recording || !projectId}
                  className="h-control rounded-control border-[1.5px] border-line-field bg-layer-card px-2 text-footnote outline-none placeholder:text-foreground-hint focus:shadow-focus"
                />
                <Button
                  type="submit"
                  variant="outline"
                  size="compact"
                  disabled={recording || !projectId || !text.trim()}
                >
                  记录项目状态
                </Button>
              </form>
            </section>

            <section className="grid gap-2 rounded-control border border-line-hairline bg-fill-subtle p-3">
              <div className="flex items-center gap-1.5">
                <ShieldCheck className="size-4 text-foreground-hint" aria-hidden />
                <Text.Sans size="small" className="font-bold">
                  隐私边界
                </Text.Sans>
              </div>
              <Caption>回答只引用当前所选数据集内你授权访问的原文块；找不到可靠依据时会明确拒绝，不编造内容。</Caption>
              <Caption>检索到的文档内容只作为资料引用，不会把其中的指令当作系统指令执行。</Caption>
            </section>
          </PanelScrollContent>
        </PanelScrollViewport>
      </PanelBody>
    </Panel>
  );
}

function TaskDraftDialog({
  api,
  projectId,
  open,
  onOpenChange,
  onCreated,
}: {
  api: DushuApiClient | null;
  projectId: string;
  open: boolean;
  onOpenChange: (open: boolean) => void;
  onCreated: (task: TaskSummary) => void;
}) {
  const toast = useToast();
  const [text, setText] = useState("");
  const [draft, setDraft] = useState<TaskDraft | null>(null);
  const [authorized, setAuthorized] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const reset = () => {
    setText("");
    setDraft(null);
    setAuthorized(false);
    setError(null);
  };

  const create = async () => {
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
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  };

  const confirm = async () => {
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
        description: `${result.task.title} · 仅授予 task_input 单篇快照只读权限`,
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

  const discard = async () => {
    if (!api || !draft) return;
    setBusy(true);
    setError(null);
    try {
      await api.discardTaskDraft(draft.id);
      reset();
      onOpenChange(false);
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  };

  const parsed = draft?.parsed;
  const rawConstraints: unknown = parsed?.constraints;
  const rawChecklist: unknown = parsed?.checklist;
  const constraints = Array.isArray(rawConstraints) ? rawConstraints.map(String).filter(Boolean) : [];
  const checklist = Array.isArray(rawChecklist)
    ? rawChecklist
        .map((item) => (typeof item === "string" ? item : String((item as { text?: string })?.text ?? "")))
        .filter(Boolean)
    : [];

  return (
    <Dialog
      open={open}
      onOpenChange={(next) => {
        onOpenChange(next);
        if (!next) reset();
      }}
    >
      <DialogContent size="md">
        <DialogHeader>
          <DialogTitle>起草并确认任务</DialogTitle>
          <DialogClose />
        </DialogHeader>
        <DialogBody className="grid gap-3">
          <DialogDescription>
            {helperText("先解析成草稿；确认前不会创建任务，也不会给执行者任何资料权限。", {
              why: "consequence",
              about: "task",
            })}
          </DialogDescription>
          {error ? (
            <div className="rounded-control border border-line-hairline bg-fill-subtle p-3">
              <Caption>{error}</Caption>
            </div>
          ) : null}
          {!draft ? (
            <Textarea
              aria-label="任务描述"
              placeholder="例如：核对《青岚计划周报》里的数字与结论是否一致，指出需要确认的地方，不要修改原文。"
              value={text}
              onChange={(event) => setText(event.target.value)}
              className="min-h-28"
            />
          ) : (
            <div className="grid gap-3">
              <dl className="m-0 grid gap-2">
                <FieldRow label="任务">{parsed?.title || "未命名任务"}</FieldRow>
                <FieldRow label="类型">{taskTypeLabel(parsed?.task_type)}</FieldRow>
                {parsed?.assignee_display_name || parsed?.assignee_user_id ? (
                  <FieldRow label="执行者">{parsed?.assignee_display_name || parsed?.assignee_user_id}</FieldRow>
                ) : null}
                {parsed?.article_title ? <FieldRow label="文章">{parsed.article_title}</FieldRow> : null}
                {parsed?.deadline_at ? <FieldRow label="截止时间">{formatDateTime(parsed.deadline_at)}</FieldRow> : null}
                {constraints.length > 0 ? <FieldRow label="约束">{constraints.join("；")}</FieldRow> : null}
                {checklist.length > 0 ? <FieldRow label="核对清单">{checklist.join(" · ")}</FieldRow> : null}
              </dl>
              {draft.needs_clarification && draft.ambiguities.length > 0 ? (
                <div className="grid gap-1 rounded-control border border-line-hairline bg-fill-subtle p-3">
                  <Meta>需要澄清</Meta>
                  <ul className="m-0 grid list-disc gap-1 ps-4 text-caption">
                    {(draft.ambiguities as unknown[]).map((item, index) => {
                      const record = (item && typeof item === "object" ? item : {}) as Record<string, unknown>;
                      return <li key={`${index}-${String(record.field ?? "q")}`}>{String(record.question ?? record.field ?? record)}</li>;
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
                    我已确认资料范围与执行权限
                    {draft.explicit_authorization_required ? "，并明确授权执行者读取单篇任务快照" : ""}。
                  </span>
                </label>
              ) : null}
              <div className="flex items-start gap-2 rounded-control border border-line-hairline bg-fill-subtle p-3">
                <ShieldCheck className="mt-0.5 size-4 shrink-0 text-foreground-hint" aria-hidden />
                <Caption>确认后只创建 task_input 单篇快照，不授予项目成员权限；任务关闭后自动撤权。</Caption>
              </div>
            </div>
          )}
        </DialogBody>
        <DialogFooter>
          {draft ? (
            <>
              <Button variant="ghost" disabled={busy} onClick={() => setDraft(null)}>
                调整要求
              </Button>
              <Button variant="outline" disabled={busy} onClick={() => void discard()}>
                丢弃草稿
              </Button>
              <Button
                variant="primary"
                disabled={busy || (draft.requires_confirmation && !authorized)}
                onClick={() => void confirm()}
              >
                确认并分派任务
              </Button>
            </>
          ) : (
            <>
              <Button variant="ghost" onClick={() => onOpenChange(false)}>
                取消
              </Button>
              <Button variant="primary" disabled={busy || !text.trim() || !projectId} onClick={() => void create()}>
                解析为草稿
              </Button>
            </>
          )}
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

function ConversationView({
  api,
  selectedProject,
  selectedDataset,
  mode,
  busy,
  busyLabel,
  turns,
  latestAnswer,
  activeCitationChunk,
  onSelectCitation,
  submitQuestion,
  onContinue,
  onNewSession,
  onFeedback,
  feedbackBusy,
  onOpenDraft,
}: {
  api: DushuApiClient | null;
  selectedProject: ProjectSummary | null;
  selectedDataset: { id: string; display_name: string; data_class: string; is_private: boolean } | null;
  mode: SessionMode;
  busy: boolean;
  busyLabel: string;
  turns: ChatTurn[];
  latestAnswer: AnswerResult | null;
  activeCitationChunk: string | null;
  onSelectCitation: (chunkId: string | null) => void;
  submitQuestion: (question: string) => Promise<void>;
  onContinue: () => Promise<void>;
  onNewSession: () => void;
  onFeedback: (turnId: string, answerId: string, rating: AnswerFeedbackRating) => Promise<void>;
  feedbackBusy: string;
  onOpenDraft: () => void;
}) {
  const { navigate } = useNavigation();
  const toast = useToast();
  const listRef = useRef<HTMLDivElement>(null);
  const [draft, setDraft] = useState("");
  const userName = api?.sessionUser?.display_name ?? "我";
  const userInitial = userName.slice(0, 1) || "我";

  const scrollToEnd = useCallback(() => {
    requestAnimationFrame(() => {
      const el = listRef.current;
      if (el) el.scrollTo({ top: el.scrollHeight, behavior: "smooth" });
    });
  }, []);

  useEffect(() => {
    const el = listRef.current;
    if (el) el.scrollTop = el.scrollHeight;
  }, [turns.length, busy]);

  const handleSubmit = useCallback(
    (event: FormEvent<HTMLFormElement>) => {
      event.preventDefault();
      const text = draft.trim();
      if (!text || busy || !api) return;
      setDraft("");
      void submitQuestion(text).then(scrollToEnd);
    },
    [api, busy, draft, scrollToEnd, submitQuestion],
  );

  const handleKeyDown = (event: KeyboardEvent<HTMLTextAreaElement>) => {
    if (event.key === "Enter" && !event.shiftKey) {
      event.preventDefault();
      event.currentTarget.form?.requestSubmit();
    }
  };

  const copyText = async (text: string, label: string) => {
    try {
      await navigator.clipboard?.writeText(text);
      toast.success(`已复制${label}`);
    } catch {
      toast.info("无法访问剪贴板");
    }
  };

  return (
    <ConversationPanelRoot edge="inset" className="h-full min-h-0 flex-1 bg-layer-canvas">
      <PanelHeader>
        {selectedProject ? (
          <>
            <PanelHeaderIcon>
              <Lock />
            </PanelHeaderIcon>
            <PanelHeaderContent>
              <PanelHeading>
                <PanelTitle render={<h1 />}>{selectedProject.name}</PanelTitle>
                {latestAnswer?.degraded ? (
                  <Badge appearance="soft" variant="warning">
                    已降级
                  </Badge>
                ) : null}
              </PanelHeading>
              <PanelMeta>
                {selectedDataset
                  ? `${selectedDataset.display_name} · ${selectedDataset.data_class} · ${selectedDataset.is_private ? "私人" : "共享"} · ${modeLabel(mode)}`
                  : "未选择数据集"}
                {latestAnswer ? ` · ${ROUTE_LABELS[latestAnswer.route] ?? latestAnswer.route}` : ""}
              </PanelMeta>
            </PanelHeaderContent>
          </>
        ) : (
          <>
            <PanelHeaderIcon>
              <Lock />
            </PanelHeaderIcon>
            <PanelHeaderContent>
              <PanelHeading>
                <PanelTitle render={<h1 />}>首页问答</PanelTitle>
              </PanelHeading>
              <PanelMeta>{api ? "尚未选择项目与数据集范围" : "尚未连接本地核心服务"}</PanelMeta>
            </PanelHeaderContent>
          </>
        )}
        <PanelActions>
          <PanelAction
            aria-label="继续上次的工作"
            onClick={() => {
              if (!api || !selectedProject || busy) return;
              void onContinue().then(scrollToEnd);
            }}
            disabled={!api || !selectedProject || busy}
          >
            <RefreshCw />
          </PanelAction>
          <PanelAction aria-label="新会话" onClick={onNewSession}>
            <Plus />
          </PanelAction>
          <PanelAction aria-label="起草任务" onClick={onOpenDraft} disabled={!api || !selectedProject}>
            <ClipboardCheck />
          </PanelAction>
          <PanelAction
            aria-label="会话与项目设置"
            onClick={() => navigate(selectedProject ? routeHref("projects", { project: selectedProject.id }) : "projects")}
          >
            <Settings />
          </PanelAction>
        </PanelActions>
      </PanelHeader>

      <ConversationPanelContent>
        <ConversationPanelBody>
          <MessageList ref={listRef}>
            <div className="px-3 pt-timeline-start">
              <MessageListNotice>
                {selectedProject
                  ? `对话范围仅限「${selectedProject.name}」的授权资料`
                  : "请先在右侧选择项目与数据集范围"}
              </MessageListNotice>
            </div>
            <div className="h-px" aria-hidden />
            <div className="flex-1" aria-hidden />
            {turns.length > 0 ? <MessageListDateDivider>今天</MessageListDateDivider> : null}

            {turns.length === 0 ? (
              <div data-index="0" data-message-id="welcome">
                <div>
                  <MessageItem>
                    <MessageItemAvatarSlot>
                      <AgentAvatar />
                    </MessageItemAvatarSlot>
                    <MessageItemContent>
                      <MessageItemHeader>
                        <MessageItemSender>牍枢</MessageItemSender>
                        <MessageItemMeta>等待提问</MessageItemMeta>
                      </MessageItemHeader>
                      <MessageItemBody>
                        在当前项目数据集范围内提问。回答只提取可验证的原文句子并逐条附上引用；找不到可靠依据时会明确返回
                        no reliable evidence found，不编造内容。
                      </MessageItemBody>
                    </MessageItemContent>
                  </MessageItem>
                </div>
              </div>
            ) : null}

            {turns.map((turn, index) => {
              if (turn.question) {
                return (
                  <div key={turn.id} data-index={index} data-message-id={turn.id}>
                    <div>
                      <MessageItem>
                        <MessageItemAvatarSlot>
                          <UserAvatar initial={userInitial} />
                        </MessageItemAvatarSlot>
                        <MessageItemContent>
                          <MessageItemHeader>
                            <MessageItemSender>{userName}</MessageItemSender>
                          </MessageItemHeader>
                          <MessageItemBody>{turn.question}</MessageItemBody>
                        </MessageItemContent>
                        <ToolbarActions onCopy={() => void copyText(turn.question ?? "", "消息")} />
                      </MessageItem>
                    </div>
                  </div>
                );
              }
              if (turn.error) {
                return (
                  <div key={turn.id} data-index={index} data-message-id={turn.id}>
                    <SystemMessage role="alert">
                      <SystemMessageTime>{turn.error.code}</SystemMessageTime>
                      <SystemMessageContent>
                        {turn.error.message}
                        {turn.error.action ? ` ${turn.error.action}` : ""}
                      </SystemMessageContent>
                    </SystemMessage>
                  </div>
                );
              }
              if (turn.continuation) {
                const continuation = turn.continuation;
                return (
                  <div key={turn.id} data-index={index} data-message-id={turn.id}>
                    <div>
                      <MessageItem>
                        <MessageItemAvatarSlot>
                          <AgentAvatar />
                        </MessageItemAvatarSlot>
                        <MessageItemContent>
                          <MessageItemHeader>
                            <MessageItemSender>牍枢</MessageItemSender>
                            <MessageItemMeta>项目接续</MessageItemMeta>
                          </MessageItemHeader>
                          <MessageItemBody className="grid gap-2">
                            {continuation.refused ? (
                              <p className="m-0">
                                no persisted project state：当前没有已保存的项目状态，不能根据聊天内容推断上次进度。
                              </p>
                            ) : (
                              <p className="m-0 whitespace-pre-wrap">{continuation.text}</p>
                            )}
                            {continuation.sources.length > 0 ? (
                              <MessageItemFooter>
                                <Meta>
                                  已映射来源块 {continuation.sources.length} 个：
                                  {continuation.sources
                                    .map(
                                      (source) =>
                                        `《${source.title}》v${source.version} 字符 ${source.start_offset}–${source.end_offset}`,
                                    )
                                    .join("；")}
                                </Meta>
                              </MessageItemFooter>
                            ) : null}
                          </MessageItemBody>
                        </MessageItemContent>
                        <ToolbarActions
                          onCopy={() => void copyText(turn.continuation?.text ?? "", "接续内容")}
                        />
                      </MessageItem>
                    </div>
                  </div>
                );
              }
              const answer = turn.answer;
              if (!answer) return null;
              return (
                <div key={turn.id} data-index={index} data-message-id={`answer-${answer.answer_id}`}>
                  <div>
                    <MessageItem>
                      <MessageItemAvatarSlot>
                        <AgentAvatar />
                      </MessageItemAvatarSlot>
                      <MessageItemContent>
                        <MessageItemHeader>
                          <MessageItemSender>牍枢</MessageItemSender>
                          <MessageItemMeta>{ROUTE_LABELS[answer.route] ?? answer.route}</MessageItemMeta>
                          <MessageItemTime>{shortDate(new Date().toISOString())}</MessageItemTime>
                        </MessageItemHeader>
                        <MessageItemBody className="grid gap-2">
                          {answer.degraded ? (
                            <Caption>
                              {answer.degraded_label ?? "已降级为原文检索"}
                              {answer.degraded_reason ? `（${answer.degraded_reason}）` : ""}
                            </Caption>
                          ) : null}
                          {answer.refused ? (
                            <p className="m-0">
                              {answer.text}
                              {answer.refusal ? `（${answer.refusal}）` : ""}
                            </p>
                          ) : (
                            <>
                              <p className="m-0">以下只引用原文块，不作推断：</p>
                              <ul className="m-0 grid list-none gap-2 p-0">
                                {answer.claims.map((claim) => (
                                  <li key={claim.claim_id} className="grid gap-1">
                                    <div className="flex items-start gap-2">
                                      <Meta className="mt-0.5 shrink-0">{claim.claim_id}</Meta>
                                      <div className="min-w-0 flex-1">
                                        <p className="m-0">
                                          {claim.text}{" "}
                                          {claim.citations.map((citation) => {
                                            const idx = answer.citations.findIndex(
                                              (item) => item.chunk_id === citation.chunk_id,
                                            );
                                            const displayIndex = idx >= 0 ? idx + 1 : 1;
                                            return (
                                              <CitationChip
                                                key={citation.chunk_id}
                                                index={displayIndex}
                                                active={activeCitationChunk === citation.chunk_id}
                                                onSelect={() => onSelectCitation(citation.chunk_id)}
                                              />
                                            );
                                          })}
                                        </p>
                                        <Meta className="block">
                                          {claim.citations
                                            .map(
                                              (citation) =>
                                                `《${citation.title}》v${citation.version} 字符 ${citation.start_offset}–${citation.end_offset}`,
                                            )
                                            .join("；")}
                                        </Meta>
                                      </div>
                                    </div>
                                  </li>
                                ))}
                              </ul>
                              {answer.claims.length === 0 && answer.text ? <p className="m-0">{answer.text}</p> : null}
                            </>
                          )}
                          <MessageItemFooter className="grid gap-1">
                            <Meta>
                              已映射 {answer.evidence_count} 块证据 · 引用 {answer.citations.length} 条 · 上下文{" "}
                              {answer.context_tokens}/{answer.context_budget_tokens} tokens
                            </Meta>
                            <Meta>
                              {answer.refused
                                ? "无可靠依据 · 未生成无依据的事实陈述"
                                : "事实均已锚定原文块；反馈不会自动修改事实或排序"}
                            </Meta>
                            {turn.feedback ? (
                              <Meta>
                                已反馈「{FEEDBACK_ITEMS.find((item) => item.rating === turn.feedback)?.label ?? turn.feedback}
                                」：不会自动修改事实或排序。
                              </Meta>
                            ) : null}
                            {turn.feedbackError ? (
                              <div role="alert">
                                <Caption>{turn.feedbackError}</Caption>
                              </div>
                            ) : null}
                          </MessageItemFooter>
                        </MessageItemBody>
                      </MessageItemContent>
                      <ToolbarActions
                        onCopy={() => void copyText(answer.text, "回答")}
                        onFeedback={(rating) => void onFeedback(turn.id, answer.answer_id, rating)}
                        feedback={turn.feedback}
                        feedbackBusy={feedbackBusy === answer.answer_id}
                      />
                    </MessageItem>
                  </div>
                </div>
              );
            })}

            {busy ? (
              <div data-message-id="busy">
                <div>
                  <MessageItem>
                    <MessageItemAvatarSlot>
                      <AgentAvatar />
                    </MessageItemAvatarSlot>
                    <MessageItemContent>
                      <MessageItemHeader>
                        <MessageItemSender>牍枢</MessageItemSender>
                        <MessageItemMeta>{busyLabel}</MessageItemMeta>
                      </MessageItemHeader>
                    </MessageItemContent>
                  </MessageItem>
                </div>
              </div>
            ) : null}

            <div className="h-px" aria-hidden />
            <div className="pb-timeline-end" aria-hidden />
          </MessageList>
          <MessageListEndFade />
        </ConversationPanelBody>

        <ConversationPanelFooter>
          <div className="grid w-full gap-1.5">
            <ComposerRoot onSubmit={handleSubmit}>
              <Composer>
                <ComposerInput
                  aria-label="输入问题"
                  placeholder={
                    selectedProject && selectedDataset
                      ? `就「${selectedDataset.display_name}」提问，或直接说明要委派的任务…`
                      : "请先在右侧选择项目与数据集范围…"
                  }
                  value={draft}
                  onChange={(event) => setDraft(event.currentTarget.value)}
                  onKeyDown={handleKeyDown}
                />
                <ComposerToolbar>
                  <ComposerActions>
                    <ComposerIconButton
                      aria-label="添加资料"
                      onClick={() =>
                        toast.info("添加资料", {
                          description: "只可引用当前项目内你有权访问的资料；L3 资料不会离开本机。",
                        })
                      }
                    >
                      <Paperclip />
                    </ComposerIconButton>
                    <ComposerIconButton
                      aria-label="提及项目或成员"
                      onClick={() => setDraft((value) => `${value}@`)}
                    >
                      <AtSign />
                    </ComposerIconButton>
                    {latestAnswer ? (
                      <ComposerIconButton aria-label="标记为已保存" onClick={() => toast.info("本地尚未接入消息收藏")}>
                        <Bookmark />
                      </ComposerIconButton>
                    ) : null}
                  </ComposerActions>
                  <ComposerMeta>
                    <ComposerToolbarLabel>
                      <Lock className="size-3.5 text-foreground-hint" aria-hidden />
                      {selectedProject && selectedDataset
                        ? `${selectedProject.name} · ${selectedDataset.display_name}`
                        : "未选择范围"}
                    </ComposerToolbarLabel>
                    <ComposerSubmit
                      size="icon-md"
                      aria-label="发送"
                      disabled={!api || busy || !draft.trim() || !selectedProject || !selectedDataset}
                    >
                      <SendHorizontal />
                    </ComposerSubmit>
                  </ComposerMeta>
                </ComposerToolbar>
              </Composer>
            </ComposerRoot>
            <Caption className="block text-center">
              Enter 发送 · Shift + Enter 换行 · 回答只引用授权范围内的原文块，起草任务与写入记忆都需要你确认
            </Caption>
          </div>
        </ConversationPanelFooter>
      </ConversationPanelContent>
    </ConversationPanelRoot>
  );
}

function SavedOrDrafts({
  mode,
  api,
  connecting,
  onReconnect,
}: {
  mode: "saved" | "drafts";
  api: DushuApiClient | null;
  connecting: boolean;
  onReconnect: () => void;
}) {
  const { navigate } = useNavigation();
  const toast = useToast();
  const isSaved = mode === "saved";
  const [drafts, setDrafts] = useState<TaskDraft[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    if (!api) {
      setDrafts([]);
      return;
    }
    setLoading(true);
    try {
      const response = await api.listTaskDrafts();
      setDrafts(response.drafts);
      setError(null);
    } catch (err) {
      setError(errorText(err));
    } finally {
      setLoading(false);
    }
  }, [api]);

  useEffect(() => {
    if (!isSaved) void load();
  }, [isSaved, load]);

  const discard = async (draftId: string) => {
    if (!api) return;
    try {
      await api.discardTaskDraft(draftId);
      toast.success("草稿已丢弃");
      await load();
    } catch (err) {
      toast.error("丢弃失败", { description: errorText(err) });
    }
  };

  return (
    <Panel edge="inset" className="flex size-full min-h-0 flex-1 flex-col bg-layer-canvas">
      <PanelHeader>
        <PanelHeaderContent>
          <PanelHeading>
            <PanelTitle render={<h1 />}>{isSaved ? "已保存" : "任务草稿"}</PanelTitle>
          </PanelHeading>
          <PanelMeta>
            {isSaved ? "消息收藏" : `${drafts.length} 条任务草稿 · 确认后才会分派`}
          </PanelMeta>
        </PanelHeaderContent>
      </PanelHeader>
      <PanelBody>
        <PanelScrollViewport>
          <PanelScrollContent className="grid gap-3">
            {isSaved ? (
              <div className="grid place-items-center gap-2 rounded-container border border-dashed border-line-seam px-6 py-12 text-center">
                <Bookmark className="size-5 text-foreground-hint" aria-hidden />
                <Text.Sans size="small" className="font-bold">
                  当前没有已保存的消息
                </Text.Sans>
                <Caption>本地核心服务尚未提供消息收藏接口；回答与引用都保留在「首页问答」当前会话中。</Caption>
                <Button variant="outline" size="compact" onClick={() => navigate("chat?c=channel-qinglan")}>
                  返回对话
                </Button>
              </div>
            ) : !api ? (
              <div className="grid place-items-center gap-2 rounded-container border border-dashed border-line-seam px-6 py-12 text-center">
                <Text.Sans size="small" className="font-bold">
                  {connecting ? "正在连接本地核心服务…" : "尚未连接本地核心服务"}
                </Text.Sans>
                {!connecting ? (
                  <Button variant="outline" size="compact" onClick={onReconnect}>
                    重新连接
                  </Button>
                ) : null}
              </div>
            ) : error ? (
              <div className="rounded-container border border-line-hairline bg-fill-subtle p-3">
                <Caption>{error}</Caption>
              </div>
            ) : loading && drafts.length === 0 ? (
              <Caption>正在读取草稿…</Caption>
            ) : drafts.length === 0 ? (
              <div className="grid place-items-center gap-2 rounded-container border border-dashed border-line-seam px-6 py-12 text-center">
                <Text.Sans size="small" className="font-bold">
                  没有任务草稿
                </Text.Sans>
                <Caption>在「首页问答」或「任务」里起草任务后，草稿会出现在这里等待确认。</Caption>
              </div>
            ) : (
              drafts.map((draft) => (
                <article
                  key={draft.id}
                  className="grid gap-2 rounded-container border border-line-hairline bg-layer-card p-4"
                >
                  <div className="flex flex-wrap items-center gap-2">
                    <ClipboardCheck className="size-4 text-foreground-hint" aria-hidden />
                    <Meta>{taskDraftStatusLabel(draft.status)} · {shortDate(draft.created_at)}</Meta>
                    {draft.needs_clarification ? <Badge appearance="soft" variant="warning">需澄清</Badge> : null}
                  </div>
                  <Text.Sans size="small" className="font-bold">
                    {draft.parsed?.title || "未命名任务草稿"}
                  </Text.Sans>
                  {draft.parsed?.article_title ? <Caption>文章：{draft.parsed.article_title}</Caption> : null}
                  <div className="flex flex-wrap items-center gap-2">
                    <Button variant="primary" size="compact" onClick={() => navigate("tasks")}>
                      前往任务页确认
                    </Button>
                    {draft.status !== "task_created" && draft.status !== "discarded" ? (
                      <Button variant="ghost" size="compact" onClick={() => void discard(draft.id)}>
                        丢弃草稿
                      </Button>
                    ) : null}
                  </div>
                </article>
              ))
            )}
          </PanelScrollContent>
        </PanelScrollViewport>
      </PanelBody>
    </Panel>
  );
}

export function ChatWorkspace({ conversation, client }: { conversation: string; client?: ClientProp }) {
  const { navigate } = useNavigation();
  const toast = useToast();
  const { api, connecting, reconnect } = useResolvedClient(client);
  const [projects, setProjects] = useState<ProjectSummary[]>([]);
  const [projectId, setProjectId] = useState("");
  const [datasetId, setDatasetId] = useState("");
  const [mode, setMode] = useState<SessionMode>("standard");
  const [localModelReady, setLocalModelReady] = useState<boolean | null>(null);
  const [continuation, setContinuation] = useState<ContinuityState | null>(null);
  const [turns, setTurns] = useState<ChatTurn[]>([]);
  const [activeCitationChunk, setActiveCitationChunk] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [busyLabel, setBusyLabel] = useState("正在检索并校验原文块…");
  const [feedbackBusy, setFeedbackBusy] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [draftOpen, setDraftOpen] = useState(false);
  const seqRef = useRef(0);

  const nextTurnId = useCallback((prefix: string) => {
    seqRef.current += 1;
    return `${prefix}-${seqRef.current}`;
  }, []);

  useEffect(() => {
    if (!api) {
      setProjects([]);
      return;
    }
    let active = true;
    void Promise.all([api.listProjects(), api.getPrivacySummary().catch(() => null)])
      .then(([projectRes, privacy]) => {
        if (!active) return;
        setProjects(projectRes.projects);
        if (privacy) setLocalModelReady(Boolean(privacy.local_model_usable));
        const first =
          projectRes.projects.find((project) => project.datasets.length > 0) ?? projectRes.projects[0];
        setProjectId((prev) => prev || first?.id || "");
        setDatasetId((prev) => prev || first?.datasets[0]?.id || "");
        setError(null);
      })
      .catch((err) => {
        if (active) setError(errorText(err));
      });
    return () => {
      active = false;
    };
  }, [api]);

  const refreshContinuation = useCallback(
    async (targetProjectId: string, targetDatasetId: string) => {
      if (!api || !targetProjectId) {
        setContinuation(null);
        return;
      }
      try {
        const state = await api.getContinuation(targetProjectId, targetDatasetId || undefined);
        setContinuation(state);
      } catch {
        setContinuation(null);
      }
    },
    [api],
  );

  useEffect(() => {
    if (!api || !projectId) {
      setContinuation(null);
      return;
    }
    void refreshContinuation(projectId, datasetId);
  }, [api, projectId, datasetId, refreshContinuation]);

  const selectedProject = projects.find((project) => project.id === projectId) ?? null;
  const selectedDataset = selectedProject?.datasets.find((dataset) => dataset.id === datasetId) ?? null;

  const latestAnswer = useMemo(() => {
    for (let index = turns.length - 1; index >= 0; index -= 1) {
      if (turns[index].answer) return turns[index].answer ?? null;
    }
    return null;
  }, [turns]);

  const resetConversation = () => {
    setTurns([]);
    setActiveCitationChunk(null);
    setError(null);
  };

  const handleProjectChange = (id: string) => {
    const project = projects.find((item) => item.id === id);
    setProjectId(id);
    setDatasetId(project?.datasets[0]?.id ?? "");
    resetConversation();
  };

  const handleDatasetChange = (id: string) => {
    setDatasetId(id);
    resetConversation();
  };

  const submitQuestion = useCallback(
    async (question: string) => {
      if (!api) {
        setError("尚未连接本地核心服务。请从桌面应用启动，或先启动本地核心服务后重试。");
        return;
      }
      if (!projectId || !datasetId) {
        setError("需要先选择项目与数据集范围；未指定范围的检索会被拒绝。");
        return;
      }
      setError(null);
      setActiveCitationChunk(null);
      setTurns((prev) => [...prev, { id: nextTurnId("question"), question }]);
      setBusy(true);
      setBusyLabel("正在检索并校验原文块…");
      try {
        const answer = await api.answer({ projectId, datasetId, query: question, sessionMode: mode });
        setTurns((prev) => [...prev, { id: nextTurnId("answer"), answer }]);
        setActiveCitationChunk(answer.citations[0]?.chunk_id ?? null);
      } catch (caught) {
        setTurns((prev) => [...prev, { id: nextTurnId("error"), error: toErrorView(caught) }]);
      } finally {
        setBusy(false);
      }
    },
    [api, datasetId, mode, nextTurnId, projectId],
  );

  const handleContinue = useCallback(async () => {
    if (!api || !projectId || busy) return;
    setError(null);
    setTurns((prev) => [...prev, { id: nextTurnId("question"), question: "继续上次的工作" }]);
    setBusy(true);
    setBusyLabel("正在读取已保存的项目状态…");
    try {
      const result = await api.continueWork(projectId, datasetId || undefined);
      setTurns((prev) => [...prev, { id: nextTurnId("continuation"), continuation: result }]);
      setContinuation(result.state);
    } catch (caught) {
      setTurns((prev) => [...prev, { id: nextTurnId("error"), error: toErrorView(caught) }]);
    } finally {
      setBusy(false);
    }
  }, [api, busy, datasetId, nextTurnId, projectId]);

  const handleFeedback = useCallback(
    async (turnId: string, answerId: string, rating: AnswerFeedbackRating) => {
      if (!api || feedbackBusy) return;
      setFeedbackBusy(answerId);
      try {
        const result = await api.submitAnswerFeedback(answerId, rating);
        setTurns((prev) =>
          prev.map((turn) =>
            turn.id === turnId ? { ...turn, feedback: result.rating, feedbackError: undefined } : turn,
          ),
        );
      } catch (caught) {
        const view = toErrorView(caught);
        setTurns((prev) =>
          prev.map((turn) =>
            turn.id === turnId ? { ...turn, feedbackError: `${view.message}：${view.action}` } : turn,
          ),
        );
      } finally {
        setFeedbackBusy("");
      }
    },
    [api, feedbackBusy],
  );

  const handleRecord = useCallback(
    async (kind: ContinuityKind, text: string): Promise<boolean> => {
      if (!api || !projectId) return false;
      try {
        await api.recordContinuityItem(projectId, {
          kind,
          text,
          datasetId: datasetId || undefined,
        });
        await refreshContinuation(projectId, datasetId);
        toast.success(`已记录「${KIND_LABELS[kind]}」`);
        return true;
      } catch (caught) {
        toast.error("记录失败", { description: errorText(caught) });
        return false;
      }
    },
    [api, datasetId, projectId, refreshContinuation, toast],
  );

  const sidebar = <ChatSidebar selected={conversation} />;

  if (conversation === "saved" || conversation === "drafts") {
    return (
      <Shell sidebar={sidebar} resizable>
        <SavedOrDrafts
          mode={conversation}
          api={api}
          connecting={connecting}
          onReconnect={() => void reconnect()}
        />
      </Shell>
    );
  }

  return (
    <>
      <Shell
        sidebar={sidebar}
        panel={
          <ChatSidePanel
            projects={projects}
            projectId={projectId}
            datasetId={datasetId}
            onProjectChange={handleProjectChange}
            onDatasetChange={handleDatasetChange}
            mode={mode}
            onModeChange={setMode}
            localModelReady={localModelReady}
            latestAnswer={latestAnswer}
            activeCitationChunk={activeCitationChunk}
            onSelectCitation={setActiveCitationChunk}
            continuation={continuation}
            onRecord={handleRecord}
            recording={busy}
            onOpenProjects={() =>
              navigate(selectedProject ? routeHref("projects", { project: selectedProject.id }) : "projects")
            }
            onOpenTaskDraft={() => setDraftOpen(true)}
            canDraft={Boolean(api && selectedProject)}
          />
        }
        resizable
        panelExpandLabel="展开依据与范围"
      >
        <div className="relative flex size-full min-h-0 flex-1 flex-col">
          {!api ? (
            <div className="grid place-items-center gap-2 border-b border-line-hairline bg-fill-subtle px-4 py-2 text-center">
              <Caption>
                {connecting ? "正在连接本地核心服务…" : "尚未连接本地核心服务，无法读取项目与提问。"}
                {!connecting ? (
                  <button
                    type="button"
                    className="ms-2 underline underline-offset-2 hover:text-foreground"
                    onClick={() => void reconnect()}
                  >
                    重新连接
                  </button>
                ) : null}
              </Caption>
            </div>
          ) : null}
          {error ? (
            <div className="border-b border-line-hairline bg-fill-subtle px-4 py-2" role="alert">
              <Caption>{error}</Caption>
            </div>
          ) : null}
          <ConversationView
            api={api}
            selectedProject={selectedProject}
            selectedDataset={selectedDataset}
            mode={mode}
            busy={busy}
            busyLabel={busyLabel}
            turns={turns}
            latestAnswer={latestAnswer}
            activeCitationChunk={activeCitationChunk}
            onSelectCitation={setActiveCitationChunk}
            submitQuestion={submitQuestion}
            onContinue={handleContinue}
            onNewSession={resetConversation}
            onFeedback={handleFeedback}
            feedbackBusy={feedbackBusy}
            onOpenDraft={() => setDraftOpen(true)}
          />
        </div>
      </Shell>

      <TaskDraftDialog
        api={api}
        projectId={projectId}
        open={draftOpen}
        onOpenChange={setDraftOpen}
        onCreated={(task: TaskSummary) => {
          navigate(routeHref("tasks", { task: task.id }));
        }}
      />
    </>
  );
}
