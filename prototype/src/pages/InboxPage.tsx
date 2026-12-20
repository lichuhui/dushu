import { useCallback, useEffect, useMemo, useState } from "react";
import {
  Activity,
  BellRing,
  CheckCheck,
  ChevronRight,
  Inbox,
  Loader2,
  Lock,
  RefreshCw,
} from "lucide-react";
import {
  Badge,
  Button,
  Panel,
  PanelBody,
  PanelHeaderIcon,
  PanelScrollContent,
  PanelScrollViewport,
  SegmentedControl,
  SegmentedControlCount,
  SegmentedControlItem,
  SegmentedControlLabel,
  Text,
  Textarea,
  useToast,
} from "@botiverse/raft-ui";
import type { TaskNotification } from "@/lib/api";
import {
  errorText,
  formatDateTime,
  newIdempotencyKey,
  notificationKindLabel,
  rememberTaskId,
  useResolvedClient,
  type ClientProp,
} from "@/lib/live";
import { useNavigation } from "@/lib/router";
import { Shell } from "@/shell/Shell";
import { Caption, Meta } from "@/ui/Text";
import { SearchField, ToneBadge, type Tone } from "@/ui/Page";

type Filter = "all" | "unread" | "task" | "material" | "deadline";

const FILTERS: { value: Filter; label: string }[] = [
  { value: "all", label: "全部" },
  { value: "unread", label: "未读" },
  { value: "task", label: "任务" },
  { value: "material", label: "资料请求" },
  { value: "deadline", label: "期限与状态" },
];

const MATERIAL_KINDS = new Set(["task_material_request", "task_supplemented"]);
const DEADLINE_KINDS = new Set(["task_deadline24h", "task_overdue", "task_paused", "task_canceled"]);

function filterGroup(kind: string): "task" | "material" | "deadline" | "other" {
  if (MATERIAL_KINDS.has(kind)) return "material";
  if (DEADLINE_KINDS.has(kind)) return "deadline";
  if (kind.startsWith("task_")) return "task";
  return "other";
}

function kindLabel(kind: string): string {
  const group = filterGroup(kind);
  if (group === "task") return "任务";
  if (group === "material") return "资料请求";
  if (group === "deadline") return "期限与状态";
  return "其他";
}

function kindTone(kind: string): Tone {
  const group = filterGroup(kind);
  if (group === "task") return "accent";
  if (group === "material") return "information";
  if (group === "deadline") return "warning";
  return "muted";
}

function dayGroup(value?: string | null): "今天" | "更早" {
  if (!value) return "更早";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "更早";
  const now = new Date();
  return date.toDateString() === now.toDateString() ? "今天" : "更早";
}

