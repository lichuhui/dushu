import { useCallback, useEffect, useMemo, useState } from "react";
import type { ReactNode } from "react";
import {
  ArrowLeft,
  ArrowRight,
  CheckSquare,
  Copy,
  History,
  Lock,
  Minus,
  RotateCw,
  Search,
  Square,
  X,
} from "lucide-react";
import {
  Button,
  Dialog,
  DialogBody,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuItemLabel,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
  NotificationCenter,
  NotificationCenterActionButton,
  NotificationCenterCount,
  NotificationCenterHeader,
  NotificationCenterItem,
  NotificationCenterItemActions,
  NotificationCenterItemBody,
  NotificationCenterItemContent,
  NotificationCenterItemIcon,
  NotificationCenterItemRow,
  NotificationCenterItemTitle,
  NotificationCenterList,
  NotificationCenterPopup,
  NotificationCenterScroller,
  NotificationCenterTitle,
  NotificationCenterTrigger,
  SearchTrigger,
  SearchTriggerLabel,
  SearchTriggerShortcut,
  Status,
  Text,
  Tooltip,
  TooltipContent,
  TooltipTrigger,
  WorkspaceButton,
  WorkspaceButtonName,
  helperText,
  useToast,
} from "@botiverse/raft-ui";
import { WebTopBarCenter, WebTopBarEnd, WebTopBarRoot, WebTopBarStart } from "@botiverse/raft-ui/wip";
import type { TaskNotification } from "@/lib/api";
import { useResolvedClient } from "@/lib/live";
import { notificationKindLabel } from "@/lib/live";
import { Caption, Meta } from "@/ui/Text";
import { DESTINATION_LABELS, parseRoute, useNavigation } from "@/lib/router";
import { closeWindow, isWindowMaximized, minimizeWindow, toggleMaximizeWindow } from "@/lib/desktop";

export function LogoMark({ className = "size-7 text-subhead leading-none" }: { className?: string }) {
  return (
    <span
      aria-hidden
      className={`grid shrink-0 place-items-center rounded-[7px] bg-sticker-ink font-sans font-bold leading-none text-layer-frame ${className}`}
    >
      牍
    </span>
  );
}

function IconTip({ label, children }: { label: string; children: ReactNode }) {
  return (
    <Tooltip>
      <TooltipTrigger render={<span className="inline-flex" />}>{children}</TooltipTrigger>
      <TooltipContent side="bottom">{label}</TooltipContent>
    </Tooltip>
  );
}

function describeHref(href: string) {
  const route = parseRoute(href);
  const base = DESTINATION_LABELS[route.destination];
  if (route.destination === "tasks" && route.params.task) return `${base} · ${route.params.task}`;
  if (route.destination === "projects" && route.params.doc) return `${base} · 资料详情`;
  if (route.destination === "chat" && route.params.c === "dm-zhouyao") return `${base} · 周遥`;
  if (route.destination === "chat" && route.params.c === "channel-qinglan") return `${base} · 青岚山居改造`;
  if (route.destination === "memory" && route.params.view) return `${base} · ${memoryViewLabel(route.params.view)}`;
  if (route.destination === "settings" && route.params.section) return `${base} · ${settingsSectionLabel(route.params.section)}`;
  return base;
}

export function memoryViewLabel(view: string) {
  return (
    {
      long: "长期记忆",
      session: "会话记忆",
      conflicts: "冲突与待确认",
      deletion: "删除回执",
    }[view] ?? "长期记忆"
  );
}

export function settingsSectionLabel(section: string) {
  return (
    {
      general: "通用",
      storage: "存储位置",
      update: "更新",
      backup: "备份与恢复",
      about: "关于",
    }[section] ?? "通用"
  );
}

