import { useCallback, useEffect, useState } from "react";
import {
  Check,
  CloudOff,
  Cpu,
  Database,
  FileLock2,
  HardDrive,
  Loader2,
  RefreshCw,
  ShieldCheck,
  X,
} from "lucide-react";
import {
  Badge,
  Banner,
  BannerDescription,
  BannerTitle,
  Button,
  Dialog,
  DialogBody,
  DialogClose,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
  IconTile,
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
  Switch,
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
  TableScroll,
  Text,
  helperText,
  useToast,
} from "@botiverse/raft-ui";
import type {
  ConnectorPolicyStatus,
  ModelComponentSummary,
  PrivacyEvent,
  PrivacySettingsPatch,
  PrivacySummary,
} from "@/lib/api";
import {
  CLOUD_AUTH_METHODS,
  CLOUD_PROVIDERS,
  CUSTOM_MODEL_ID,
  CUSTOM_PROVIDER_ID,
  DEFAULT_CLOUD_AUTH_METHOD,
  DEFAULT_CLOUD_PROVIDER,
  authMethodLabel,
  defaultModelFor,
  isKnownProvider,
  modelLabel,
  providerLabel,
  resolveProvider,
  type CloudAuthMethod,
} from "@/lib/cloudModels";
import { errorText, useResolvedClient, type ClientProp } from "@/lib/live";
import { Shell } from "@/shell/Shell";
import { Caption, Code, Meta } from "@/ui/Text";
import { SectionLabel, ToneBadge } from "@/ui/Page";

const LEVELS = [
  {
    level: "L1",
    title: "一般资料",
    rule: "授权后可使用云端模型",
    detail: "例如公开材料、普通读书笔记、通用模板与已公开的宣传材料。即使允许云端，也只在单次授权内发送回答所需的最少片段。",
    examples: "公开指引 · 写作模板 · 已公开宣传材料",
    tone: "success" as const,
  },
  {
    level: "L2",
    title: "私人资料",
    rule: "默认仅本地；云端需按次授权且最小化证据",
    detail: "每次云端处理都需要你当场确认，并先展示要发送的片段；默认只用本地模型处理。",
    examples: "私人笔记 · 项目记录 · 联系人信息",
    tone: "information" as const,
  },
  {
    level: "L3",
    title: "高敏资料",
    rule: "永不出本地",
    detail: "不参与任何云端请求，也不进入出站记录的可选附件；只在本机索引与本地模型内处理，或按设置禁止索引。",
    examples: "身份材料 · 财务明细 · 健康信息",
    tone: "warning" as const,
  },
] as const;

const EVENT_LABELS: Record<string, string> = {
  "gateway.egress": "出站审计",
  "privacy.settings.update": "隐私设置",
  "onboarding.initialize": "首次初始化",
};

function componentLabel(component: ModelComponentSummary): string {
  const state = component.state ?? {};
  if (state.usable) return "可用";
  if (state.status === "downloading") {
    const percent =
      component.size_bytes > 0
        ? Math.min(100, Math.round(((state.bytes_downloaded ?? 0) / component.size_bytes) * 100))
        : 0;
    return `下载中 ${percent}%`;
  }
  if (state.status === "cancelled") return "已取消 · 可续传";
  if (state.status === "failed") return "校验失败";
  return "未安装";
}

function formatBytes(bytes: number): string {
  if (bytes >= 1024 ** 3) return `${(bytes / 1024 ** 3).toFixed(1)} GB`;
  if (bytes >= 1024 ** 2) return `${(bytes / 1024 ** 2).toFixed(1)} MB`;
  return `${bytes} B`;
}

function formatTime(value: string | null): string {
  if (!value) return "时间未知";
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? value : date.toLocaleString("zh-CN", { hour12: false });
}

function eventSummary(event: PrivacyEvent): string {
  const detail = event.detail ?? {};
  if (event.action === "gateway.egress") {
    const route = detail.route === "cloud" ? "云端" : "本地";
    const status = event.outcome === "denied" ? "已拒绝" : "已放行";
    const reason = typeof detail.error_category === "string" ? ` · 原因 ${detail.error_category}` : "";
    return `${status} · 数据级 ${String(detail.data_class ?? "未知")} · ${route}路由 · ${String(detail.evidence_count ?? 0)} 个证据块${reason}`;
  }
  if (event.action === "privacy.settings.update") {
    return `存储模式 ${String(detail.storage_mode ?? "未知")} · 云端路由 ${detail.cloud_route_enabled ? "开启" : "关闭"} · L1 云端授权 ${detail.l1_cloud_authorized ? "已授权" : "未授权"}`;
  }
  return `结果 ${event.outcome}`;
}

