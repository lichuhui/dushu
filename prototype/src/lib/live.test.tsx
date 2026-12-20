// @vitest-environment jsdom
import { act } from "react";
import { createRoot } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("@/lib/api", async () => {
  const actual = await vi.importActual<typeof import("@/lib/api")>("@/lib/api");
  return {
    ...actual,
    getApiClient: vi.fn(),
    reconnectApiClient: vi.fn(),
  };
});

import { DushuApiError, getApiClient, reconnectApiClient, type DushuApiClient } from "@/lib/api";
import {
  errorText,
  formatDateTime,
  isSessionError,
  messageKindLabel,
  newIdempotencyKey,
  notificationKindLabel,
  readRememberedTaskId,
  rememberTaskId,
  shortDate,
  taskDraftStatusLabel,
  taskStatusLabel,
  taskStatusTone,
  taskTypeLabel,
  useResolvedClient,
} from "./live";

const mockedGetApiClient = vi.mocked(getApiClient);
const mockedReconnect = vi.mocked(reconnectApiClient);

function HookProbe({
  client,
  onValue,
}: {
  client?: DushuApiClient | null;
  onValue: (value: ReturnType<typeof useResolvedClient>) => void;
}) {
  onValue(useResolvedClient(client));
  return null;
}

async function mountHook(client: DushuApiClient | null | undefined, onValue: (value: ReturnType<typeof useResolvedClient>) => void) {
  const container = document.createElement("div");
  const root = createRoot(container);
  await act(async () => {
    root.render(<HookProbe client={client} onValue={onValue} />);
  });
  return { unmount: () => act(() => root.unmount()) };
}