export function TopBar({ onOpenSearch }: { onOpenSearch: () => void }) {
  const { back, forward, canBack, canForward, history, historyIndex, jumpTo, navigate, route } = useNavigation();
  const toast = useToast();
  const { api } = useResolvedClient();
  const [updateOpen, setUpdateOpen] = useState(false);
  const [maximized, setMaximized] = useState(false);
  const [notifications, setNotifications] = useState<TaskNotification[]>([]);

  // Keep the maximize/restore icon in sync with the real window state (including OS shortcuts).
  useEffect(() => {
    let active = true;
    let timer: number | undefined;
    const sync = () => {
      window.clearTimeout(timer);
      timer = window.setTimeout(() => {
        void isWindowMaximized().then((value) => {
          if (active && value !== null) setMaximized(value);
        });
      }, 80);
    };
    sync();
    window.addEventListener("resize", sync);
    return () => {
      active = false;
      window.clearTimeout(timer);
      window.removeEventListener("resize", sync);
    };
  }, []);
  const unreadCount = notifications.filter((item) => !item.read_at).length;

  useEffect(() => {
    if (!api) {
      setNotifications([]);
      return;
    }
    let active = true;
    api
      .listNotifications({ unreadOnly: false, limit: 20 })
      .then((response) => {
        if (active) setNotifications(response.notifications);
      })
      .catch(() => {
        /* notification center is best-effort here; inbox page reports real errors */
      });
    return () => {
      active = false;
    };
  }, [api, route.href]);

  const openNotification = async (item: TaskNotification) => {
    if (api && !item.read_at) {
      try {
        await api.markNotificationRead(item.id);
        setNotifications((prev) =>
          prev.map((row) => (row.id === item.id ? { ...row, read_at: new Date().toISOString() } : row)),
        );
      } catch {
        /* still navigate to the task */
      }
    }
    navigate(item.task_id ? `tasks?task=${encodeURIComponent(item.task_id)}` : "inbox");
  };

  const historyItems = useMemo(
    () =>
      history
        .map((href, index) => ({ href, index, label: describeHref(href) }))
        .reverse(),
    [history],
  );

  const handleRestart = useCallback(() => {
    setUpdateOpen(false);
    toast.info("已安排重启", {
      description: "原型演示：桌面壳会在保存草稿后自动重启，正在运行的任务从检查点继续。",
    });
  }, [toast]);

  // The native title bar is removed (decorations: false); these buttons drive the real window
  // inside the Tauri shell and explain themselves in a plain browser preview.
  const runWindowControl = useCallback(
    async (control: "minimize" | "maximize" | "close") => {
      try {
        if (control === "minimize") {
          const handled = await minimizeWindow();
          if (handled) return;
        } else if (control === "maximize") {
          const next = await toggleMaximizeWindow();
          if (next !== null) {
            setMaximized(next);
            return;
          }
        } else {
          const handled = await closeWindow();
          if (handled) return;
        }
        toast.info(
          control === "minimize"
            ? "最小化仅在桌面壳中生效"
            : control === "maximize"
              ? "最大化仅在桌面壳中生效"
              : "关闭仅在桌面壳中生效",
          { description: "当前在浏览器里预览原型。" },
        );
      } catch {
        toast.error("窗口操作未完成", {
          description: "请从桌面应用重新打开后再试。",
        });
      }
    },
    [toast],
  );

  return (
    <WebTopBarRoot data-tauri-drag-region>
      <WebTopBarStart data-tauri-drag-region>
        <DropdownMenu>
          <DropdownMenuTrigger
            render={<WorkspaceButton aria-label="牍枢 菜单" className="ps-0.5" />}
          >
            <LogoMark />
            <WorkspaceButtonName>牍枢</WorkspaceButtonName>
          </DropdownMenuTrigger>
          <DropdownMenuContent align="start" className="w-64">
            <div className="flex items-center gap-2.5 px-2.5 pt-2 pb-2">
              <LogoMark className="size-9 text-headline leading-none" />
              <div className="min-w-0">
                <Text.Sans size="small" className="font-bold">
                  牍枢
                </Text.Sans>
                <Meta className="block">
                  v0.9.3 · 本机工作区
                </Meta>
              </div>
            </div>
            <DropdownMenuSeparator />
            <DropdownMenuItem onClick={() => navigate("overview")}>
              <span className="grid size-4 place-items-center font-mono text-label font-bold">Aa</span>
              <DropdownMenuItemLabel>设计总览</DropdownMenuItemLabel>
            </DropdownMenuItem>
            <DropdownMenuItem onClick={() => navigate("onboarding")}>
              <RotateCw />
              <DropdownMenuItemLabel>首次运行演示</DropdownMenuItemLabel>
            </DropdownMenuItem>
            <DropdownMenuItem onClick={() => navigate("settings?section=about")}>
              <History />
              <DropdownMenuItemLabel>检查更新</DropdownMenuItemLabel>
            </DropdownMenuItem>
            <DropdownMenuSeparator />
            <DropdownMenuItem
              onClick={() =>
                toast.info("已锁定窗口", { description: "原型演示：本机账号解锁后才能继续查看项目资料。" })
              }
            >
              <Lock />
              <DropdownMenuItemLabel>锁定窗口</DropdownMenuItemLabel>
            </DropdownMenuItem>
          </DropdownMenuContent>
        </DropdownMenu>

        <fieldset className="m-0 ms-auto me-3 flex min-w-0 items-center gap-0.5 border-0 p-0 sm:me-5" aria-label="页面历史">
          <IconTip label={canBack ? "后退" : "没有可后退的页面"}>
            <Button
              variant="on-frame"
              size="icon-md"
              aria-label="后退"
              disabled={!canBack}
              onClick={back}
            >
              <ArrowLeft />
            </Button>
          </IconTip>
          <IconTip label={canForward ? "前进" : "没有可前进的页面"}>
            <Button
              variant="on-frame"
              size="icon-md"
              aria-label="前进"
              disabled={!canForward}
              onClick={forward}
            >
              <ArrowRight />
            </Button>
          </IconTip>
          <DropdownMenu>
            <DropdownMenuTrigger
              render={<Button variant="on-frame" size="icon-md" aria-label="最近访问记录" />}
            >
              <History />
            </DropdownMenuTrigger>
            <DropdownMenuContent align="start" className="w-72">
              <div className="px-2.5 pt-2 pb-1.5">
                <Meta>
                  最近访问
                </Meta>
              </div>
              {historyItems.map((item) => (
                <DropdownMenuItem
                  key={`${item.index}-${item.href}`}
                  onClick={() => jumpTo(item.index)}
                >
                  <History />
                  <DropdownMenuItemLabel>{item.label}</DropdownMenuItemLabel>
                  {item.index === historyIndex ? (
                    <Status aria-label="当前页面" variant="accent" size="sm" className="ms-auto" />
                  ) : null}
                </DropdownMenuItem>
              ))}
            </DropdownMenuContent>
          </DropdownMenu>
        </fieldset>
      </WebTopBarStart>

      <WebTopBarCenter data-tauri-drag-region>
        <SearchTrigger
          onClick={onOpenSearch}
          aria-label="搜索对话、任务、资料与成员（Ctrl+K）"
          aria-keyshortcuts="Control+K"
        >
          <Search />
          <SearchTriggerLabel>搜索</SearchTriggerLabel>
          <SearchTriggerShortcut>Ctrl K</SearchTriggerShortcut>
        </SearchTrigger>
      </WebTopBarCenter>

      <WebTopBarEnd data-tauri-drag-region>
        <div className="relative me-3">
          <Button
            variant="default"
            size="md"
            className="px-3.5"
            onClick={() => setUpdateOpen(true)}
          >
            <RotateCw />
            重启以更新
          </Button>
          <Status
            aria-hidden
            variant="accent"
            size="md"
            className="pointer-events-none absolute -top-[5px] -right-[2px]"
          />
        </div>

        <NotificationCenter>
          <NotificationCenterTrigger aria-label={`通知，${unreadCount} 条未读`} />
          <NotificationCenterPopup sideOffset={8} align="end" size="md">
            <NotificationCenterHeader>
              <NotificationCenterTitle>通知</NotificationCenterTitle>
              <NotificationCenterCount>{unreadCount}</NotificationCenterCount>
            </NotificationCenterHeader>
            <NotificationCenterScroller>
              <NotificationCenterList>
                {notifications.length === 0 ? (
                  <div className="px-4 py-6 text-center">
                    <Caption>暂无通知</Caption>
                  </div>
                ) : (
                  notifications.map((item) => (
                    <NotificationCenterItem key={item.id} read={Boolean(item.read_at)}>
                      <NotificationCenterItemRow>
                        <NotificationCenterItemIcon status="info">
                          <CheckSquare />
                        </NotificationCenterItemIcon>
                        <NotificationCenterItemContent>
                          <NotificationCenterItemTitle>{item.title}</NotificationCenterItemTitle>
                          <NotificationCenterItemBody>
                            {notificationKindLabel(item.kind)}
                            {item.body ? ` · ${item.body}` : ""}
                          </NotificationCenterItemBody>
                          <NotificationCenterItemActions>
                            <NotificationCenterActionButton onClick={() => void openNotification(item)}>
                              {item.read_at ? "查看" : "标为已读并查看"}
                            </NotificationCenterActionButton>
                          </NotificationCenterItemActions>
                        </NotificationCenterItemContent>
                      </NotificationCenterItemRow>
                    </NotificationCenterItem>
                  ))
                )}
              </NotificationCenterList>
            </NotificationCenterScroller>
          </NotificationCenterPopup>
        </NotificationCenter>

        <fieldset className="m-0 ms-1.5 flex min-w-0 items-center border-0 border-l border-line-seam p-0 ps-1.5" aria-label="窗口控制">
          <Button
            variant="on-frame"
            size="icon-md"
            aria-label="最小化窗口"
            data-prototype-window-control
            onClick={() => void runWindowControl("minimize")}
          >
            <Minus />
          </Button>
          <Button
            variant="on-frame"
            size="icon-md"
            aria-label={maximized ? "还原窗口" : "最大化窗口"}
            aria-pressed={maximized}
            data-prototype-window-control
            onClick={() => void runWindowControl("maximize")}
          >
            {maximized ? <Copy className="size-3.5!" /> : <Square className="size-3.5!" />}
          </Button>
          <Button
            variant="on-frame"
            size="icon-md"
            aria-label="关闭窗口"
            data-prototype-window-control
            onClick={() => void runWindowControl("close")}
          >
            <X />
          </Button>
        </fieldset>
      </WebTopBarEnd>

      <Dialog open={updateOpen} onOpenChange={setUpdateOpen}>
        <DialogContent size="md">
          <DialogHeader>
            <DialogTitle>现在重启以应用更新？</DialogTitle>
          </DialogHeader>
          <DialogBody className="grid gap-3">
            <DialogDescription>
              {helperText("更新 v0.9.4 已下载并通过签名校验。重启会先保存当前草稿，不影响正在进行的任务。", {
                why: "consequence",
                about: "update",
              })}
            </DialogDescription>
            <ul className="m-0 grid gap-1.5 ps-4 text-subhead text-foreground">
              <li>周遥 处理中的任务会在重启后从最近一个检查点继续，不会重复提交。</li>
              <li>更新只替换程序文件；项目资料、记忆与备份目录保持原位。</li>
              <li>本原型在浏览器中运行，确认后只会给出提示，不会真的重启。</li>
            </ul>
          </DialogBody>
          <DialogFooter>
            <Button variant="ghost" onClick={() => setUpdateOpen(false)}>
              稍后
            </Button>
            <Button variant="primary" onClick={handleRestart}>
              立即重启
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </WebTopBarRoot>
  );
}