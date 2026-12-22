// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import {
  DUSHU_SESSION_INVALID_EVENT,
  DushuApiClient,
  DushuApiError,
  actionForError,
  getApiClient,
  reconnectApiClient,
  resetApiClientForTests,
  resolveCoreConnection,
  SESSION_STORAGE_KEY,
  SESSION_USER_STORAGE_KEY,
  type KeyValueStorage,
  type SessionResponse,
} from "./api";

type FetchCall = { url: string; init?: RequestInit };

function jsonResponse(body: unknown, status = 200): Response {
  return {
    ok: status >= 200 && status < 300,
    status,
    headers: new Headers({ "content-type": "application/json" }),
    json: async () => body,
    arrayBuffer: async () => new Uint8Array([1, 2, 3]).buffer,
  } as unknown as Response;
}

function storageStub(): KeyValueStorage & { values: Map<string, string> } {
  const values = new Map<string, string>();
  return {
    values,
    getItem: (key) => values.get(key) ?? null,
    setItem: (key, value) => {
      values.set(key, value);
    },
    removeItem: (key) => {
      values.delete(key);
    },
  };
}

function makeClient(handler?: (url: string, init?: RequestInit) => Promise<Response>) {
  const calls: FetchCall[] = [];
  const fallback = async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = String(input);
    calls.push({ url, init });
    if (handler) return handler(url, init);
    return jsonResponse({ revoked: true, receipt: { id: "receipt-1" } });
  };
  const fetchImpl = vi.fn(fallback) as unknown as typeof fetch;
  const storage = storageStub();
  const client = new DushuApiClient({
    baseUrl: "http://127.0.0.1:9999///",
    launchToken: "launch-token",
    fetchImpl,
    storage,
  });
  return { client, calls, fetchImpl, storage };
}

const session: SessionResponse = {
  session_token: "session-token",
  expires_at: "2026-12-20T00:00:00Z",
  user: {
    id: "user-1",
    email: "owner@dushu.test",
    display_name: "所有者",
    kind: "owner",
    is_owner: true,
  },
};

beforeEach(() => {
  (window as Window & { __DUSHU_CORE__?: unknown }).__DUSHU_CORE__ = undefined;
  delete (window as Window & { __TAURI_INTERNALS__?: unknown }).__TAURI_INTERNALS__;
  window.sessionStorage.clear();
  resetApiClientForTests();
});

afterEach(() => {
  vi.restoreAllMocks();
  vi.unstubAllEnvs();
  resetApiClientForTests();
});

describe("API error helpers", () => {
  it("maps known error codes and preserves custom messages", () => {
    expect(actionForError("forbidden")).toContain("无权");
    expect(actionForError("unknown_code", "自定义说明")).toBe("自定义说明");
    expect(actionForError("unknown_code")).toBe("操作未完成，请稍后重试。");
    const known = new DushuApiError("validation_error", undefined, 422);
    expect(known.name).toBe("DushuApiError");
    expect(known.message).toContain("不符合要求");
    expect(known.status).toBe(422);
    const unknown = new DushuApiError("weird");
    expect(unknown.message).toBe("操作未完成");
    expect(unknown.action).toBe("操作未完成，请稍后重试。");
  });
});