export function InboxWorkspace({ client }: { client?: ClientProp }) {
  const { navigate } = useNavigation();
  const toast = useToast();
  const { api, connecting, reconnect } = useResolvedClient(client);
  const [notifications, setNotifications] = useState<TaskNotification[]>([]);
  const [loaded, setLoaded] = useState(false);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [filter, setFilter] = useState<Filter>("all");
  const [query, setQuery] = useState("");
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [replyTo, setReplyTo] = useState<string | null>(null);
  const [replyText, setReplyText] = useState("");
  const [replying, setReplying] = useState(false);

  const load = useCallback(async () => {
    if (!api) return;
    setLoadError(null);
    try {
      const response = await api.listNotifications({ limit: 200 });
      setNotifications(response.notifications);
      setLoaded(true);
    } catch (err) {
      setLoadError(errorText(err));
      setLoaded(true);
    }
  }, [api]);

  useEffect(() => {
    setLoaded(false);
    setNotifications([]);
    setSelectedId(null);
    if (!api) return;
    void load();
  }, [api, load]);

  const unreadCount = notifications.filter((item) => !item.read_at).length;

  const counts = useMemo(() => {
    const count = (value: Filter) => {
      if (value === "all") return notifications.length;
      if (value === "unread") return notifications.filter((item) => !item.read_at).length;
      return notifications.filter((item) => filterGroup(item.kind) === value).length;
    };
    return {
      all: count("all"),
      unread: count("unread"),
      task: count("task"),
      material: count("material"),
      deadline: count("deadline"),
    };
  }, [notifications]);

  const visible = notifications.filter((item) => {
    if (filter === "unread" && item.read_at) return false;
    if (filter !== "all" && filter !== "unread" && filterGroup(item.kind) !== filter) return false;
    if (
      query.trim() &&
      !`${item.title} ${item.body}`.toLowerCase().includes(query.trim().toLowerCase())
    ) {
      return false;
    }
    return true;
  });

  const groups = (["今天", "更早"] as const).map((group) => ({
    group,
    items: visible.filter((item) => dayGroup(item.created_at) === group),
  }));

  const pending = notifications.filter((item) => !item.read_at && item.task_id);

  const markRead = async (item: TaskNotification) => {
    if (!api || item.read_at) return;
    setLoadError(null);
    try {
      const response = await api.markNotificationRead(item.id);
      setNotifications((prev) =>
        prev.map((row) => (row.id === item.id ? response.notification : row)),
      );
    } catch (err) {
      setLoadError(errorText(err));
    }
  };

  const markAllRead = async () => {
    if (!api) return;
    const unread = notifications.filter((item) => !item.read_at);
    if (unread.length === 0) {
      toast.info("没有未读通知");
      return;
    }
    setBusy(true);
    setLoadError(null);
    try {
      const updated = await Promise.all(unread.map((item) => api.markNotificationRead(item.id)));
      const byId = new Map(updated.map((row) => [row.notification.id, row.notification]));
      setNotifications((prev) => prev.map((row) => byId.get(row.id) ?? row));
      toast.success(`已标记 ${updated.length} 条通知为已读`);
    } catch (err) {
      setLoadError(errorText(err));
    } finally {
      setBusy(false);
    }
  };

  const openTask = (taskId: string | null) => {
    if (!taskId) return;
    rememberTaskId(taskId);
    navigate(`tasks?task=${encodeURIComponent(taskId)}`);
  };

  const sendReply = async (item: TaskNotification) => {
    if (!api || !item.task_id || !replyText.trim()) return;
    setReplying(true);
    setLoadError(null);
    try {
      await api.postTaskMessage(item.task_id, {
        content: replyText.trim(),
        kind: "message",
        idempotency_key: newIdempotencyKey("msg"),
      });
      await markRead(item);
      toast.success("回复已写入任务线程", {
        description: "执行者会在任务详情中看到这条回复；回复不会直接修改原文或改变任务状态。",
      });
      setReplyTo(null);
      setReplyText("");
    } catch (err) {
      setLoadError(errorText(err));
    } finally {
      setReplying(false);
    }
  };

  const body = (
    <Panel edge="inset" className="flex size-full min-h-0 flex-1 flex-col bg-layer-canvas">
      <header className="shrink-0 border-b border-line-hairline bg-layer-canvas">
        <div className="mx-auto flex w-full max-w-[1480px] items-center gap-2.5 px-6 pt-4 pb-3">
          <PanelHeaderIcon>
            <Activity />
          </PanelHeaderIcon>
          <div className="flex min-w-0 flex-wrap items-baseline gap-x-3 gap-y-0.5">
            <h1 className="m-0 font-sans text-headline text-foreground">收件箱</h1>
            <Meta>
              {api
                ? `${notifications.length} 条活动 · ${unreadCount} 条未读 · 任务结果、权限变更与系统回执都记录在这里`
                : "任务结果、权限变更与系统回执都记录在这里"}
            </Meta>
          </div>
        </div>
      </header>

      <div className="shrink-0 border-b border-line-hairline bg-layer-canvas">
        <div className="mx-auto flex w-full max-w-[1480px] flex-wrap items-center gap-2 px-6 py-1.5">
          <SegmentedControl
            aria-label="筛选活动"
            value={filter}
            onValueChange={(value) => setFilter(value as Filter)}
            className="shrink-0"
          >
            {FILTERS.map((item) => (
              <SegmentedControlItem key={item.value} value={item.value}>
                <SegmentedControlLabel>{item.label}</SegmentedControlLabel>
                <SegmentedControlCount>{counts[item.value]}</SegmentedControlCount>
              </SegmentedControlItem>
            ))}
          </SegmentedControl>
          <SearchField
            value={query}
            onChange={setQuery}
            placeholder="搜索活动标题或正文"
            className="min-w-[200px] flex-1"
          />
          <Button
            variant="default"
            disabled={!api || busy || unreadCount === 0}
            onClick={() => void markAllRead()}
            className="shrink-0"
          >
            <CheckCheck />
            全部标为已读
          </Button>
        </div>
      </div>

      {loadError ? (
        <div className="mx-auto w-full max-w-[1480px] px-6 pt-3" role="alert">
          <div className="rounded-container border border-danger-400 bg-layer-card p-3 text-footnote">
            {loadError}
          </div>
        </div>
      ) : null}

      <PanelBody>
        <PanelScrollViewport>
          <PanelScrollContent className="mx-auto grid w-full max-w-[1480px] content-start gap-5 px-6 py-5">
            {connecting || (api && !loaded) ? (
              <div className="grid place-items-center gap-2 rounded-container border border-dashed border-line-seam px-6 py-16 text-center">
                <Loader2 className="size-5 animate-spin text-foreground-hint" aria-hidden />
                <Caption>正在从本地核心服务读取当前账号的通知…</Caption>
              </div>
            ) : !api ? (
              <div className="grid place-items-center gap-2 rounded-container border border-dashed border-line-seam px-6 py-16 text-center">
                <Inbox className="size-6 text-foreground-hint" aria-hidden />
                <Text.Sans size="small" className="font-bold">
                  核心服务未连接
                </Text.Sans>
                <Caption>未发现可用的本地核心服务或登录会话。请先完成初始化与登录，再回到收件箱。</Caption>
                <Button variant="outline" size="compact" onClick={() => void reconnect()}>
                  <RefreshCw />
                  重试连接
                </Button>
              </div>
            ) : (
              <div className="grid items-start gap-5 lg:grid-cols-[minmax(0,1fr)_312px]">
                <div className="grid content-start gap-5">
                  {notifications.length === 0 ? (
                    <div className="grid place-items-center gap-2 rounded-container border border-dashed border-line-seam px-6 py-16 text-center">
                      <Inbox className="size-6 text-foreground-hint" aria-hidden />
                      <Text.Sans size="small" className="font-bold">
                        暂无通知
                      </Text.Sans>
                      <Caption>当前账号没有任务通知。任务被指派、提交、退回、催办或逾期时，通知会出现在这里。</Caption>
                    </div>
                  ) : visible.length === 0 ? (
                    <div className="grid place-items-center gap-2 rounded-container border border-dashed border-line-seam px-6 py-16 text-center">
                      <Inbox className="size-6 text-foreground-hint" aria-hidden />
                      <Text.Sans size="small" className="font-bold">
                        没有符合条件的活动
                      </Text.Sans>
                      <Caption>换个筛选条件或关键词，或把范围切回「全部」。</Caption>
                    </div>
                  ) : (
                    groups.map(({ group, items }) =>
                      items.length === 0 ? null : (
                        <section key={group} className="grid gap-2">
                          <div className="flex items-center gap-2">
                            <Text.Sans render={<h2 />} size="group">
                              {group}
                            </Text.Sans>
                            <Badge appearance="outline" variant="default">
                              {items.length}
                            </Badge>
                          </div>
                          <div className="grid gap-2.5">
                            {items.map((item) => {
                              const isRead = Boolean(item.read_at);
                              const isSelected = selectedId === item.id;
                              return (
                                <article
                                  key={item.id}
                                  className={`flex items-start gap-3 rounded-container border p-4 transition-colors ${
                                    isRead
                                      ? "border-line-hairline bg-layer-card"
                                      : "border-sticker-ink bg-layer-card"
                                  } ${isSelected ? "shadow-float" : ""}`}
                                >
                                  <button
                                    type="button"
                                    className="inline-flex size-6 shrink-0 items-center justify-center rounded-[4px] border-[1.5px] border-sticker-ink focus-visible:shadow-focus focus-visible:outline-none"
                                    aria-label={isRead ? "已读" : "未读，点击标为已读"}
                                    onClick={() => {
                                      setSelectedId(item.id);
                                      void markRead(item);
                                    }}
                                  >
                                    <span
                                      className={`size-2 rounded-[1px] ${
                                        isRead ? "bg-transparent" : "bg-attention-400"
                                      }`}
                                    />
                                  </button>
                                  <div className="grid min-w-0 flex-1 gap-1.5">
                                    <div className="flex flex-wrap items-center gap-2">
                                      <ToneBadge tone={kindTone(item.kind)}>{kindLabel(item.kind)}</ToneBadge>
                                      <Text.Sans size="small" className={`min-w-0 ${isRead ? "font-medium" : "font-bold"}`}>
                                        {item.title}
                                      </Text.Sans>
                                      <Meta>{notificationKindLabel(item.kind)}</Meta>
                                      {!isRead ? (
                                        <Badge appearance="soft" variant="accent">
                                          未读
                                        </Badge>
                                      ) : null}
                                      <Meta className="ms-auto shrink-0">{formatDateTime(item.created_at)}</Meta>
                                    </div>
                                    <Text.Sans size="small" variant="note" className="whitespace-pre-wrap">
                                      {item.body}
                                    </Text.Sans>
                                    {item.task_id ? (
                                      <Meta>关联任务 · {item.task_id}</Meta>
                                    ) : null}
                                    {!isRead || item.task_id ? (
                                      <div className="mt-1 flex flex-wrap items-center gap-2 border-t border-line-hairline pt-2.5">
                                        {!isRead ? (
                                          <Button variant="ghost" size="compact" onClick={() => void markRead(item)}>
                                            标为已读
                                          </Button>
                                        ) : null}
                                        {item.task_id ? (
                                          <Button
                                            variant="ghost"
                                            size="compact"
                                            onClick={() => {
                                              void markRead(item);
                                              setReplyTo((current) => (current === item.id ? null : item.id));
                                              setReplyText("");
                                            }}
                                          >
                                            回复
                                          </Button>
                                        ) : null}
                                        {item.task_id ? (
                                          <Button
                                            variant="outline"
                                            size="compact"
                                            className="ms-auto"
                                            onClick={() => {
                                              void markRead(item);
                                              openTask(item.task_id);
                                            }}
                                          >
                                            打开任务
                                            <ChevronRight />
                                          </Button>
                                        ) : null}
                                      </div>
                                    ) : null}
                                    {replyTo === item.id && item.task_id ? (
                                      <form
                                        className="mt-1 grid gap-2 rounded-control border border-line-hairline bg-fill-subtle p-3"
                                        onSubmit={(event) => {
                                          event.preventDefault();
                                          void sendReply(item);
                                        }}
                                      >
                                        <Textarea
                                          aria-label="回复任务线程"
                                          placeholder="补充说明或要求，例如：先核对第 2.3 节的造价口径…"
                                          value={replyText}
                                          onChange={(event) => setReplyText(event.currentTarget.value)}
                                          rows={2}
                                        />
                                        <div className="flex items-center justify-between gap-2">
                                          <Caption>回复仅写入本任务线程，不会自动批准或完成。</Caption>
                                          <Button
                                            type="submit"
                                            variant="primary"
                                            size="compact"
                                            disabled={replying || !replyText.trim()}
                                          >
                                            发送回复
                                          </Button>
                                        </div>
                                      </form>
                                    ) : null}
                                  </div>
                                </article>
                              );
                            })}
                          </div>
                        </section>
                      ),
                    )
                  )}
                </div>

                <aside className="grid content-start gap-4">
                  <section className="grid gap-3 rounded-container border border-line-hairline bg-layer-card p-4">
                    <div className="flex items-center justify-between gap-2">
                      <Text.Sans render={<h2 />} size="small" className="font-bold">
                        需要你处理
                      </Text.Sans>
                      <ToneBadge tone={pending.length > 0 ? "accent" : "muted"}>{pending.length}</ToneBadge>
                    </div>
                    {pending.length === 0 ? (
                      <Caption>都处理完了。新的核对结果或资料请求到达时会出现在这里。</Caption>
                    ) : (
                      <ul className="m-0 grid list-none gap-2.5 p-0">
                        {pending.slice(0, 6).map((item) => (
                          <li key={item.id} className="grid gap-1.5 border-b border-line-hairline pb-2.5 last:border-b-0 last:pb-0">
                            <Text.Sans size="caption" className="font-bold">
                              {item.title}
                            </Text.Sans>
                            <div className="flex items-center justify-between gap-2">
                              <Meta>{formatDateTime(item.created_at)}</Meta>
                              <Button
                                variant="outline"
                                size="compact"
                                onClick={() => {
                                  void markRead(item);
                                  openTask(item.task_id);
                                }}
                              >
                                查看任务
                                <ChevronRight />
                              </Button>
                            </div>
                          </li>
                        ))}
                      </ul>
                    )}
                  </section>

                  <section className="grid gap-2.5 rounded-container border border-line-hairline bg-layer-card p-4">
                    <Text.Sans render={<h2 />} size="small" className="font-bold">
                      活动概览
                    </Text.Sans>
                    {(
                      [
                        ["任务", counts.task],
                        ["资料请求", counts.material],
                        ["期限与状态", counts.deadline],
                      ] as const
                    ).map(([label, count]) => (
                      <div key={label} className="grid grid-cols-[1fr_auto] items-center gap-x-2 gap-y-1">
                        <Caption>{label}</Caption>
                        <Meta>{count} 条</Meta>
                        <span className="col-span-2 h-1 overflow-hidden rounded-full bg-fill-subtle">
                          <span
                            className="block h-full rounded-full bg-sticker-ink"
                            style={{
                              width: `${notifications.length ? Math.round((count / notifications.length) * 100) : 0}%`,
                            }}
                          />
                        </span>
                      </div>
                    ))}
                  </section>

                  <section className="grid gap-2 rounded-container border border-line-hairline bg-fill-subtle p-4">
                    <div className="flex items-center gap-1.5">
                      <BellRing className="size-4 text-foreground-hint" aria-hidden />
                      <Text.Sans size="small" className="font-bold">
                        通知范围
                      </Text.Sans>
                    </div>
                    <Caption>通知只在本机弹出；关闭桌面通知后，这里仍保留完整记录。</Caption>
                    <Caption>活动正文只保存在本机，不进入日志。</Caption>
                    <Button
                      variant="ghost"
                      size="compact"
                      className="justify-self-start"
                      onClick={() => navigate("settings?section=general")}
                    >
                      <Lock />
                      打开通知设置
                    </Button>
                  </section>
                </aside>
              </div>
            )}
          </PanelScrollContent>
        </PanelScrollViewport>
      </PanelBody>
    </Panel>
  );

  return <Shell>{body}</Shell>;
}