import { useCallback, useEffect, useState } from "react";
import { DushuApiError, getApiClient, reconnectApiClient, type DushuApiClient } from "@/lib/api";
import type { Tone } from "@/ui/Page";

/** Injected in tests; `undefined` means resolve the Tauri/dev connection automatically. */
export type ClientProp = DushuApiClient | null | undefined;

export function useResolvedClient(client?: ClientProp): {
  api: DushuApiClient | null;
  connecting: boolean;
  reconnect: () => Promise<DushuApiClient | null>;
} {
  const [resolved, setResolved] = useState<DushuApiClient | null>(null);
  const [connecting, setConnecting] = useState(client === undefined);

  useEffect(() => {
    if (client !== undefined) return;
    let active = true;
    getApiClient()
      .then((value) => {
        if (!active) return;
        setResolved(value);
        setConnecting(false);
      })
      .catch(() => {
        if (!active) return;
        setResolved(null);
        setConnecting(false);
      });
    return () => {
      active = false;
    };
  }, [client]);

  const reconnect = useCallback(async () => {
    setConnecting(true);
    try {
      const value = await reconnectApiClient();
      setResolved(value);
      return value;
    } catch {
      setResolved(null);
      return null;
    } finally {
      setConnecting(false);
    }
  }, []);

  if (client !== undefined) {
    return { api: client, connecting: false, reconnect };
  }
  return { api: resolved, connecting, reconnect };
}

export function errorText(error: unknown): string {
  if (error instanceof DushuApiError) return error.action || error.message;
  if (error instanceof Error) return error.message || "操作未完成";
  return "操作未完成";
}

export function formatDateTime(value?: string | null): string {
  if (!value) return "未设置";
  return value.replace("T", " ").slice(0, 16);
}

export function shortDate(value?: string | null): string {
  if (!value) return "—";
  return value.replace("T", " ").slice(5, 16);
}

export const TASK_STATUS_LABEL: Record<string, string> = {
  queued: "待开始",
  in_progress: "处理中",
  waiting_material: "需补充资料",
  pending_review: "待我复核",
  returned: "已退回",
  paused: "已暂停",
  completed: "已完成",
  rejected: "已拒绝",
  canceled: "已取消",
};

export function taskStatusLabel(status?: string | null): string {
  return TASK_STATUS_LABEL[status ?? ""] ?? status ?? "未知状态";
}

export function taskStatusTone(status?: string | null): Tone {
  if (status === "completed" || status === "in_progress") return "success";
  if (status === "rejected" || status === "canceled" || status === "returned") return "danger";
  if (
    status === "queued" ||
    status === "pending_review" ||
    status === "waiting_material" ||
    status === "paused"
  ) {
    return "warning";
  }
  return "muted";
}

export const TASK_DRAFT_STATUS_LABEL: Record<string, string> = {
  draft: "草稿",
  needs_clarification: "需澄清",
  task_created: "已创建任务",
  discarded: "已丢弃",
};

export function taskDraftStatusLabel(status?: string | null): string {
  return TASK_DRAFT_STATUS_LABEL[status ?? ""] ?? status ?? "草稿";
}

export const TASK_TYPE_LABEL: Record<string, string> = {
  review: "文章核对",
  summarize: "总结归纳",
  revise: "修改建议",
  analyze: "分析",
  extract: "信息提取",
  draft: "起草",
  general: "通用任务",
};

export function taskTypeLabel(taskType?: string | null): string {
  return TASK_TYPE_LABEL[taskType ?? ""] ?? taskType ?? "通用任务";
}

export function notificationKindLabel(kind: string): string {
  const labels: Record<string, string> = {
    task_assigned: "任务指派",
    task_message: "任务消息",
    task_submitted: "提交待复核",
    task_returned: "任务退回",
    task_returned_reminder: "退回提醒",
    task_deadline24h: "截止提醒",
    task_overdue: "逾期提醒",
    task_reviewed: "复核结果",
    task_paused: "任务暂停",
    task_reminded: "任务催办",
    task_material_request: "资料请求",
    task_supplemented: "资料已补充",
    task_canceled: "任务取消",
  };
  return labels[kind] ?? kind;
}

export function messageKindLabel(kind: string): string {
  const labels: Record<string, string> = {
    message: "留言",
    material_request: "请求补充资料",
    supplement: "补充资料",
    progress: "进度同步",
    submission: "提交结果",
  };
  return labels[kind] ?? kind;
}

export function newIdempotencyKey(prefix: string): string {
  return `${prefix}-${Date.now()}-${Math.random().toString(36).slice(2, 10)}`;
}

const SELECTED_TASK_KEY = "dushu.task.selected";

export function rememberTaskId(taskId: string): void {
  try {
    window.sessionStorage.setItem(SELECTED_TASK_KEY, taskId);
  } catch {
    /* ignore */
  }
}

export function readRememberedTaskId(): string | null {
  try {
    return window.sessionStorage.getItem(SELECTED_TASK_KEY);
  } catch {
    return null;
  }
}

export function isSessionError(error: unknown): boolean {
  return error instanceof DushuApiError && /session|auth|login/i.test(error.code);
}