describe("connection discovery", () => {
  it("prefers an injected connection", async () => {
    (window as Window & { __DUSHU_CORE__?: unknown }).__DUSHU_CORE__ = {
      baseUrl: "http://127.0.0.1:1234",
      launchToken: "injected",
    };
    await expect(resolveCoreConnection()).resolves.toEqual({
      baseUrl: "http://127.0.0.1:1234",
      launchToken: "injected",
    });
  });

  it("waits through a starting Tauri host and falls back to env values at deadline", async () => {
    const invoke = vi
      .fn()
      .mockResolvedValueOnce(null)
      .mockResolvedValueOnce({ state: "starting" });
    (window as Window & { __TAURI_INTERNALS__?: unknown }).__TAURI_INTERNALS__ = { invoke };
    vi.spyOn(Date, "now").mockReturnValueOnce(0).mockReturnValueOnce(30_000);
    vi.stubEnv("VITE_DUSHU_CORE_URL", "http://127.0.0.1:4321");
    vi.stubEnv("VITE_DUSHU_LAUNCH_TOKEN", "env-token");
    await expect(resolveCoreConnection()).resolves.toEqual({
      baseUrl: "http://127.0.0.1:4321",
      launchToken: "env-token",
    });
    expect(invoke).toHaveBeenCalledWith("core_connection");
    expect(invoke).toHaveBeenCalledWith("core_status");
  });

  it("returns a ready host connection and degrades safely on host errors", async () => {
    const invokeReady = vi.fn(async (command: string) => {
      if (command === "core_connection") {
        return { base_url: "http://127.0.0.1:5555", token: "host-token" };
      }
      return null;
    });
    (window as Window & { __TAURI_INTERNALS__?: unknown }).__TAURI_INTERNALS__ = {
      invoke: invokeReady,
    };
    await expect(resolveCoreConnection()).resolves.toEqual({
      baseUrl: "http://127.0.0.1:5555",
      launchToken: "host-token",
    });

    (window as Window & { __TAURI_INTERNALS__?: unknown }).__TAURI_INTERNALS__ = {
      invoke: vi.fn(async () => {
        throw new Error("host unavailable");
      }),
    };
    await expect(resolveCoreConnection()).resolves.toBeNull();
  });

  it("caches and reconnects the shared client and clears session helpers", async () => {
    (window as Window & { __DUSHU_CORE__?: unknown }).__DUSHU_CORE__ = {
      baseUrl: "http://127.0.0.1:7777",
      launchToken: "cached",
    };
    window.sessionStorage.setItem(SESSION_STORAGE_KEY, "persisted-session");
    window.sessionStorage.setItem(SESSION_USER_STORAGE_KEY, "{}");
    const first = await getApiClient();
    const cached = await getApiClient();
    expect(first).toBeInstanceOf(DushuApiClient);
    expect(cached).toBe(first);
    const reconnected = await reconnectApiClient();
    expect(reconnected).toBeInstanceOf(DushuApiClient);
    expect(reconnected).not.toBe(first);
    resetApiClientForTests();
    expect(window.sessionStorage.getItem(SESSION_STORAGE_KEY)).toBeNull();
  });
});