function eventRow(event: PrivacyEvent, index: number) {
  const detail = event.detail ?? {};
  const route = detail.route === "cloud" ? "云端" : "本地";
  const denied = event.outcome === "denied";
  return {
    id: `${event.created_at ?? "event"}-${index}`,
    time: formatTime(event.created_at),
    event: EVENT_LABELS[event.action] ?? event.action,
    detail: eventSummary(event),
    level: typeof detail.data_class === "string" ? detail.data_class : "—",
    target: typeof detail.route === "string" ? (route === "云端" ? "云端 · 受控" : "本地") : "—",
    basis: denied ? "已拒绝" : event.outcome,
    evidence: typeof detail.evidence_count === "number" ? `${detail.evidence_count} 个片段` : "—",
    result: denied ? "已拒绝" : "已放行",
    ok: !denied,
  };
}

export function PrivacyWorkspace({ client }: { client?: ClientProp }) {
  const toast = useToast();
  const { api, connecting, reconnect } = useResolvedClient(client);
  const [summary, setSummary] = useState<PrivacySummary | null>(null);
  const [loaded, setLoaded] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [componentsOpen, setComponentsOpen] = useState(false);
  const [dialogComponents, setDialogComponents] = useState<ModelComponentSummary[]>([]);
  const [componentBusy, setComponentBusy] = useState<string | null>(null);
  const [connectorPolicy, setConnectorPolicy] = useState<ConnectorPolicyStatus | null>(null);
  const [providerDraft, setProviderDraft] = useState(DEFAULT_CLOUD_PROVIDER);
  const [customProviderDraft, setCustomProviderDraft] = useState("");
  const [modelDraft, setModelDraft] = useState("");
  const [customModelDraft, setCustomModelDraft] = useState("");
  const [authMethodDraft, setAuthMethodDraft] = useState<CloudAuthMethod>(DEFAULT_CLOUD_AUTH_METHOD);
  const [apiKeyDraft, setApiKeyDraft] = useState("");
  const [loginAccountDraft, setLoginAccountDraft] = useState("");
  const [loginPasswordDraft, setLoginPasswordDraft] = useState("");

  const load = useCallback(async () => {
    if (!api) return;
    setError(null);
    try {
      const next = await api.getPrivacySummary();
      setSummary(next);
    } catch (err) {
      setError(errorText(err));
    } finally {
      setLoaded(true);
    }
  }, [api]);

  useEffect(() => {
    setLoaded(false);
    setSummary(null);
    if (!api) return;
    void load();
  }, [api, load]);

  const refreshComponents = useCallback(async () => {
    if (!api) return;
    try {
      const response = await api.listModelComponents();
      setDialogComponents(response.components);
      setSummary((current) =>
        current
          ? {
              ...current,
              components: response.components,
              local_model_usable: response.local_model_usable ?? current.local_model_usable,
            }
          : current,
      );
    } catch (err) {
      toast.error("无法读取模型组件", { description: errorText(err) });
    }
  }, [api, toast]);

  const openComponents = useCallback(async () => {
    setComponentsOpen(true);
    setDialogComponents(summary?.components ?? []);
    if (!api) return;
    try {
      const policy = await api.getConnectorPolicy();
      setConnectorPolicy(policy);
    } catch {
      setConnectorPolicy(null);
    }
    await refreshComponents();
  }, [api, refreshComponents, summary?.components]);

  const downloadComponent = async (componentId: string) => {
    if (!api) return;
    setComponentBusy(componentId);
    try {
      await api.downloadModelComponent(componentId);
      toast.success("已开始下载模型组件", { description: "下载完成后会校验哈希并更新可用状态。" });
      // 后台任务刚被排入队列时状态可能还没写成 downloading，稍等片刻再读一次，
      // 之后的轮询（见下方 useEffect）会继续跟进直到完成/失败/取消。
      await new Promise((resolve) => window.setTimeout(resolve, 250));
      await refreshComponents();
    } catch (err) {
      toast.error("无法开始下载", { description: errorText(err) });
    } finally {
      setComponentBusy(null);
    }
  };

  const cancelComponent = async (componentId: string) => {
    if (!api) return;
    setComponentBusy(componentId);
    try {
      await api.cancelModelComponent(componentId);
      toast.info("已请求取消下载");
      await refreshComponents();
    } catch (err) {
      toast.error("无法取消下载", { description: errorText(err) });
    } finally {
      setComponentBusy(null);
    }
  };

  // 组件面板打开且存在下载中的组件时持续刷新进度，下载结束（完成/失败/取消）后自动停止轮询。
  const componentDownloading = dialogComponents.some(
    (item) => item.state?.status === "downloading",
  );
  useEffect(() => {
    if (!componentsOpen || !componentDownloading || !api) return;
    const timer = window.setInterval(() => {
      void refreshComponents();
    }, 800);
    return () => window.clearInterval(timer);
  }, [componentsOpen, componentDownloading, api, refreshComponents]);

  useEffect(() => {
    if (!summary) return;
    if (summary.cloud_provider && isKnownProvider(summary.cloud_provider)) {
      setProviderDraft(summary.cloud_provider);
      setCustomProviderDraft("");
    } else {
      setProviderDraft(CUSTOM_PROVIDER_ID);
      setCustomProviderDraft(summary.cloud_provider || "");
    }
    const provider = resolveProvider(summary.cloud_provider);
    if (summary.cloud_model && provider.models.some((item) => item.id === summary.cloud_model)) {
      setModelDraft(summary.cloud_model);
      setCustomModelDraft("");
    } else {
      setModelDraft(CUSTOM_MODEL_ID);
      setCustomModelDraft(summary.cloud_model || "");
    }
    setAuthMethodDraft((summary.cloud_auth_method as CloudAuthMethod) || DEFAULT_CLOUD_AUTH_METHOD);
    setLoginAccountDraft(summary.cloud_login_account || "");
    setApiKeyDraft("");
    setLoginPasswordDraft("");
  }, [summary]);

  const refresh = async () => {
    if (!api) {
      setError("尚未连接本地核心服务，无法刷新隐私状态。");
      return;
    }
    setBusy(true);
    setError(null);
    try {
      const next = await api.getPrivacySummary();
      setSummary(next);
      toast.success("已刷新隐私状态", {
        description: `共 ${next.recent_events.length} 条隐私事件；本地模型${next.local_model_usable ? "可用" : "未就绪"}。`,
      });
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  };

  const updateSettings = async (patch: PrivacySettingsPatch): Promise<PrivacySummary | null> => {
    if (!api || !summary) return null;
    setBusy(true);
    setError(null);
    try {
      const next = await api.updatePrivacySettings(patch);
      setSummary(next);
      toast.success("隐私设置已更新");
      return next;
    } catch (err) {
      setError(errorText(err));
      return null;
    } finally {
      setBusy(false);
    }
  };

  const canEdit = Boolean(api?.sessionUser?.is_owner);
  const localOnly = summary?.storage_mode === "local";
  const controlsDisabled = busy || !canEdit || !summary || !api;
  const components = summary?.components ?? [];
  const readyCount = components.filter((item) => item.state?.usable).length;
  const selectedProvider =
    providerDraft === CUSTOM_PROVIDER_ID ? null : resolveProvider(providerDraft);
  const providerModels = selectedProvider?.models ?? [];
  const credentialConfigured = Boolean(summary?.cloud_credential_configured);

  const saveApiKey = async () => {
    const value = apiKeyDraft.trim();
    if (!value) {
      toast.error("请填写 API Key");
      return;
    }
    const next = await updateSettings({ cloud_api_key: value });
    if (next) {
      setApiKeyDraft("");
      toast.success("API Key 已加密保存");
    }
  };

  const saveLogin = async () => {
    const account = loginAccountDraft.trim();
    const password = loginPasswordDraft;
    if (!account) {
      toast.error("请填写登录账号");
      return;
    }
    if (!password && !(credentialConfigured && summary?.cloud_login_account === account)) {
      toast.error("请填写登录密码");
      return;
    }
    const next = await updateSettings({
      cloud_login_account: account,
      cloud_login_password: password || undefined,
    });
    if (next) {
      setLoginPasswordDraft("");
      toast.success("登录信息已加密保存");
    }
  };
  const selectClass =
    "h-control w-full rounded-control border-[1.5px] border-line-field bg-layer-card px-3 text-body outline-none focus:shadow-focus disabled:cursor-not-allowed disabled:opacity-60";

  return (
    <Shell>
      <Panel edge="inset" className="flex size-full min-h-0 flex-1 flex-col bg-layer-canvas">
        <PanelHeader>
          <PanelHeaderIcon>
            <Cpu />
          </PanelHeaderIcon>
          <PanelHeaderContent>
            <PanelHeading>
              <PanelTitle render={<h1 />}>模型与隐私</PanelTitle>
            </PanelHeading>
            <PanelMeta>模型路由 · 数据分级 L1/L2/L3 · 出站与授权记录 · 日志策略</PanelMeta>
          </PanelHeaderContent>
          <PanelActions>
            <PanelAction aria-label="刷新隐私状态" onClick={() => void refresh()}>
              <RefreshCw />
            </PanelAction>
          </PanelActions>
        </PanelHeader>

        <PanelBody>
          <PanelScrollViewport>
            <PanelScrollContent className="mx-auto grid w-full max-w-[1480px] content-start gap-6 px-(--page-inset) py-5">
              {error ? (
                <div role="alert" className="rounded-container border border-danger-400 bg-layer-card p-3 text-footnote">
                  {error}
                </div>
              ) : null}

              <Banner status="info">
                <ShieldCheck aria-hidden />
                <BannerTitle>
                  {summary?.storage_mode === "local"
                    ? "当前为仅本地模式：资料不会离开这台设备"
                    : summary?.cloud_route_enabled
                      ? "云端路由受控开启：仅按次授权后发送最小必要片段"
                      : "云端路由已关闭：默认一切都在本机处理"}
                </BannerTitle>
                <BannerDescription>
                  {helperText(
                    summary
                      ? `存储模式 ${summary.storage_mode === "local" ? "仅本地" : "允许云端路由"} · 云端路由${summary.cloud_route_enabled ? "已启用" : "已关闭"} · L1 ${summary.l1_cloud_authorized ? "已授权" : "未授权"} · 本地模型${summary.local_model_usable ? "可用" : "未就绪"}。L3 永不出本地；含密码、私钥、令牌或恢复码的文件在导入前就会被拒绝。`
                      : "尚未读取到本机隐私状态。请确认本地核心服务已启动并登录本机账号。",
                    { why: "consequence", about: "privacy" },
                  )}
                </BannerDescription>
              </Banner>

              <section className="grid gap-3">
                <SectionLabel>模型路由</SectionLabel>
                <div className="grid gap-3 md:grid-cols-2">
                  <div className="grid gap-2 rounded-container border border-line-hairline bg-layer-card p-4">
                    <div className="flex items-start gap-3">
                      <IconTile size="md" aria-hidden>
                        <HardDrive />
                      </IconTile>
                      <div className="min-w-0 flex-1">
                        <div className="flex flex-wrap items-center gap-2">
                          <Text.Sans size="body" className="font-bold">
                            本地模型
                          </Text.Sans>
                          {!summary ? (
                            <ToneBadge tone="muted">未知</ToneBadge>
                          ) : summary.local_model_usable ? (
                            <ToneBadge tone="success">可用 · 默认</ToneBadge>
                          ) : (
                            <ToneBadge tone="warning">未就绪</ToneBadge>
                          )}
                        </div>
                        <Caption>独立模型组件 · 仅本机 · 不联网 · 不用于训练</Caption>
                      </div>
                    </div>
                    <dl className="m-0 grid gap-1.5 text-caption">
                      <div className="flex justify-between gap-2">
                        <dt className="m-0"><Caption>负责范围</Caption></dt>
                        <dd className="m-0 text-right">全部 L2 / L3 资料 · 所有对话 · 任务执行</dd>
                      </div>
                      <div className="flex justify-between gap-2">
                        <dt className="m-0"><Caption>离线问答</Caption></dt>
                        <dd className="m-0 text-right">
                          {summary ? (summary.local_model_usable ? "可用" : "不可用（不伪造回答）") : "尚未读取"}
                        </dd>
                      </div>
                      <div className="flex justify-between gap-2">
                        <dt className="m-0"><Caption>模型目录</Caption></dt>
                        <dd className="m-0 max-w-[70%] break-all text-right font-mono text-mono-meta">
                          {summary?.model_dir || "未设置"}
                        </dd>
                      </div>
                    </dl>
                    <div className="flex items-center justify-between gap-2 border-t border-line-hairline pt-2">
                      <Meta>
                        {components.length === 0
                          ? "尚未配置本地模型组件"
                          : `${readyCount} / ${components.length} 个组件可用`}
                      </Meta>
                      <Button variant="outline" size="lg" onClick={() => void openComponents()} disabled={!summary}>
                        查看模型组件
                      </Button>
                    </div>
                  </div>

                  <div className="grid gap-2 rounded-container border border-line-hairline bg-layer-card p-4">
                    <div className="flex items-start gap-3">
                      <IconTile size="md" variant="information" aria-hidden>
                        <CloudOff />
                      </IconTile>
                      <div className="min-w-0 flex-1">
                        <div className="flex flex-wrap items-center gap-2">
                          <Text.Sans size="body" className="font-bold">
                            云端模型（可选）
                          </Text.Sans>
                          <ToneBadge tone={summary?.cloud_route_enabled ? "information" : "muted"}>
                            {summary?.cloud_route_enabled ? "受控开启" : "已关闭"}
                          </ToneBadge>
                        </div>
                        <Caption>
                          {!canEdit
                            ? "仅空间所有者可修改隐私设置；当前账号为只读。"
                            : "不配置时所有功能仍可用；开启后也不会自动发送任何内容。"}
                        </Caption>
                      </div>
                    </div>
                    <div className="grid gap-2.5">
                      <label className="flex items-center justify-between gap-3 rounded-control bg-fill-subtle px-3 py-2">
                        <span className="grid gap-0.5">
                          <span className="text-footnote font-medium">默认仅用本地模型</span>
                          <Caption>当前：{summary ? (localOnly ? "仅本地（云路由关闭）" : "允许云端路由") : "尚未读取"}。关闭后仍需每次按次授权，不会自动切换到云端。</Caption>
                        </span>
                        <Switch
                          checked={localOnly}
                          disabled={controlsDisabled}
                          onCheckedChange={(checked) =>
                            void updateSettings({ storage_mode: checked ? "local" : "cloud_allowed" })
                          }
                          aria-label="默认仅用本地模型"
                        />
                      </label>
                      <label className="flex items-center justify-between gap-3 rounded-control bg-fill-subtle px-3 py-2">
                        <span className="grid gap-0.5">
                          <span className="text-footnote font-medium">启用云端路由</span>
                          <Caption>仅本地模式下固定关闭；开启后仍需按次授权。</Caption>
                        </span>
                        <Switch
                          checked={Boolean(summary?.cloud_route_enabled)}
                          disabled={controlsDisabled || localOnly}
                          onCheckedChange={(checked) => void updateSettings({ cloud_route_enabled: checked })}
                          aria-label="启用云端路由"
                        />
                      </label>
                      <label className="flex items-center justify-between gap-3 rounded-control bg-fill-subtle px-3 py-2">
                        <span className="grid gap-0.5">
                          <span className="text-footnote font-medium">授权 L1 资料使用云端</span>
                          <Caption>仅对 L1 与 L2 生效；L3 永远不会出现云端选项。</Caption>
                        </span>
                        <Switch
                          checked={Boolean(summary?.l1_cloud_authorized)}
                          disabled={controlsDisabled || localOnly || !summary?.cloud_route_enabled}
                          onCheckedChange={(checked) => void updateSettings({ l1_cloud_authorized: checked })}
                          aria-label="授权 L1 资料使用云端"
                        />
                      </label>
                      <Caption>
                        云端处理仅限摘要与 OCR 等明确场景；每次授权只对单次请求有效，不会形成长期许可。
                      </Caption>
                      <div className="grid gap-2 rounded-control border border-line-hairline bg-fill-subtle p-3">
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <span className="text-footnote font-medium">云端模型商、模型与认证</span>
                          <Meta>
                            {summary
                              ? `${providerLabel(summary.cloud_provider)} · ${modelLabel(summary.cloud_provider, summary.cloud_model)} · ${authMethodLabel(summary.cloud_auth_method)}`
                              : "尚未读取"}
                          </Meta>
                        </div>
                        <div className="grid gap-2 sm:grid-cols-2">
                          <label className="grid gap-1">
                            <Caption>模型商</Caption>
                            <select
                              className={selectClass}
                              aria-label="云端模型商"
                              value={providerDraft}
                              disabled={controlsDisabled || localOnly}
                              onChange={(event) => {
                                const providerId = event.target.value;
                                setProviderDraft(providerId);
                                if (providerId === CUSTOM_PROVIDER_ID) {
                                  setModelDraft(CUSTOM_MODEL_ID);
                                  setCustomModelDraft(summary?.cloud_model ?? "");
                                  return;
                                }
                                const firstModel = defaultModelFor(providerId);
                                setModelDraft(firstModel);
                                setCustomModelDraft("");
                                void updateSettings({
                                  cloud_provider: providerId,
                                  cloud_model: firstModel,
                                });
                              }}
                            >
                              {CLOUD_PROVIDERS.map((provider) => (
                                <option key={provider.id} value={provider.id}>
                                  {provider.label}
                                </option>
                              ))}
                            </select>
                          </label>
                          <label className="grid gap-1">
                            <Caption>模型</Caption>
                            <select
                              className={selectClass}
                              aria-label="云端模型"
                              value={modelDraft}
                              disabled={controlsDisabled || localOnly}
                              onChange={(event) => {
                                const nextModel = event.target.value;
                                setModelDraft(nextModel);
                                if (nextModel === CUSTOM_MODEL_ID) {
                                  setCustomModelDraft(summary?.cloud_model ?? "");
                                  return;
                                }
                                void updateSettings({ cloud_model: nextModel });
                              }}
                            >
                              {providerModels.map((item) => (
                                <option key={item.id} value={item.id}>
                                  {item.label}
                                </option>
                              ))}
                              <option value={CUSTOM_MODEL_ID}>自定义模型 ID…</option>
                            </select>
                          </label>
                          {providerDraft === CUSTOM_PROVIDER_ID ? (
                            <div className="grid gap-1 sm:col-span-2">
                              <Caption>自定义模型商名称</Caption>
                              <div className="flex flex-wrap gap-2">
                                <input
                                  className={`${selectClass} min-w-0 flex-1`}
                                  value={customProviderDraft}
                                  disabled={controlsDisabled || localOnly}
                                  onChange={(event) => setCustomProviderDraft(event.target.value)}
                                  placeholder="例如：公司内部模型网关 / My Gateway"
                                  aria-label="自定义模型商名称"
                                />
                                <Button
                                  variant="outline"
                                  size="lg"
                                  disabled={controlsDisabled || localOnly || !customProviderDraft.trim()}
                                  onClick={() => void updateSettings({ cloud_provider: customProviderDraft.trim() })}
                                >
                                  保存模型商
                                </Button>
                              </div>
                            </div>
                          ) : null}
                          {modelDraft === CUSTOM_MODEL_ID ? (
                            <div className="grid gap-1 sm:col-span-2">
                              <Caption>自定义模型 ID</Caption>
                              <div className="flex flex-wrap gap-2">
                                <input
                                  className={`${selectClass} min-w-0 flex-1`}
                                  value={customModelDraft}
                                  disabled={controlsDisabled || localOnly}
                                  onChange={(event) => setCustomModelDraft(event.target.value)}
                                  placeholder="例如：my-org/my-model-v1"
                                  aria-label="自定义模型 ID"
                                />
                                <Button
                                  variant="outline"
                                  size="lg"
                                  disabled={controlsDisabled || localOnly || !customModelDraft.trim()}
                                  onClick={() => {
                                    const value = customModelDraft.trim();
                                    if (!value) {
                                      toast.error("请填写自定义模型 ID");
                                      return;
                                    }
                                    void updateSettings({ cloud_model: value });
                                  }}
                                >
                                  保存模型
                                </Button>
                              </div>
                            </div>
                          ) : null}
                          <label className="grid gap-1">
                            <Caption>认证方式</Caption>
                            <select
                              className={selectClass}
                              aria-label="云端认证方式"
                              value={authMethodDraft}
                              disabled={controlsDisabled || localOnly}
                              onChange={(event) => {
                                const method = event.target.value as CloudAuthMethod;
                                setAuthMethodDraft(method);
                                void updateSettings({ cloud_auth_method: method });
                              }}
                            >
                              {CLOUD_AUTH_METHODS.map((method) => (
                                <option key={method.id} value={method.id}>
                                  {method.label}
                                </option>
                              ))}
                            </select>
                          </label>
                        </div>
                        {authMethodDraft === "api_key" ? (
                          <div className="grid gap-1">
                            <span className="flex flex-wrap items-center gap-2">
                              <Caption>API Key</Caption>
                              {credentialConfigured ? <ToneBadge tone="success">已加密保存</ToneBadge> : null}
                            </span>
                            <div className="flex flex-wrap gap-2">
                              <input
                                className={`${selectClass} min-w-0 flex-1`}
                                type="password"
                                autoComplete="off"
                                aria-label="云端 API Key"
                                value={apiKeyDraft}
                                disabled={controlsDisabled || localOnly}
                                onChange={(event) => setApiKeyDraft(event.target.value)}
                                placeholder={credentialConfigured ? "已保存（留空保持不变）" : "填写模型商控制台创建的 API Key"}
                              />
                              <Button
                                variant="outline"
                                size="lg"
                                disabled={controlsDisabled || localOnly || !apiKeyDraft.trim()}
                                onClick={() => void saveApiKey()}
                              >
                                保存 API Key
                              </Button>
                              {credentialConfigured ? (
                                <Button
                                  variant="ghost"
                                  size="lg"
                                  disabled={controlsDisabled || localOnly}
                                  onClick={() => void updateSettings({ clear_cloud_credentials: true })}
                                >
                                  清除凭据
                                </Button>
                              ) : null}
                            </div>
                          </div>
                        ) : (
                          <div className="grid gap-2 sm:grid-cols-2">
                            <div className="grid gap-1">
                              <span className="flex flex-wrap items-center gap-2">
                                <Caption>登录账号</Caption>
                                {credentialConfigured ? <ToneBadge tone="success">已加密保存</ToneBadge> : null}
                              </span>
                              <input
                                className={selectClass}
                                aria-label="云端登录账号"
                                value={loginAccountDraft}
                                disabled={controlsDisabled || localOnly}
                                onChange={(event) => setLoginAccountDraft(event.target.value)}
                                placeholder="邮箱、手机号或模型商账号"
                              />
                            </div>
                            <div className="grid gap-1">
                              <Caption>登录密码</Caption>
                              <div className="flex flex-wrap gap-2">
                                <input
                                  className={`${selectClass} min-w-0 flex-1`}
                                  type="password"
                                  autoComplete="off"
                                  aria-label="云端登录密码"
                                  value={loginPasswordDraft}
                                  disabled={controlsDisabled || localOnly}
                                  onChange={(event) => setLoginPasswordDraft(event.target.value)}
                                  placeholder={credentialConfigured ? "已保存（留空保持不变）" : "填写登录密码"}
                                />
                                <Button
                                  variant="outline"
                                  size="lg"
                                  disabled={controlsDisabled || localOnly || !loginAccountDraft.trim()}
                                  onClick={() => void saveLogin()}
                                >
                                  保存登录信息
                                </Button>
                                {credentialConfigured ? (
                                  <Button
                                    variant="ghost"
                                    size="lg"
                                    disabled={controlsDisabled || localOnly}
                                    onClick={() => void updateSettings({ clear_cloud_credentials: true })}
                                  >
                                    清除凭据
                                  </Button>
                                ) : null}
                              </div>
                            </div>
                          </div>
                        )}
                        <Caption>
                          {localOnly
                            ? "当前为仅本地模式；关闭「默认仅用本地模型」后可选择云端模型商、模型与认证方式。"
                            : "模型列表覆盖常见官方模型，也可选择「自定义模型商」或「自定义模型 ID」填写任意模型。API Key 与登录信息仅用本机密钥加密保存，不会写入空间配置或日志。"}
                        </Caption>
                      </div>
                    </div>
                  </div>
                </div>
              </section>

              <section className="grid gap-3">
                <div className="flex items-center justify-between gap-2">
                  <SectionLabel>数据分级</SectionLabel>
                  <Meta>分级在导入时标注，可随时调整；降级需要重新索引</Meta>
                </div>
                <div className="grid gap-3 lg:grid-cols-3">
                  {LEVELS.map((item) => (
                    <article
                      key={item.level}
                      className="grid content-start gap-2 rounded-container border border-line-hairline bg-layer-card p-4"
                    >
                      <div className="flex items-center gap-2">
                        <span className="inline-flex size-9 items-center justify-center rounded-[6px] border-[1.5px] border-sticker-ink bg-fill-frame-medium font-mono text-footnote font-bold">
                          {item.level}
                        </span>
                        <div className="min-w-0">
                          <Text.Sans size="small" className="block font-bold">
                            {item.title}
                          </Text.Sans>
                          <Meta>{item.rule}</Meta>
                        </div>
                      </div>
                      <Caption>{item.detail}</Caption>
                      <div className="mt-1 flex items-start gap-1.5 border-t border-line-hairline pt-2">
                        <FileLock2 className="mt-0.5 size-3.5 shrink-0 text-foreground-hint" aria-hidden />
                        <Meta>示例：{item.examples}</Meta>
                      </div>
                      <div className="flex flex-wrap gap-1.5">
                        <Badge appearance="outline" variant="muted">
                          {item.level === "L3" ? "永不出本地" : item.level === "L2" ? "云端需按次授权" : "授权后可用云端"}
                        </Badge>
                      </div>
                    </article>
                  ))}
                </div>
                <div className="flex items-start gap-2 rounded-container border border-line-hairline bg-fill-subtle p-3">
                  <Database className="mt-0.5 size-4 shrink-0 text-foreground-hint" aria-hidden />
                  <Caption>
                    导入前自动拒绝：密码、私钥、令牌、恢复码。即使文件名被改掉，也会按内容特征检查并说明原因；被拒绝的文件不会写入任何数据集。
                    {summary ? ` 当前空间共有 ${summary.dataset_count} 个数据集。` : ""}
                  </Caption>
                </div>
              </section>

              <section className="grid gap-3">
                <div className="flex items-center justify-between gap-2">
                  <SectionLabel>出站与授权记录</SectionLabel>
                  <Meta>只记录路由元数据，不含正文</Meta>
                </div>
                <div className="overflow-hidden rounded-container border border-line-hairline bg-layer-card">
                  {connecting || (api && !loaded) ? (
                    <div className="flex items-center justify-center gap-2 px-4 py-10">
                      <Loader2 className="size-4 animate-spin" aria-hidden />
                      <Caption>正在读取隐私事件…</Caption>
                    </div>
                  ) : !api ? (
                    <div className="grid place-items-center gap-2 px-4 py-10 text-center">
                      <Caption>尚未连接本地核心服务，无法读取出站与授权记录。</Caption>
                      <Button variant="outline" size="lg" onClick={() => void reconnect()}>
                        <RefreshCw />
                        重试连接
                      </Button>
                    </div>
                  ) : !summary || summary.recent_events.length === 0 ? (
                    <div className="px-4 py-10 text-center">
                      <Caption>暂无隐私事件。发生隐私设置变更或模型出站时会记录在此。</Caption>
                    </div>
                  ) : (
                    <TableScroll>
                      <Table>
                        <TableHeader>
                          <TableRow>
                            <TableHead>时间</TableHead>
                            <TableHead>事项</TableHead>
                            <TableHead>数据级别</TableHead>
                            <TableHead>目标模型</TableHead>
                            <TableHead>授权依据</TableHead>
                            <TableHead>证据数量</TableHead>
                            <TableHead>结果</TableHead>
                          </TableRow>
                        </TableHeader>
                        <TableBody>
                          {summary.recent_events.map((event, index) => {
                            const row = eventRow(event, index);
                            return (
                              <TableRow key={row.id}>
                                <TableCell className="whitespace-nowrap font-mono text-mono-meta">{row.time}</TableCell>
                                <TableCell>
                                  <div className="grid gap-0.5">
                                    <span>{row.event}</span>
                                    <Caption>{row.detail}</Caption>
                                  </div>
                                </TableCell>
                                <TableCell>
                                  <Badge appearance="outline" variant="muted">
                                    {row.level}
                                  </Badge>
                                </TableCell>
                                <TableCell>
                                  <Caption>{row.target}</Caption>
                                </TableCell>
                                <TableCell>
                                  <Caption>{row.basis}</Caption>
                                </TableCell>
                                <TableCell className="whitespace-nowrap">{row.evidence}</TableCell>
                                <TableCell>
                                  <span className="inline-flex items-center gap-1.5">
                                    {row.ok ? (
                                      <Check className="size-3.5 text-foreground-hint" aria-hidden />
                                    ) : (
                                      <X className="size-3.5 text-foreground-hint" aria-hidden />
                                    )}
                                    {row.result}
                                  </span>
                                </TableCell>
                              </TableRow>
                            );
                          })}
                        </TableBody>
                      </Table>
                    </TableScroll>
                  )}
                </div>
              </section>

              <section className="grid gap-3">
                <SectionLabel>日志策略</SectionLabel>
                <div className="grid gap-2">
                  <label className="flex items-center justify-between gap-3 rounded-container border border-line-hairline bg-layer-card px-4 py-3">
                    <span className="grid gap-0.5">
                      <span className="text-footnote font-bold">记录路由元数据</span>
                      <Caption>只记录状态、耗时、错误类别与路由元数据，用于排查失败与性能问题。</Caption>
                    </span>
                    <Switch checked disabled aria-label="记录路由元数据（固定开启）" />
                  </label>
                  <label className="flex items-center justify-between gap-3 rounded-container border border-line-hairline bg-layer-card px-4 py-3">
                    <span className="grid gap-0.5">
                      <span className="text-footnote font-bold">记录正文与模型输出</span>
                      <Caption>默认不记录查询、回答、文档、任务正文和模型输出；此项为产品不变量，界面不可开启。</Caption>
                    </span>
                    <Switch checked={false} disabled aria-label="记录正文与模型输出（不可开启）" />
                  </label>
                  <label className="flex items-center justify-between gap-3 rounded-container border border-line-hairline bg-layer-card px-4 py-3">
                    <span className="grid gap-0.5">
                      <span className="text-footnote font-bold">匿名错误上报</span>
                      <Caption>P0 默认关闭且不提供开启入口；崩溃诊断只保存在本机。</Caption>
                    </span>
                    <Switch checked={false} disabled aria-label="匿名错误上报（不可开启）" />
                  </label>
                </div>
              </section>

              <div className="flex flex-wrap items-center gap-x-4 gap-y-1 border-t border-line-hairline pt-3">
                <Caption>
                  当前本地运行状态：
                  <Code>{summary ? (summary.local_model_usable ? "本地模型可用" : "本地模型未就绪（仅原文检索）") : "尚未读取"}</Code>
                  · 数据目录 <Code>{summary?.data_dir || "未设置"}</Code> · 备份目录{" "}
                  <Code>{summary?.backup_dir || "未设置"}</Code>
                </Caption>
              </div>
            </PanelScrollContent>
          </PanelScrollViewport>
        </PanelBody>
      </Panel>

      <Dialog open={componentsOpen} onOpenChange={setComponentsOpen}>
        <DialogContent size="md">
          <DialogHeader>
            <DialogTitle>模型与解析组件</DialogTitle>
            <DialogClose />
          </DialogHeader>
          <DialogBody className="grid gap-3">
            <DialogDescription>
              {helperText(
                "基础安装包不内置大模型；以下组件按需独立安装并显示体积。未下载本地模型时不会宣称具备离线问答。",
                { why: "consequence", about: "model" },
              )}
            </DialogDescription>
            {dialogComponents.length === 0 ? (
              <Caption>本地核心服务尚未配置任何模型组件。配置真实组件并完成下载与哈希校验前，界面不会声称本地模型就绪。</Caption>
            ) : (
              dialogComponents.map((component) => {
                const usable = Boolean(component.state?.usable);
                const downloading = component.state?.status === "downloading";
                const busy = componentBusy === component.component_id;
                return (
                  <div
                    key={component.component_id}
                    className="flex flex-wrap items-center justify-between gap-3 rounded-container border border-line-hairline bg-layer-card p-3"
                  >
                    <div className="grid min-w-0 gap-0.5">
                      <Text.Sans size="small" className="font-bold">
                        {component.role || component.display_name}
                      </Text.Sans>
                      <Meta>
                        {component.filename} · {formatBytes(component.size_bytes)} · 已下载{" "}
                        {formatBytes(component.state?.bytes_downloaded ?? 0)}
                      </Meta>
                      {component.state?.error ? <Meta>{component.state.error}</Meta> : null}
                    </div>
                    <div className="flex shrink-0 items-center gap-2">
                      <Badge appearance="soft" variant={usable ? "success" : "muted"}>
                        {componentLabel(component)}
                      </Badge>
                      {api?.sessionUser?.is_owner && !usable ? (
                        downloading ? (
                          <Button
                            variant="outline"
                            size="sm"
                            disabled={busy}
                            onClick={() => void cancelComponent(component.component_id)}
                          >
                            取消下载
                          </Button>
                        ) : (
                          <Button
                            variant="outline"
                            size="sm"
                            disabled={busy}
                            onClick={() => void downloadComponent(component.component_id)}
                          >
                            下载
                          </Button>
                        )
                      ) : null}
                    </div>
                  </div>
                );
              })
            )}
            {connectorPolicy ? (
              <div className="grid gap-1 rounded-container border border-line-hairline bg-layer-card p-3">
                <Text.Sans size="small" className="font-bold">
                  导入连接器限制
                </Text.Sans>
                <Meta>
                  仅允许：{connectorPolicy.allowed_import_sources.join("、") || "无"}；已禁用：
                  {connectorPolicy.disabled_connectors.join("、") || "无"}
                </Meta>
                {connectorPolicy.local_directory_allowlist.length > 0 ? (
                  <Caption>本地目录白名单：{connectorPolicy.local_directory_allowlist.join("；")}</Caption>
                ) : null}
              </div>
            ) : null}
            {summary ? <Caption>模型目录：{summary.model_dir || "未设置"}</Caption> : null}
          </DialogBody>
          <DialogFooter>
            <Button variant="outline" onClick={() => void refreshComponents()}>
              刷新状态
            </Button>
            <Button variant="primary" onClick={() => setComponentsOpen(false)}>
              完成
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </Shell>
  );
}