beforeEach(() => {
  (globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;
  window.sessionStorage.clear();
  mockedGetApiClient.mockReset();
  mockedReconnect.mockReset();
});

afterEach(() => {
  vi.restoreAllMocks();
});

describe("live helpers", () => {
  it("formats API errors into actionable messages", () => {
    expect(errorText(new DushuApiError("forbidden"))).toContain("无权");
    expect(errorText(new DushuApiError("custom", "自定义错误"))).toBe("自定义错误");
    expect(errorText(new DushuApiError("custom", "权限不足"))).toBe("权限不足");
    expect(errorText(new Error("网络断开"))).toBe("网络断开");
    expect(errorText(new Error(""))).toBe("操作未完成");
    expect(errorText("unknown")).toBe("操作未完成");
  });

  it("formats dates and labels with truthful fallbacks", () => {
    expect(formatDateTime(null)).toBe("未设置");
    expect(formatDateTime("2026-12-19T08:30:00")).toBe("2026-12-19 08:30");
    expect(shortDate(undefined)).toBe("—");
    expect(shortDate("2026-12-19T08:30:00")).toBe("12-19 08:30");

    expect(taskStatusLabel("in_progress")).toBe("处理中");
    expect(taskStatusLabel("custom_status")).toBe("custom_status");
    expect(taskStatusLabel(null)).toBe("未知状态");
    expect(taskStatusTone("completed")).toBe("success");
    expect(taskStatusTone("in_progress")).toBe("success");
    expect(taskStatusTone("rejected")).toBe("danger");
    expect(taskStatusTone("canceled")).toBe("danger");
    expect(taskStatusTone("returned")).toBe("danger");
    expect(taskStatusTone("queued")).toBe("warning");
    expect(taskStatusTone("pending_review")).toBe("warning");
    expect(taskStatusTone("waiting_material")).toBe("warning");
    expect(taskStatusTone("paused")).toBe("warning");
    expect(taskStatusTone("other")).toBe("muted");
    expect(taskStatusTone()).toBe("muted");

    expect(taskDraftStatusLabel("draft")).toBe("草稿");
    expect(taskDraftStatusLabel("other")).toBe("other");
    expect(taskDraftStatusLabel()).toBe("草稿");
    expect(taskTypeLabel("review")).toBe("文章核对");
    expect(taskTypeLabel("other")).toBe("other");
    expect(taskTypeLabel()).toBe("通用任务");
    expect(notificationKindLabel("task_assigned")).toBe("任务指派");
    expect(notificationKindLabel("unknown_kind")).toBe("unknown_kind");
    expect(messageKindLabel("supplement")).toBe("补充资料");
    expect(messageKindLabel("unknown_kind")).toBe("unknown_kind");
  });

  it("creates recognizable idempotency keys and remembers only the task id", () => {
    expect(newIdempotencyKey("draft")).toMatch(/^draft-\d+-[a-z0-9]+$/);
    expect(readRememberedTaskId()).toBeNull();
    rememberTaskId("task-1");
    expect(readRememberedTaskId()).toBe("task-1");
    vi.spyOn(Storage.prototype, "setItem").mockImplementation(() => {
      throw new Error("blocked");
    });
    expect(() => rememberTaskId("task-2")).not.toThrow();
    vi.restoreAllMocks();
    vi.spyOn(Storage.prototype, "getItem").mockImplementation(() => {
      throw new Error("blocked");
    });
    expect(readRememberedTaskId()).toBeNull();
  });

  it("detects session-related API errors only", () => {
    expect(isSessionError(new DushuApiError("session_invalid"))).toBe(true);
    expect(isSessionError(new DushuApiError("unauthorized"))).toBe(true);
    expect(isSessionError(new DushuApiError("forbidden"))).toBe(false);
    expect(isSessionError(new Error("session"))).toBe(false);
    expect(isSessionError(null)).toBe(false);
  });
});

describe("useResolvedClient", () => {
  it("passes through an injected client without starting discovery", () => {
    const client = { marker: true } as unknown as DushuApiClient;
    let value: ReturnType<typeof useResolvedClient> | null = null;
    const container = document.createElement("div");
    const root = createRoot(container);
    act(() => {
      root.render(<HookProbe client={client} onValue={(next) => (value = next)} />);
    });
    expect(value!.api).toBe(client);
    expect(value!.connecting).toBe(false);
    expect(mockedGetApiClient).not.toHaveBeenCalled();
    act(() => root.unmount());
  });

  it("resolves discovery success and reconnects", async () => {
    const discovered = { name: "discovered" } as unknown as DushuApiClient;
    const reconnected = { name: "reconnected" } as unknown as DushuApiClient;
    mockedGetApiClient.mockResolvedValue(discovered);
    let lastReconnect: (() => Promise<DushuApiClient | null>) | null = null;
    let value: ReturnType<typeof useResolvedClient> | null = null;
    const mounted = await mountHook(undefined, (next) => {
      value = next;
      lastReconnect = next.reconnect;
    });
    expect(value!.api).toBe(discovered);
    expect(value!.connecting).toBe(false);

    mockedReconnect.mockResolvedValueOnce(reconnected);
    let result: DushuApiClient | null = null;
    await act(async () => {
      result = await lastReconnect!();
    });
    expect(result).toBe(reconnected);
    expect(value!.api).toBe(reconnected);
    expect(value!.connecting).toBe(false);

    mockedReconnect.mockRejectedValueOnce(new Error("offline"));
    let failed: DushuApiClient | null = null;
    await act(async () => {
      failed = await lastReconnect!();
    });
    expect(failed).toBeNull();
    expect(value!.api).toBeNull();
    expect(value!.connecting).toBe(false);
    await mounted.unmount();
  });

  it("reports disconnected when discovery rejects", async () => {
    mockedGetApiClient.mockRejectedValue(new Error("no host"));
    let value: ReturnType<typeof useResolvedClient> | null = null;
    const mounted = await mountHook(undefined, (next) => (value = next));
    expect(value!.api).toBeNull();
    expect(value!.connecting).toBe(false);
    await mounted.unmount();
  });

  it("ignores discovery results after unmount", async () => {
    let resolveDiscovery: (value: DushuApiClient | null) => void = () => {};
    mockedGetApiClient.mockReturnValue(
      new Promise<DushuApiClient | null>((resolve) => {
        resolveDiscovery = resolve;
      }),
    );
    const mounted = await mountHook(undefined, () => {});
    await mounted.unmount();
    await act(async () => {
      resolveDiscovery(null);
    });
    expect(mockedGetApiClient).toHaveBeenCalledTimes(1);
  });
});