describe("DushuApiClient request/session behaviour", () => {
  it("uses window sessionStorage by default and tolerates invalid cached user JSON", () => {
    const client = new DushuApiClient({
      baseUrl: "http://127.0.0.1:1/",
      launchToken: "t",
      fetchImpl: vi.fn() as unknown as typeof fetch,
    });
    expect(client.sessionToken).toBeNull();
    expect(client.sessionUser).toBeNull();
    client.setSession(session);
    expect(window.sessionStorage.getItem(SESSION_STORAGE_KEY)).toBe("session-token");
    expect(client.sessionUser?.display_name).toBe("所有者");
    window.sessionStorage.setItem(SESSION_USER_STORAGE_KEY, "{bad");
    expect(client.sessionUser).toBeNull();
    client.setSessionToken("other-token");
    expect(client.sessionToken).toBe("other-token");
    client.clearSessionToken();
    expect(client.sessionToken).toBeNull();
  });

  it("handles login, logout, switch-account and session-header behaviour", async () => {
    const { client, calls } = makeClient(async (url) => {
      if (url.endsWith("/account/login") || url.endsWith("/account/switch")) {
        return jsonResponse(session);
      }
      if (url.endsWith("/account/logout")) return jsonResponse({ revoked: true });
      return jsonResponse({});
    });
    await expect(client.logout()).resolves.toBe(false);
    await client.getPrivacySummary();
    expect(calls[0]!.init?.headers).toEqual({ Authorization: "Bearer launch-token" });

    await expect(client.login("owner@dushu.test", "passphrase")).resolves.toEqual(session);
    expect(client.sessionToken).toBe("session-token");
    await client.getPrivacySummary();
    const sessionHeaders = calls.at(-1)?.init?.headers as Record<string, string> | undefined;
    expect(sessionHeaders?.["X-Dushu-Session"]).toBe("session-token");
    await expect(client.logout()).resolves.toBe(true);
    expect(client.sessionToken).toBeNull();

    await expect(client.switchAccount("owner@dushu.test", "passphrase")).resolves.toEqual(session);
    expect(client.sessionToken).toBe("session-token");

    const failing = makeClient(async () => jsonResponse({ error: { code: "conflict", message: "冲突" } }, 409));
    failing.client.setSession(session);
    await expect(failing.client.switchAccount("x", "y")).rejects.toMatchObject({
      code: "conflict",
      status: 409,
    });
    expect(failing.client.sessionToken).toBeNull();
  });

  it("normalizes transport, malformed payload, and HTTP failures", async () => {
    const network = makeClient(async () => {
      throw new Error("socket closed");
    });
    await expect(network.client.getOnboardingStatus()).rejects.toMatchObject({
      code: "network_error",
    });

    const malformed = makeClient(async () => {
      return {
        ok: false,
        status: 502,
        json: async () => {
          throw new Error("not json");
        },
      } as unknown as Response;
    });
    await expect(malformed.client.getOnboardingStatus()).rejects.toMatchObject({
      code: "http_502",
      status: 502,
    });

    const malformedOk = makeClient(async () => {
      return {
        ok: true,
        status: 200,
        json: async () => {
          throw new Error("not json");
        },
      } as unknown as Response;
    });
    await expect(malformedOk.client.getOnboardingStatus()).resolves.toBeNull();

    const rejected = makeClient(async () => jsonResponse({ error: { code: "forbidden" } }, 403));
    await expect(rejected.client.getOnboardingStatus()).rejects.toMatchObject({
      code: "forbidden",
      action: expect.stringContaining("无权"),
      status: 403,
    });
  });

  it("handles encrypted export downloads, filenames, tamper/error branches", async () => {
    const ok = makeClient(async () =>
      jsonResponse({}),
    );
    await ok.client.downloadEncryptedExport("export-1");
    expect(ok.calls.at(-1)!.url).toContain("/exports/export-1/download");

    const named = makeClient(async () => {
      const response = jsonResponse({});
      return {
        ...response,
        headers: new Headers({ "Content-Disposition": 'attachment; filename="backup-1.dushuenc"' }),
      } as unknown as Response;
    });
    named.client.setSession(session);
    await expect(named.client.downloadEncryptedExport("export-2")).resolves.toEqual({
      filename: "backup-1.dushuenc",
      bytes: expect.any(ArrayBuffer),
    });
    const namedHeaders = named.calls.at(-1)?.init?.headers as Record<string, string> | undefined;
    expect(namedHeaders?.["X-Dushu-Session"]).toBe("session-token");

    const denied = makeClient(async () => jsonResponse({ error: { code: "forbidden" } }, 403));
    await expect(denied.client.downloadEncryptedExport("export-3")).rejects.toMatchObject({
      code: "forbidden",
      status: 403,
    });

    const malformedDenied = makeClient(async () => {
      return {
        ok: false,
        status: 500,
        json: async () => {
          throw new Error("not json");
        },
      } as unknown as Response;
    });
    await expect(malformedDenied.client.downloadEncryptedExport("export-4")).rejects.toMatchObject({
      code: "http_500",
    });

    const offline = makeClient(async () => {
      throw new Error("offline");
    });
    await expect(offline.client.downloadEncryptedExport("export-5")).rejects.toMatchObject({
      code: "network_error",
    });
  });

  it("notifies the shell and clears the stored session when the core rejects it", async () => {
    const invalidListener = vi.fn();
    window.addEventListener(DUSHU_SESSION_INVALID_EVENT, invalidListener);
    try {
      const rejected = makeClient(async () =>
        jsonResponse({ error: { code: "session_invalid", message: "session has been revoked" } }, 401),
      );
      rejected.client.setSession(session);
      await expect(rejected.client.listProjects()).rejects.toMatchObject({
        code: "session_invalid",
        status: 401,
      });
      expect(rejected.client.sessionToken).toBeNull();
      expect(rejected.storage.values.has(SESSION_STORAGE_KEY)).toBe(false);
      expect(invalidListener).toHaveBeenCalledTimes(1);

      // A wrong password is an authentication failure, not an expired session: nothing is cleared.
      const badLogin = makeClient(async () =>
        jsonResponse({ error: { code: "invalid_credentials", message: "bad credentials" } }, 401),
      );
      await expect(badLogin.client.login("owner@dushu.test", "wrong")).rejects.toMatchObject({
        code: "invalid_credentials",
      });
      expect(invalidListener).toHaveBeenCalledTimes(1);
    } finally {
      window.removeEventListener(DUSHU_SESSION_INVALID_EVENT, invalidListener);
    }
  });

  it("covers every typed endpoint wrapper (read, write, query and payload variants)", async () => {
    const { client, calls } = makeClient(async (url) => {
      if (url.endsWith("/account/login") || url.endsWith("/account/switch")) {
        return jsonResponse(session);
      }
      if (url.endsWith("/exports/export-1/download")) return jsonResponse({});
      return jsonResponse({ revoked: true, receipt: { id: "receipt-1" } });
    });
    const file = new File(["hello"], "note.txt", { type: "text/plain" });
    const taskId = "task-1";

    await client.getOnboardingStatus();
    await client.initialize({
      owner_email: "owner@dushu.test",
      owner_password: "passphrase-123",
      display_name: "所有者",
      storage_mode: "local",
    });
    await expect(client.login(session.user.email, "passphrase")).resolves.toEqual(session);
    client.setSession(session);
    await client.logout();
    client.setSession(session);
    await client.switchAccount("owner@dushu.test", "passphrase");
    await client.createMember({ email: "m@dushu.test", password: "passphrase-123", display_name: "成员" });
    await client.getPrivacySummary();
    await client.updatePrivacySettings({ cloud_route_enabled: true, storage_mode: "local" });
    await client.setBackupDir("D:/backup");
    await client.listProjects();
    await client.createProject("项目");
    await client.createDataset("project-1", "资料");
    await client.createDataset("project-1", "私有", false);
    await client.listDocuments("dataset-1");
    await client.getDocument("document-1");
    await client.listJobs("dataset-1");
    await client.uploadDocument("dataset-1", file);
    await client.uploadDocument("dataset-1", file, { dataClass: "L2", title: "标题" });
    await client.createNote("dataset-1", "笔记", "正文");
    await client.createNote("dataset-1", "笔记", "正文", "L3");
    await client.uploadDocumentVersion("document-1", file, "hash");
    await client.uploadDocumentVersion("document-1", file, "hash", { dataClass: "L1", title: "标题" });
    await client.retryJob("job-1");
    await client.cancelJob("job-1");
    await client.resolveChunk("chunk-1");
    await client.getChunkSource("chunk-1");
    await client.answer({ projectId: "p1", datasetId: "d1", query: "问题" });
    await client.answer({
      projectId: "p1",
      datasetId: "d1",
      query: "问题",
      sessionMode: "deep",
      contextTokens: 1000,
      memorySessionId: "session-1",
    });
    await client.submitAnswerFeedback("answer-1", "useful");
    await client.getContinuation("p1");
    await client.getContinuation("p1", "d1");
    await client.recordContinuityItem("p1", { kind: "goal", text: "目标" });
    await client.recordContinuityItem("p1", {
      kind: "decision",
      text: "决定",
      status: "superseded",
      datasetId: "d1",
      sourceChunkId: "c1",
      supersedesId: "i0",
    });
    await client.continueWork("p1");
    await client.continueWork("p1", "d1");
    await client.getMemoryOverview();
    await client.getMemoryOverview("p1");
    await client.getMemorySettings();
    await client.setLearningConsent(true);
    await client.createMemorySession({ projectId: "p1", datasetId: "d1", mode: "learning" });
    await client.listMemorySessions();
    await client.listMemorySessions("p1");
    await client.getMemorySession("session-1");
    await client.recordMemoryExchange("session-1", { question: "q", answer: "a" });
    await client.recordMemoryExchange("session-1", {
      question: "q",
      answer: "a",
      citationIds: ["c1"],
    });
    await client.endMemorySession("session-1");
    await client.cleanupMemory();
    await client.listMemoryEntries();
    await client.listMemoryEntries("p1");
    await client.listMemoryConflicts();
    await client.listMemoryConflicts("p1");
    await client.previewMemorySave({ projectId: "p1", datasetId: "d1", kind: "fact", text: "内容" });
    await client.previewMemorySave({
      projectId: "p1",
      datasetId: "d1",
      kind: "fact",
      text: "内容",
      factKey: "k",
      sourceChunkId: "c1",
    });
    await client.confirmMemorySave("preview-1");
    await client.confirmMemorySave("preview-1", "entry-0");
    await client.cancelMemorySave("preview-1");
    await client.reindexMemory("p1");
    await client.correctMemoryEntry("entry-1", "新内容");
    await client.correctMemoryEntry("entry-1", "新内容", "理由");
    await client.listMemoryCorrections();
    await client.listMemoryCorrections("p1");
    await client.createEncryptedExport("p1", "passphrase");
    await client.listEncryptedExports();
    await client.listEncryptedExports("p1");
    await client.downloadEncryptedExport("export-1");
    await client.verifyEncryptedExport("export-1", "passphrase");
    await client.deleteDocument("document-1");
    await client.listDeletionReceipts();
    await client.getDeletionReceipt("receipt-1");
    await client.retryDeletionReceipt("receipt-1");
    await client.replayDeletionLedger();
    await client.recoverLearningJobs();
    await client.processLearningJobs();
    await client.getMemoryFeedback();
    await client.listMembers();
    await client.createInvitation({ email: "invitee@dushu.test" });
    await client.createInvitation({
      email: "invitee@dushu.test",
      display_name: "受邀人",
      kind: "device_pairing",
      role_template: "reader",
      dataset_id: "d1",
      ttl_hours: 48,
    });
    await client.listInvitations();
    await client.revokeInvitation("invite-1");
    await client.acceptInvitation({ code: "code-1" });
    await client.acceptInvitation({ code: "code-2", password: "p", display_name: "d", device_name: "n" });
    await client.disableMember("member-1");
    await client.ensureMemberWorkspace("member-1");
    await client.listDatasetGrants("dataset-1");
    await client.grantDataset("dataset-1", { target_user_id: "user-2" });
    await client.grantDataset("dataset-1", {
      target_user_id: "user-2",
      role_template: "reader",
      permissions: ["read"],
    });
    await client.revokeDatasetGrant("dataset-1", "user-2");
    await client.listDevices();
    await client.listDevices("member-1");
    await client.revokeDevice("device-1");
    await client.getLanSettings();
    await client.updateLanSettings({ enabled: true, bind_host: "127.0.0.1", port: 8765 });
    await client.probeLan("https://127.0.0.1:8765");
    await client.createTaskDraft({ project_id: "p1", text: "请整理", idempotency_key: "k1" });
    await client.listTaskDrafts();
    await client.listTaskDrafts("p1");
    await client.getTaskDraft("draft-1");
    await client.discardTaskDraft("draft-1");
    await client.confirmTaskDraft("draft-1", { idempotency_key: "k2", explicit_authorized: true });
    await client.resolveTaskCommand({ task_id: taskId, command: "开始", idempotency_key: "k3" });
    await client.resolveTaskCommand({
      task_id: taskId,
      command: "提交",
      idempotency_key: "k4",
      result_summary: "完成",
      note: "备注",
    });
    await client.listTasks();
    await client.listTasks({ scope: "mine", status: "in_progress" });
    await client.getTask(taskId);
    await client.taskAction(taskId, { action: "start", idempotency_key: "k5" });
    await client.taskAction(taskId, {
      action: "progress",
      idempotency_key: "k6",
      expected_version: 2,
      note: "进度",
      checklist: [{ text: "要点", done: true }],
      result_summary: "阶段",
    });
    await client.listTaskMessages(taskId);
    await client.postTaskMessage(taskId, { content: "消息", idempotency_key: "k7" });
    await client.postTaskMessage(taskId, {
      content: "消息",
      idempotency_key: "k8",
      kind: "supplement",
      attachments: [],
    });
    await client.claimAiTask({ ai_user_id: "ai-1" });
    await client.claimAiTask({ ai_user_id: "ai-1", idempotency_key: "k9" });
    await client.processAiTaskAction(taskId, {
      ai_user_id: "ai-1",
      action: "progress",
      idempotency_key: "k10",
    });
    await client.processAiTaskAction(taskId, {
      ai_user_id: "ai-1",
      action: "submit",
      idempotency_key: "k11",
      note: "备注",
      checklist: [{ text: "要点", done: true }],
      result_summary: "完成",
    });
    await client.scanTaskTimers();
    await client.listNotifications();
    await client.listNotifications({ unreadOnly: true, limit: 20 });
    await client.markNotificationRead("notification-1");
    await client.getConnectorPolicy();
    await client.updateConnectorPolicy(["D:/docs"]);
    await client.listModelComponents();
    await client.downloadModelComponent("minilm-config");
    await client.cancelModelComponent("minilm-config");
    await client.getBackupSchedule();
    await client.updateBackupSchedule({ enabled: true, daily_time_utc: "03:00" });
    await client.runBackupSchedule();
    await client.listDesktopNotifications(5);
    await client.acknowledgeDesktopNotification("notification-1");
    await client.getUpdateConfig();
    await client.verifyUpdate("D:/update-bundle");
    await client.applyUpdate("D:/update-bundle", "D:/app");
    await client.prepareTaskSnapshot(taskId);
    await client.prepareTaskSnapshot(taskId, {
      reference_document_ids: ["document-1"],
      retention_policy: "ephemeral",
    });
    await client.getTaskSnapshot(taskId);
    await client.getTaskReview(taskId);
    await client.analyzeTaskReview(taskId);
    await client.createTaskFinding(taskId, {
      location: "第一段",
      excerpt: "原文",
      category: "numeric",
      severity: "high",
      explanation: "说明",
      evidence_ids: ["c1"],
    });
    await client.createTaskFinding(taskId, {
      location: "第一段",
      excerpt: "原文",
      category: "numeric",
      severity: "low",
      explanation: "说明",
      suggestion: "建议",
      evidence_ids: ["c1"],
      verification_status: "unverified",
    });
    await client.decideTaskFinding(taskId, "finding-1", { decision: "accept" });
    await client.decideTaskFinding(taskId, "finding-1", { decision: "reject", note: "不成立" });
    await client.adoptTaskReview(taskId, { base_hash: "h", new_text: "新文本" });
    await client.adoptTaskReview(taskId, { base_hash: "h", new_text: "新文本", note: "采纳" });

    expect(calls.length).toBeGreaterThan(120);
    expect(calls.every((call) => call.url.startsWith("http://127.0.0.1:9999/"))).toBe(true);
    const upload = calls.find((call) => call.url.endsWith("/datasets/dataset-1/documents/import"));
    expect(upload?.init?.body).toBeInstanceOf(FormData);
    const jsonWrite = calls.find((call) => call.url.endsWith("/projects") && call.init?.method === "POST");
    expect(JSON.parse(String(jsonWrite?.init?.body))).toMatchObject({
      session_token: "session-token",
      name: "项目",
    });
  });

  it("sends empty session tokens for new P0 closure endpoints when not logged in", async () => {
    const { client, calls } = makeClient();
    await client.updateConnectorPolicy([]);
    await client.downloadModelComponent("minilm-config");
    await client.cancelModelComponent("minilm-config");
    await client.updateBackupSchedule({ paused: true });
    await client.runBackupSchedule();
    await client.acknowledgeDesktopNotification("notification-1");
    await client.verifyUpdate("D:/bundle");
    await client.applyUpdate("D:/bundle", "D:/app");
    for (const call of calls) {
      expect(JSON.parse(String(call.init?.body))).toMatchObject({ session_token: "" });
    }
  });
});