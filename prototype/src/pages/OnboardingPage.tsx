import { useCallback, useEffect, useRef, useState, type ChangeEvent } from "react";
import {
  ArrowLeft,
  ArrowRight,
  Check,
  CheckCircle2,
  Cloud,
  FileText,
  FolderOpen,
  HardDrive,
  Loader2,
  Lock,
  LogIn,
  RefreshCw,
  ShieldCheck,
  Sparkles,
  Upload,
  UserRound,
  XCircle,
} from "lucide-react";
import { Badge, Button, Text, useToast } from "@botiverse/raft-ui";
import {
  type DushuApiClient,
  type DataClass,
  type InitializeResult,
  type OnboardingStatus,
  type ProjectSummary,
  type SessionUser,
  type StorageMode,
} from "@/lib/api";
import { useResolvedClient, errorText, type ClientProp } from "@/lib/live";
import { isDesktopShell, pickDirectory } from "@/lib/desktop";
import {
  CLOUD_AUTH_METHODS,
  CLOUD_PROVIDERS,
  CUSTOM_MODEL_ID,
  CUSTOM_PROVIDER_ID,
  DEFAULT_CLOUD_AUTH_METHOD,
  DEFAULT_CLOUD_PROVIDER,
  defaultModelFor,
  resolveProvider,
  type CloudAuthMethod,
} from "@/lib/cloudModels";
import { useNavigation } from "@/lib/router";
import { Caption, Code, Meta } from "@/ui/Text";

const STEP_TITLES = ["创建所有者", "选择模型模式", "数据目录与备份", "环境自检", "导入第一份资料"];

/** Render an environment check detail that the core may report as text, number or object. */
export function formatCheckDetail(check: {
  name: string;
  ok?: boolean;
  detail?: string | number | boolean | Record<string, unknown> | null;
  message?: string | null;
}): string {
  const fallback = check.message || `${check.name} 检查`;
  const detail = check.detail;
  if (detail === null || detail === undefined) return fallback;
  if (typeof detail === "string") return detail || fallback;
  if (typeof detail === "number" || typeof detail === "boolean") return String(detail);
  const free = detail.free_bytes;
  const required = detail.required_bytes;
  if (typeof free === "number" && typeof required === "number") {
    const toMb = (bytes: number) => `${(bytes / (1024 * 1024)).toFixed(0)} MB`;
    return `磁盘可用 ${toMb(free)}，至少需要 ${toMb(required)}`;
  }
  const parts = Object.entries(detail).map(([key, value]) => `${key}: ${String(value)}`);
  return parts.length > 0 ? parts.join(" · ") : fallback;
}

const CHECK_LABELS: Record<string, string> = {
  python: "Python 运行时",
  architecture: "系统架构",
  disk_space: "磁盘空间",
  data_dir_writable: "数据目录可写",
  read_write_probe: "读写探针",
  metadata_store: "元数据存储",
  local_key: "本地密钥",
};

const LEVEL_OPTIONS: { value: DataClass; label: string }[] = [
  { value: "L1", label: "L1 一般资料 · 公开材料、普通读书笔记" },
  { value: "L2", label: "L2 私人资料 · 私人笔记、项目记录、联系人信息" },
  { value: "L3", label: "L3 高敏资料 · 身份材料、财务明细、健康信息（仅本地）" },
];

const LEVEL_TITLES: Record<string, string> = { L1: "一般资料", L2: "私人资料", L3: "高敏资料" };

const inputClass =
  "h-control rounded-control border-[1.5px] border-line-field bg-layer-card px-3 text-body outline-none placeholder:text-foreground-hint focus:shadow-focus";

function Field({
  label,
  hint,
  children,
}: {
  label: string;
  hint?: string;
  children: React.ReactNode;
}) {
  return (
    <label className="grid gap-1.5">
      <span className="text-footnote font-medium">{label}</span>
      {children}
      {hint ? <Caption>{hint}</Caption> : null}
    </label>
  );
}

function DirectoryField({
  label,
  hint,
  value,
  placeholder,
  picking,
  onPick,
  onChange,
}: {
  label: string;
  hint?: string;
  value: string;
  placeholder?: string;
  picking: boolean;
  onPick: () => void;
  onChange: (value: string) => void;
}) {
  return (
    <div className="grid gap-1.5">
      <span className="text-footnote font-medium">{label}</span>
      <div className="flex items-center gap-2">
        <input
          className={`${inputClass} min-w-0 flex-1`}
          value={value}
          onChange={(event) => onChange(event.target.value)}
          placeholder={placeholder}
          aria-label={label}
        />
        <Button
          type="button"
          variant="outline"
          size="lg"
          disabled={picking}
          onClick={onPick}
        >
          <FolderOpen />
          {picking ? "选择中…" : "选择目录"}
        </Button>
      </div>
      {hint ? <Caption>{hint}</Caption> : null}
    </div>
  );
}

function Alert({ tone, children }: { tone: "error" | "notice"; children: React.ReactNode }) {
  return (
    <div
      role={tone === "error" ? "alert" : "status"}
      className={`rounded-container border p-3 text-footnote ${
        tone === "error"
          ? "border-danger-400 bg-layer-card text-foreground"
          : "border-line-hairline bg-fill-subtle text-foreground"
      }`}
    >
      {children}
    </div>
  );
}

function Brand() {
  return (
    <div className="flex items-center gap-2.5">
      <span className="inline-flex size-8 items-center justify-center rounded-[6px] bg-sticker-ink text-headline leading-none font-bold text-layer-frame">
        牍
      </span>
      <span className="grid leading-tight">
        <Text.Sans size="small" className="font-bold">
          牍枢
        </Text.Sans>
        <Meta>桌面端个人智能体 · 首次运行</Meta>
      </span>
    </div>
  );
}

export function OnboardingWorkspace({
  step,
  client,
}: {
  step?: string;
  client?: ClientProp;
}) {
  const { navigate } = useNavigation();
  const toast = useToast();
  const { api, connecting, reconnect } = useResolvedClient(client);
  const parsedStep = Number.parseInt(step ?? "1", 10);
  const [current, setCurrent] = useState(
    Number.isFinite(parsedStep) ? Math.min(5, Math.max(1, parsedStep)) : 1,
  );
  const [maxStep, setMaxStep] = useState(current);
  const [status, setStatus] = useState<OnboardingStatus | null | undefined>(undefined);
  const [session, setSession] = useState<SessionUser | null>(null);
  const [initResult, setInitResult] = useState<InitializeResult | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const [name, setName] = useState("");
  const [handle, setHandle] = useState("");
  const [password, setPassword] = useState("");
  const [modelMode, setModelMode] = useState<"local" | "cloud">("local");
  const [dataDir] = useState("由本地核心服务管理");
  const [backupDir, setBackupDir] = useState("");
  const [modelDir, setModelDir] = useState("");
  const [logDir, setLogDir] = useState("");
  const [picking, setPicking] = useState<"backup" | "model" | "log" | null>(null);
  const [cloudProvider, setCloudProvider] = useState(DEFAULT_CLOUD_PROVIDER);
  const [cloudCustomProvider, setCloudCustomProvider] = useState("");
  const [cloudModel, setCloudModel] = useState(defaultModelFor(DEFAULT_CLOUD_PROVIDER));
  const [cloudCustomModel, setCloudCustomModel] = useState("");
  const [cloudAuthMethod, setCloudAuthMethod] = useState<CloudAuthMethod>(DEFAULT_CLOUD_AUTH_METHOD);
  const [cloudApiKey, setCloudApiKey] = useState("");
  const [cloudLoginAccount, setCloudLoginAccount] = useState("");
  const [cloudLoginPassword, setCloudLoginPassword] = useState("");

  const [loginEmail, setLoginEmail] = useState("");
  const [loginPassword, setLoginPassword] = useState("");
  const [switchEmail, setSwitchEmail] = useState("");
  const [switchPassword, setSwitchPassword] = useState("");
  const [memberName, setMemberName] = useState("");
  const [memberEmail, setMemberEmail] = useState("");
  const [memberPassword, setMemberPassword] = useState("");

  const [projects, setProjects] = useState<ProjectSummary[]>([]);
  const [importDatasetId, setImportDatasetId] = useState("");
  const [newProjectName, setNewProjectName] = useState("我的第一个项目");
  const [importLevel, setImportLevel] = useState<DataClass>("L2");
  const [file, setFile] = useState<File | null>(null);
  const fileInputRef = useRef<HTMLInputElement>(null);

  const loadStatus = useCallback(
    async (active: DushuApiClient) => {
      try {
        const next = await active.getOnboardingStatus();
        setStatus(next);
        setLoadError(null);
        return next;
      } catch (err) {
        setLoadError(errorText(err));
        return null;
      }
    },
    [],
  );

  useEffect(() => {
    if (connecting) return;
    if (!api) {
      setStatus(null);
      setSession(null);
      setLoadError(null);
      return;
    }
    setSession(api.sessionUser);
    void loadStatus(api);
  }, [api, connecting, loadStatus]);

  const loadProjects = useCallback(async (active: DushuApiClient) => {
    try {
      const response = await active.listProjects();
      setProjects(response.projects);
      const allDatasets = response.projects.flatMap((project) => project.datasets);
      setImportDatasetId((current) =>
        allDatasets.some((dataset) => dataset.id === current)
          ? current
          : allDatasets[0]?.id ?? "",
      );
    } catch (err) {
      setError(errorText(err));
    }
  }, []);

  useEffect(() => {
    if (status?.initialized && api && current === 5 && projects.length === 0) {
      void loadProjects(api);
    }
  }, [status, api, current, projects.length, loadProjects]);

  async function run(action: () => Promise<void>) {
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      await action();
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  }

  const nameValid = name.trim().length > 0 && handle.trim().length > 0 && password.length >= 12;

  const chooseDirectory = async (
    kind: "backup" | "model" | "log",
    title: string,
    apply: (path: string) => void,
  ) => {
    if (!isDesktopShell()) {
      toast.info("请在桌面应用中选择目录", {
        description: "浏览器预览无法读取本机目录的绝对路径，可直接手动输入。",
      });
      return;
    }
    setPicking(kind);
    try {
      const picked = await pickDirectory(title);
      if (picked) apply(picked);
    } catch (err) {
      toast.error("无法打开目录选择窗口", { description: errorText(err) });
    } finally {
      setPicking(null);
    }
  };

  const goStep = (next: number) => {
    setError(null);
    setCurrent(next);
    setMaxStep((value) => Math.max(value, next));
  };

  const handleInitialize = () =>
    run(async () => {
      if (!api) return;
      const storageMode: StorageMode = modelMode === "local" ? "local" : "cloud_allowed";
      const selectedProvider =
        cloudProvider === CUSTOM_PROVIDER_ID ? cloudCustomProvider.trim() : cloudProvider;
      const selectedModel = cloudModel === CUSTOM_MODEL_ID ? cloudCustomModel.trim() : cloudModel;
      if (modelMode === "cloud" && !selectedProvider) {
        throw new Error("请填写自定义模型商名称");
      }
      if (modelMode === "cloud" && !selectedModel) {
        throw new Error("请选择模型或填写自定义模型 ID");
      }
      const result = await api.initialize({
        owner_email: handle.trim(),
        owner_password: password,
        display_name: name.trim(),
        storage_mode: storageMode,
        backup_dir: backupDir.trim() || undefined,
        model_dir: modelDir.trim() || undefined,
        log_dir: logDir.trim() || undefined,
        cloud_provider: modelMode === "cloud" ? selectedProvider : undefined,
        cloud_model: modelMode === "cloud" ? selectedModel : undefined,
        cloud_auth_method: modelMode === "cloud" ? cloudAuthMethod : undefined,
        cloud_api_key:
          modelMode === "cloud" && cloudAuthMethod === "api_key" && cloudApiKey.trim()
            ? cloudApiKey.trim()
            : undefined,
        cloud_login_account:
          modelMode === "cloud" && cloudAuthMethod === "login" && cloudLoginAccount.trim()
            ? cloudLoginAccount.trim()
            : undefined,
        cloud_login_password:
          modelMode === "cloud" && cloudAuthMethod === "login" && cloudLoginPassword
            ? cloudLoginPassword
            : undefined,
      });
      setInitResult(result);
      setStatus(result);
      try {
        const signedIn = await api.login(handle.trim(), password);
        setSession(signedIn.user);
      } catch {
        setSession(null);
      }
      goStep(4);
      toast.success("初始化完成", {
        description: result.storage_self_test.ok
          ? "存储自检通过；请继续查看自检结果。"
          : "初始化已完成，但存储自检未通过，请查看自检结果。",
      });
    });

  const handleLogin = () =>
    run(async () => {
      if (!api) return;
      const result = await api.login(loginEmail.trim(), loginPassword);
      setSession(result.user);
      setLoginPassword("");
      setNotice(`已登录：${result.user.display_name}`);
    });

  const handleLogout = () =>
    run(async () => {
      if (!api) return;
      const revoked = await api.logout();
      setSession(null);
      setNotice(revoked ? "已退出当前账号。" : "本地会话已清除。");
    });

  const handleSwitch = () =>
    run(async () => {
      if (!api) return;
      const result = await api.switchAccount(switchEmail.trim(), switchPassword);
      setSession(result.user);
      setSwitchEmail("");
      setSwitchPassword("");
      setNotice(`已切换账号：${result.user.display_name}。上一会话已撤销。`);
    });

  const handleCreateMember = () =>
    run(async () => {
      if (!api) return;
      const created = await api.createMember({
        email: memberEmail.trim(),
        password: memberPassword,
        display_name: memberName.trim(),
      });
      setMemberName("");
      setMemberEmail("");
      setMemberPassword("");
      setNotice(`已创建独立本机账号：${created.display_name}（${created.email}）`);
    });

  const handleCreateProjectForImport = () =>
    run(async () => {
      if (!api) return;
      const projectName = newProjectName.trim();
      if (!projectName) return;
      const project = await api.createProject(projectName);
      const dataset = await api.createDataset(project.id, `${projectName} · 资料`, true);
      await loadProjects(api);
      setImportDatasetId(dataset.id);
      toast.success(`已创建项目与数据集：${projectName}`);
    });

  const handleChooseFile = (event: ChangeEvent<HTMLInputElement>) => {
    const picked = event.target.files?.[0] ?? null;
    setFile(picked);
  };

  const handleFinishImport = () =>
    run(async () => {
      if (!api) return;
      if (file) {
        if (!importDatasetId) {
          setError("请先选择资料要导入的数据集，或创建一个新项目。");
          return;
        }
        const submission = await api.uploadDocument(importDatasetId, file, {
          dataClass: importLevel,
        });
        toast.success(
          submission.duplicate ? "资料未重复保存" : `已加入导入队列：${submission.document.title}`,
          {
            description: submission.duplicate
              ? "相同内容已存在于此数据集，已返回已有资料。"
              : "导入在后台继续；可随时在「项目与资料」查看进度。",
          },
        );
      }
      navigate("chat");
    });

  const brandHeader = (
    <header className="flex items-center justify-between gap-3 border-b border-line-hairline px-6 py-3">
      <Brand />
      {status?.initialized && session ? (
        <Button variant="ghost" size="compact" onClick={() => navigate("chat")}>
          进入工作台
          <ArrowRight />
        </Button>
      ) : (
        <Meta>本机空间 · 不需要联网注册</Meta>
      )}
    </header>
  );

  const frame = (body: React.ReactNode) => (
    <div className="flex min-h-screen flex-col bg-layer-sidebar">
      {brandHeader}
      <main className="mx-auto grid w-full max-w-[920px] flex-1 content-start gap-5 px-6 py-6">
        <h1 className="sr-only">首次运行</h1>
        {body}
      </main>
    </div>
  );

  if (connecting || (api && status === undefined && !loadError)) {
    return frame(
      <section className="grid gap-3 rounded-container border border-line-hairline bg-layer-card p-6">
        <span className="inline-flex items-center gap-2">
          <Loader2 className="size-4 animate-spin text-foreground-hint" aria-hidden />
          <Text.Sans size="small" className="font-bold">
            正在读取本机空间状态
          </Text.Sans>
        </span>
        <Caption>正在连接本地核心服务并读取初始化状态，请稍候。</Caption>
      </section>,
    );
  }

  if (!api) {
    return frame(
      <section className="grid gap-3 rounded-container border border-line-hairline bg-layer-card p-6">
        <Text.Sans size="body" render={<h2 />} className="text-headline font-bold text-foreground">核心服务未连接</Text.Sans>
        <Caption>
          尚未连接本地核心服务，无法读取空间初始化状态。请确认桌面应用已启动核心服务后重试。
        </Caption>
        {loadError ? <Alert tone="error">{loadError}</Alert> : null}
        <div>
          <Button variant="outline" loading={busy} onClick={() => void reconnect()}>
            <RefreshCw />
            重试连接本地核心服务
          </Button>
        </div>
      </section>,
    );
  }

  if (status === null) {
    return frame(
      <section className="grid gap-3 rounded-container border border-line-hairline bg-layer-card p-6">
        <Text.Sans size="body" render={<h2 />} className="text-headline font-bold text-foreground">未能读取本机空间状态</Text.Sans>
        {loadError ? <Alert tone="error">{loadError}</Alert> : null}
        <div>
          <Button variant="outline" loading={busy} onClick={() => void run(() => loadStatus(api).then(() => undefined))}>
            <RefreshCw />
            重新读取
          </Button>
        </div>
      </section>,
    );
  }

  const initialized = Boolean(status?.initialized);

  // 初始化成功后继续停留在五步向导里，让用户看到「环境自检」与「导入第一份资料」，
  // 而不是立刻切到已初始化账号页把后两步吞掉。
  if (initialized && !initResult) {
    return frame(
      <>
        <section className="grid gap-4 rounded-container border-[1.5px] border-sticker-ink bg-layer-canvas p-6 shadow-float">
          <div className="flex items-start gap-3">
            <span className="inline-flex size-10 shrink-0 items-center justify-center rounded-[8px] border-[1.5px] border-sticker-ink bg-fill-frame-medium">
              <UserRound className="size-5" aria-hidden />
            </span>
            <div className="grid gap-1">
              <Text.Sans size="body" render={<h2 />} className="text-headline font-bold text-foreground">{session ? "本机账号与切换" : "登录本机账号"}</Text.Sans>
              <Caption>
                {session
                  ? `空间所有者：${status?.owner_display_name ?? session.display_name}。同一设备上的账号彼此独立，切换账号会先退出当前会话。`
                  : "空间已初始化。请输入本机账号邮箱与密码；如需其他账号，请登录后使用「切换本机账号」。"}
              </Caption>
            </div>
          </div>

          {error ? <Alert tone="error">{error}</Alert> : null}
          {notice ? <Alert tone="notice">{notice}</Alert> : null}

          {!session ? (
            <form
              className="grid gap-3 border-t border-line-hairline pt-4"
              aria-label="登录本机账号"
              onSubmit={(event) => {
                event.preventDefault();
                void handleLogin();
              }}
            >
              <div className="grid gap-3 sm:grid-cols-2">
                <Field label="本机账号邮箱">
                  <input
                    className={inputClass}
                    type="email"
                    autoComplete="username"
                    value={loginEmail}
                    onChange={(event) => setLoginEmail(event.target.value)}
                    required
                  />
                </Field>
                <Field label="密码">
                  <input
                    className={inputClass}
                    type="password"
                    autoComplete="current-password"
                    value={loginPassword}
                    onChange={(event) => setLoginPassword(event.target.value)}
                    required
                  />
                </Field>
              </div>
              <div className="flex items-center justify-between gap-2">
                <Meta>登录后才能读取项目、任务与记忆。</Meta>
                <Button type="submit" variant="primary" loading={busy} loadingLabel="正在登录…" disabled={!loginEmail.trim() || !loginPassword}>
                  <LogIn />
                  登录
                </Button>
              </div>
            </form>
          ) : (
            <>
              <div className="flex flex-wrap items-center gap-2 rounded-container border border-line-hairline bg-layer-card p-3.5">
                <div className="grid min-w-0 flex-1 gap-0.5">
                  <span className="flex flex-wrap items-center gap-2">
                    <Text.Sans size="small" className="font-bold">
                      {session.display_name}
                    </Text.Sans>
                    <Badge appearance="soft" variant={session.is_owner ? "success" : "muted"}>
                      {session.is_owner ? "空间所有者" : "本机成员"}
                    </Badge>
                  </span>
                  <Meta>{session.email} · 本机账号</Meta>
                </div>
                <Button variant="outline" size="compact" onClick={() => navigate("privacy")}>
                  模型与隐私
                </Button>
                <Button variant="primary" size="compact" onClick={() => navigate("chat")}>
                  进入工作台
                  <ArrowRight />
                </Button>
                <Button variant="ghost" size="compact" loading={busy} onClick={() => void handleLogout()}>
                  退出当前账号
                </Button>
              </div>

              <form
                className="grid gap-3 border-t border-line-hairline pt-4"
                aria-label="切换本机账号"
                onSubmit={(event) => {
                  event.preventDefault();
                  void handleSwitch();
                }}
              >
                <div className="grid gap-0.5">
                  <Text.Sans size="small" className="font-bold">
                    切换本机账号
                  </Text.Sans>
                  <Caption>切换前会先撤销当前会话。新账号看不到上一账号的私有项目、缓存证据与消息命名空间。</Caption>
                </div>
                <div className="grid gap-3 sm:grid-cols-2">
                  <Field label="另一个本机账号的邮箱">
                    <input
                      className={inputClass}
                      type="email"
                      autoComplete="off"
                      value={switchEmail}
                      onChange={(event) => setSwitchEmail(event.target.value)}
                      required
                    />
                  </Field>
                  <Field label="该账号的密码">
                    <input
                      className={inputClass}
                      type="password"
                      autoComplete="off"
                      value={switchPassword}
                      onChange={(event) => setSwitchPassword(event.target.value)}
                      required
                    />
                  </Field>
                </div>
                <div>
                  <Button type="submit" variant="outline" loading={busy} loadingLabel="正在切换…" disabled={!switchEmail.trim() || !switchPassword}>
                    切换账号
                  </Button>
                </div>
              </form>

              {session.is_owner ? (
                <form
                  className="grid gap-3 border-t border-line-hairline pt-4"
                  aria-label="创建独立本机账号"
                  onSubmit={(event) => {
                    event.preventDefault();
                    void handleCreateMember();
                  }}
                >
                  <div className="grid gap-0.5">
                    <Text.Sans size="small" className="font-bold">
                      创建独立本机账号（仅所有者）
                    </Text.Sans>
                    <Caption>新账号默认没有任何项目访问权；加入后仍需在具体项目中逐项授权。</Caption>
                  </div>
                  <div className="grid gap-3 sm:grid-cols-3">
                    <Field label="显示名称">
                      <input
                        className={inputClass}
                        value={memberName}
                        onChange={(event) => setMemberName(event.target.value)}
                        required
                      />
                    </Field>
                    <Field label="邮箱">
                      <input
                        className={inputClass}
                        type="email"
                        value={memberEmail}
                        onChange={(event) => setMemberEmail(event.target.value)}
                        required
                      />
                    </Field>
                    <Field label="初始密码（至少 12 位）">
                      <input
                        className={inputClass}
                        type="password"
                        minLength={12}
                        value={memberPassword}
                        onChange={(event) => setMemberPassword(event.target.value)}
                        required
                      />
                    </Field>
                  </div>
                  <div>
                    <Button type="submit" variant="outline" loading={busy} loadingLabel="正在创建…" disabled={!memberName.trim() || !memberEmail.trim() || memberPassword.length < 12}>
                      创建本机账号
                    </Button>
                  </div>
                </form>
              ) : null}
            </>
          )}
        </section>
      </>,
    );
  }

  // Not initialized yet: the five-step first-run wizard drives the real initialization API.
  const report: InitializeResult | null = initResult;
  const canContinueFromChecks = Boolean(
    report && report.storage_self_test.ok && report.compatibility.ok,
  );
  const checks = report
    ? [
        {
          label: "存储自检",
          ok: report.storage_self_test.ok,
          detail: report.storage_self_test.message || "本地存储可读写，原件与索引目录已创建。",
        },
        {
          label: report.local_model_ready ? "本地模型自检通过" : "本地模型尚未就绪",
          ok: report.model_self_test.usable,
          detail:
            report.model_self_test.message ||
            (report.model_self_test.usable
              ? "本地模型组件可用，可进行离线问答。"
              : "未安装本地模型组件；资料管理、权限与备份等非 AI 功能仍可使用。"),
        },
        ...report.compatibility.checks.map((check) => ({
          label: CHECK_LABELS[check.name] ?? check.name,
          ok: check.ok,
          detail: formatCheckDetail(check),
        })),
      ]
    : [];

  const isCustomCloudProvider = cloudProvider === CUSTOM_PROVIDER_ID;
  const cloudProviderModels = isCustomCloudProvider ? [] : resolveProvider(cloudProvider).models;

  return (
    <div className="flex min-h-screen flex-col bg-layer-sidebar">
      {brandHeader}

      <main className="mx-auto grid w-full max-w-[920px] flex-1 content-start gap-5 px-6 py-6">
        <h1 className="sr-only">首次运行</h1>
        <nav className="rounded-container border border-line-hairline bg-layer-card px-4 py-3.5" aria-label="首次运行步骤">
          <div className="flex flex-wrap items-center gap-2">
            {STEP_TITLES.map((title, index) => {
              const value = index + 1;
              const done = value < current;
              const active = value === current;
              return (
                <button
                  key={title}
                  type="button"
                  disabled={value > maxStep}
                  aria-current={active ? "step" : undefined}
                  onClick={() => setCurrent(value)}
                  className={`inline-flex items-center gap-1.5 rounded-control border px-2.5 py-1 text-caption focus-visible:shadow-focus focus-visible:outline-none disabled:cursor-not-allowed disabled:opacity-50 ${
                    active
                      ? "border-sticker-ink bg-fill-medium font-bold"
                      : "border-line-hairline bg-layer-card"
                  }`}
                >
                  <span className="font-mono text-mono-meta">{done ? <Check className="size-3" /> : value}</span>
                  {title}
                </button>
              );
            })}
          </div>
        </nav>

        <section className="grid gap-5 rounded-container border-[1.5px] border-sticker-ink bg-layer-canvas p-6 shadow-float">
          {error ? <Alert tone="error">{error}</Alert> : null}
          {notice ? <Alert tone="notice">{notice}</Alert> : null}

          {current === 1 ? (
            <>
              <div className="flex items-start gap-3">
                <span className="inline-flex size-10 shrink-0 items-center justify-center rounded-[8px] border-[1.5px] border-sticker-ink bg-fill-frame-medium">
                  <UserRound className="size-5" aria-hidden />
                </span>
                <div className="grid gap-1">
                  <Text.Sans size="body" render={<h2 />} className="text-headline font-bold text-foreground">创建这台设备的所有者</Text.Sans>
                  <Caption>
                    所有者可以查看、更新、删除、分享与管理成员。这是本机账号，不需要联网注册，也不会把名称发送到任何服务器。
                  </Caption>
                </div>
              </div>
              <div className="grid gap-4 sm:grid-cols-2">
                <Field label="显示名称" hint="显示在任务、复核回执与活动记录里。">
                  <input
                    className={inputClass}
                    value={name}
                    onChange={(event) => setName(event.target.value)}
                    placeholder="例如 林知远"
                    autoComplete="name"
                  />
                </Field>
                <Field label="登录邮箱" hint="只在这台设备内识别身份。">
                  <input
                    className={inputClass}
                    type="email"
                    value={handle}
                    onChange={(event) => setHandle(event.target.value)}
                    placeholder="例如 lin@dushu.local"
                    autoComplete="username"
                  />
                </Field>
                <Field label="本机密码（至少 12 位）" hint="用于本机登录与敏感操作解锁；不会上传到任何服务器。">
                  <input
                    className={inputClass}
                    type="password"
                    value={password}
                    onChange={(event) => setPassword(event.target.value)}
                    placeholder="至少 12 位"
                    autoComplete="new-password"
                  />
                </Field>
              </div>
              <div className="flex items-start gap-2 rounded-container border border-line-hairline bg-fill-subtle p-3">
                <ShieldCheck className="mt-0.5 size-4 shrink-0 text-foreground-hint" aria-hidden />
                <Caption>
                  至少保留 1 位所有者；转让所有权或恢复备份前，都需要先通过本机系统凭据解锁。密码、私钥、令牌与恢复码永远不会被保存到牍枢里。
                </Caption>
              </div>
              <div className="flex items-center justify-between gap-3 border-t border-line-hairline pt-4">
                <Meta>
                  {nameValid ? "第 1 步，共 5 步" : "请填写显示名称、登录邮箱与至少 12 位密码"}
                </Meta>
                <Button variant="primary" disabled={!nameValid} onClick={() => goStep(2)}>
                  下一步：模型模式
                  <ArrowRight />
                </Button>
              </div>
            </>
          ) : null}

          {current === 2 ? (
            <>
              <div className="flex items-start gap-3">
                <span className="inline-flex size-10 shrink-0 items-center justify-center rounded-[8px] border-[1.5px] border-sticker-ink bg-fill-frame-medium">
                  <Sparkles className="size-5" aria-hidden />
                </span>
                <div className="grid gap-1">
                  <Text.Sans size="body" render={<h2 />} className="text-headline font-bold text-foreground">选择模型模式</Text.Sans>
                  <Caption>
                    本地隐私模式把资料留在本机，云端模型模式允许在按次授权后把最小必要片段发送到云端。即使本地模型尚未安装，资料管理、权限与备份等非 AI 功能仍可使用。
                  </Caption>
                </div>
              </div>
              <div className="grid gap-2 sm:grid-cols-2" role="radiogroup" aria-label="模型模式">
                {[
                  {
                    value: "local" as const,
                    label: "仅本地（推荐）",
                    icon: <HardDrive className="size-4" aria-hidden />,
                    description: "资料、索引与模型只留在本机；云端路由固定关闭，L1/L2/L3 都不出站。",
                  },
                  {
                    value: "cloud" as const,
                    label: "允许云端路由",
                    icon: <Cloud className="size-4" aria-hidden />,
                    description: "可随后在「模型与隐私」逐项授权 L1 云端使用；L2 每次调用都需授权，L3 永不离开本机。",
                  },
                ].map((item) => {
                  const active = modelMode === item.value;
                  return (
                    <button
                      key={item.value}
                      type="button"
                      // oxlint-disable-next-line jsx-a11y/prefer-tag-over-role -- 按钮承载整张选项卡，使用 ARIA radio 语义
                      role="radio"
                      aria-checked={active}
                      onClick={() => setModelMode(item.value)}
                      className={`flex items-start gap-3 rounded-container border-[1.5px] p-3.5 text-left transition-colors focus-visible:shadow-focus focus-visible:outline-none ${
                        active
                          ? "border-sticker-ink bg-fill-medium"
                          : "border-line-hairline bg-layer-card hover:bg-fill-subtle"
                      }`}
                    >
                      <span
                        className={`mt-0.5 inline-flex size-4 shrink-0 items-center justify-center rounded-full border-[1.5px] border-sticker-ink ${
                          active ? "bg-attention-400" : "bg-layer-card"
                        }`}
                        aria-hidden
                      >
                        {active ? <Check className="size-3" strokeWidth={3} /> : null}
                      </span>
                      <span className="grid gap-1">
                        <span className="flex flex-wrap items-center gap-2">
                          {item.icon}
                          <Text.Sans size="small" className="font-bold">
                            {item.label}
                          </Text.Sans>
                          {item.value === "local" ? (
                            <Badge appearance="soft" variant="information">
                              默认推荐
                            </Badge>
                          ) : null}
                        </span>
                        <Caption>{item.description}</Caption>
                      </span>
                    </button>
                  );
                })}
              </div>
              {modelMode === "cloud" ? (
                <div className="grid gap-3 rounded-container border border-line-hairline bg-layer-card p-3.5">
                  <div className="grid gap-1">
                    <Text.Sans size="small" className="font-bold">
                      云端模型商与模型
                    </Text.Sans>
                    <Caption>
                      选择云端路由默认使用的模型商、模型与认证方式；每次发送前仍需按次授权，只发送最小必要片段。登录信息或 API Key 只在本机加密保存，不会写入空间配置。
                    </Caption>
                  </div>
                  <div className="grid gap-3 sm:grid-cols-2">
                    <Field label="模型商">
                      <select
                        className={`${inputClass} w-full`}
                        value={cloudProvider}
                        onChange={(event) => {
                          const next = event.target.value;
                          setCloudProvider(next);
                          setCloudModel(next === CUSTOM_PROVIDER_ID ? CUSTOM_MODEL_ID : defaultModelFor(next));
                          setCloudCustomModel("");
                        }}
                        aria-label="云端模型商"
                      >
                        {CLOUD_PROVIDERS.map((provider) => (
                          <option key={provider.id} value={provider.id}>
                            {provider.label}
                          </option>
                        ))}
                      </select>
                    </Field>
                    <Field label="模型">
                      <select
                        className={`${inputClass} w-full`}
                        value={cloudModel}
                        onChange={(event) => setCloudModel(event.target.value)}
                        aria-label="云端模型"
                      >
                        {cloudProviderModels.map((item) => (
                          <option key={item.id} value={item.id}>
                            {item.label}
                          </option>
                        ))}
                        <option value={CUSTOM_MODEL_ID}>自定义模型 ID…</option>
                      </select>
                    </Field>
                    {isCustomCloudProvider ? (
                      <Field label="自定义模型商名称">
                        <input
                          className={`${inputClass} w-full`}
                          value={cloudCustomProvider}
                          onChange={(event) => setCloudCustomProvider(event.target.value)}
                          placeholder="例如：公司内部模型网关 / My Gateway"
                          aria-label="自定义模型商名称"
                        />
                      </Field>
                    ) : null}
                    {cloudModel === CUSTOM_MODEL_ID ? (
                      <Field label="自定义模型 ID">
                        <input
                          className={`${inputClass} w-full`}
                          value={cloudCustomModel}
                          onChange={(event) => setCloudCustomModel(event.target.value)}
                          placeholder="例如：my-org/my-model-v1"
                          aria-label="自定义模型 ID"
                        />
                      </Field>
                    ) : null}
                    <Field label="认证方式">
                      <select
                        className={`${inputClass} w-full`}
                        value={cloudAuthMethod}
                        onChange={(event) => setCloudAuthMethod(event.target.value as CloudAuthMethod)}
                        aria-label="云端认证方式"
                      >
                        {CLOUD_AUTH_METHODS.map((method) => (
                          <option key={method.id} value={method.id}>
                            {method.label}
                          </option>
                        ))}
                      </select>
                    </Field>
                    {cloudAuthMethod === "api_key" ? (
                      <Field label="API Key（可选）">
                        <input
                          className={`${inputClass} w-full`}
                          type="password"
                          autoComplete="off"
                          value={cloudApiKey}
                          onChange={(event) => setCloudApiKey(event.target.value)}
                          placeholder="留空可稍后在「模型与隐私」中配置"
                          aria-label="云端 API Key"
                        />
                      </Field>
                    ) : (
                      <>
                        <Field label="登录账号（可选）">
                          <input
                            className={`${inputClass} w-full`}
                            value={cloudLoginAccount}
                            onChange={(event) => setCloudLoginAccount(event.target.value)}
                            placeholder="邮箱、手机号或模型商账号"
                            aria-label="云端登录账号"
                          />
                        </Field>
                        <Field label="登录密码">
                          <input
                            className={`${inputClass} w-full`}
                            type="password"
                            autoComplete="off"
                            value={cloudLoginPassword}
                            onChange={(event) => setCloudLoginPassword(event.target.value)}
                            placeholder="与登录账号一起填写；仅加密保存在本机"
                            aria-label="云端登录密码"
                          />
                        </Field>
                      </>
                    )}
                  </div>
                </div>
              ) : null}
              <div className="flex items-start gap-2 rounded-container border border-line-hairline bg-fill-subtle p-3">
                <Cloud className="mt-0.5 size-4 shrink-0 text-foreground-hint" aria-hidden />
                <Caption>
                  基础安装包不内置大模型；本地模型组件由桌面端按需提供，是否就绪以本页自检结果为准。未就绪时不会假装完成 AI 核对。
                </Caption>
              </div>
              <div className="flex items-center justify-between gap-3 border-t border-line-hairline pt-4">
                <Button variant="ghost" onClick={() => setCurrent(1)}>
                  <ArrowLeft />
                  上一步
                </Button>
                <Button variant="primary" onClick={() => goStep(3)}>
                  下一步：数据目录
                  <ArrowRight />
                </Button>
              </div>
            </>
          ) : null}

          {current === 3 ? (
            <>
              <div className="flex items-start gap-3">
                <span className="inline-flex size-10 shrink-0 items-center justify-center rounded-[8px] border-[1.5px] border-sticker-ink bg-fill-frame-medium">
                  <HardDrive className="size-5" aria-hidden />
                </span>
                <div className="grid gap-1">
                  <Text.Sans size="body" render={<h2 />} className="text-headline font-bold text-foreground">数据目录与备份目录</Text.Sans>
                  <Caption>
                    资料原件、索引、记忆、任务与备份全部保存在本机。建议把备份放在与数据目录不同的磁盘，留空则使用本地核心服务的默认位置。
                  </Caption>
                </div>
              </div>
              <div className="grid gap-3">
                <div className="grid gap-2 rounded-container border border-line-hairline bg-layer-card p-3.5">
                  <div className="grid gap-1">
                    <span className="text-footnote font-bold">主数据目录</span>
                    <Code>{dataDir}</Code>
                  </div>
                  <Caption>唯一写者是本地核心服务；界面不直接读写这些文件。</Caption>
                </div>
                <div className="grid gap-2 rounded-container border border-line-hairline bg-layer-card p-3.5">
                  <DirectoryField
                    label="备份目录（可选）"
                    hint="只写入本机，不支持上传到云端或网络共享。留空使用默认位置。"
                    value={backupDir}
                    onChange={setBackupDir}
                    placeholder="例如 E:\DushuBackups"
                    picking={picking === "backup"}
                    onPick={() => void chooseDirectory("backup", "选择备份目录", setBackupDir)}
                  />
                </div>
                <div className="grid gap-3 sm:grid-cols-2">
                  <DirectoryField
                    label="模型目录（可选）"
                    hint="留空使用默认位置。"
                    value={modelDir}
                    onChange={setModelDir}
                    picking={picking === "model"}
                    onPick={() => void chooseDirectory("model", "选择模型目录", setModelDir)}
                  />
                  <DirectoryField
                    label="日志目录（可选）"
                    hint="日志默认不记录正文。"
                    value={logDir}
                    onChange={setLogDir}
                    picking={picking === "log"}
                    onPick={() => void chooseDirectory("log", "选择日志目录", setLogDir)}
                  />
                </div>
              </div>
              <div className="flex items-start gap-2 rounded-container border border-line-hairline bg-fill-subtle p-3">
                <Lock className="mt-0.5 size-4 shrink-0 text-foreground-hint" aria-hidden />
                <Caption>
                  应用不会请求管理员权限，也不会修改数据目录之外的文件。提交后会创建加密密钥并运行存储与模型自检。
                </Caption>
              </div>
              <div className="flex items-center justify-between gap-3 border-t border-line-hairline pt-4">
                <Button variant="ghost" onClick={() => setCurrent(2)}>
                  <ArrowLeft />
                  上一步
                </Button>
                <Button
                  variant="primary"
                  disabled={busy || !nameValid}
                  loading={busy}
                  loadingLabel="正在初始化并自检…"
                  onClick={() => void handleInitialize()}
                >
                  下一步：初始化并自检
                  <ArrowRight />
                </Button>
              </div>
            </>
          ) : null}

          {current === 4 ? (
            <>
              <div className="flex items-start gap-3">
                <span className="inline-flex size-10 shrink-0 items-center justify-center rounded-[8px] border-[1.5px] border-sticker-ink bg-fill-frame-medium">
                  <RefreshCw className="size-5" aria-hidden />
                </span>
                <div className="grid gap-1">
                  <Text.Sans size="body" render={<h2 />} className="text-headline font-bold text-foreground">环境自检</Text.Sans>
                  <Caption>
                    以下结果由本地核心服务在初始化时真实执行，不会修改你的任何文件。存储与兼容性检查通过后才能继续。
                  </Caption>
                </div>
              </div>
              {report ? (
                <>
                  <ul className="m-0 grid list-none gap-2 p-0">
                    {checks.map((check, index) => (
                      <li
                        key={`${check.label}-${index}`}
                        className="flex items-start gap-3 rounded-container border border-line-hairline bg-layer-card p-3"
                      >
                        {check.ok ? (
                          <CheckCircle2 className="mt-0.5 size-4 shrink-0 text-foreground-hint" aria-hidden />
                        ) : (
                          <XCircle className="mt-0.5 size-4 shrink-0 text-foreground-hint" aria-hidden />
                        )}
                        <div className="grid min-w-0 flex-1 gap-0.5">
                          <Text.Sans size="small" className="font-bold">
                            {check.label}
                          </Text.Sans>
                          <Meta>{check.detail}</Meta>
                        </div>
                        <Badge appearance="soft" variant={check.ok ? "success" : "warning"}>
                          {check.ok ? "通过" : "未通过"}
                        </Badge>
                      </li>
                    ))}
                  </ul>
                  {Object.keys(report.directories ?? {}).length > 0 ? (
                    <dl className="grid gap-1.5 text-footnote sm:grid-cols-2">
                      {Object.entries(report.directories).map(([key, value]) => (
                        <div key={key} className="grid gap-0.5 rounded-container border border-line-hairline bg-layer-card p-2.5">
                          <dt><Caption>{key}</Caption></dt>
                          <dd className="m-0 break-all font-mono text-mono-meta">{value}</dd>
                        </div>
                      ))}
                    </dl>
                  ) : null}
                </>
              ) : (
                <Alert tone="error">尚未初始化本机空间。请返回第 3 步提交设置，核心服务会在初始化时执行真实的存储、模型与兼容性自检。</Alert>
              )}
              <div className="flex items-center justify-between gap-3 border-t border-line-hairline pt-4">
                <Button variant="ghost" onClick={() => setCurrent(3)} disabled={Boolean(report)}>
                  <ArrowLeft />
                  上一步
                </Button>
                <Button variant="primary" disabled={!canContinueFromChecks} onClick={() => goStep(5)}>
                  下一步：导入资料
                  <ArrowRight />
                </Button>
              </div>
            </>
          ) : null}

          {current === 5 ? (
            <>
              <div className="flex items-start gap-3">
                <span className="inline-flex size-10 shrink-0 items-center justify-center rounded-[8px] border-[1.5px] border-sticker-ink bg-fill-frame-medium">
                  <Upload className="size-5" aria-hidden />
                </span>
                <div className="grid gap-1">
                  <Text.Sans size="body" render={<h2 />} className="text-headline font-bold text-foreground">导入第一份资料</Text.Sans>
                  <Caption>
                    导入后会自动建立私有索引，并逐条给出引用依据。也可以先跳过，进入后从「项目与资料」再导入。
                  </Caption>
                </div>
              </div>

              {projects.flatMap((project) => project.datasets).length > 0 ? (
                <div className="grid gap-3 sm:grid-cols-2">
                  <Field label="导入到项目数据集">
                    <select
                      value={importDatasetId}
                      onChange={(event) => setImportDatasetId(event.target.value)}
                      className={inputClass}
                    >
                      {projects.flatMap((project) =>
                        project.datasets.map((dataset) => (
                          <option key={dataset.id} value={dataset.id}>
                            {project.name} / {dataset.display_name}
                          </option>
                        )),
                      )}
                    </select>
                  </Field>
                  <Field label="数据级别">
                    <select
                      value={importLevel}
                      onChange={(event) => setImportLevel(event.target.value as DataClass)}
                      className={inputClass}
                    >
                      {LEVEL_OPTIONS.map((option) => (
                        <option key={option.value} value={option.value}>
                          {option.label}
                        </option>
                      ))}
                    </select>
                  </Field>
                </div>
              ) : (
                <div className="grid gap-2 rounded-container border border-line-hairline bg-layer-card p-3.5">
                  <Text.Sans size="small" className="font-bold">
                    还没有项目
                  </Text.Sans>
                  <Caption>创建第一个项目与私有数据集后即可导入资料；也可以直接跳过，稍后再建。</Caption>
                  <div className="flex flex-wrap items-end gap-2">
                    <label className="grid min-w-[220px] flex-1 gap-1.5">
                      <span className="text-footnote font-medium">项目名称</span>
                      <input
                        className={inputClass}
                        value={newProjectName}
                        onChange={(event) => setNewProjectName(event.target.value)}
                        placeholder="例如 我的第一个项目"
                      />
                    </label>
                    <Button
                      variant="outline"
                      loading={busy}
                      disabled={!newProjectName.trim()}
                      onClick={() => void handleCreateProjectForImport()}
                    >
                      创建项目
                    </Button>
                  </div>
                </div>
              )}

              <div className="flex items-start gap-2 rounded-control border border-line-hairline bg-fill-subtle p-3">
                <ShieldCheck className="mt-0.5 size-4 shrink-0 text-foreground-hint" aria-hidden />
                <Caption>
                  {importLevel === "L3"
                    ? "L3 高敏资料仅在本机处理并禁止任何云端路由；导入前会先检查是否包含密码、私钥、令牌或恢复码。"
                    : importLevel === "L2"
                      ? "L2 私人资料默认仅本地模型处理；如需云端处理必须按次授权，并只发送最小必要证据。"
                      : "L1 一般资料在本机处理；经你允许后可用于云端模型。"}
                </Caption>
              </div>

              <input
                ref={fileInputRef}
                type="file"
                className="hidden"
                aria-label="选择第一份资料"
                onChange={handleChooseFile}
              />
              {file ? (
                <div className="flex flex-wrap items-center gap-3 rounded-container border-[1.5px] border-sticker-ink bg-layer-card p-4">
                  <span className="inline-flex size-10 items-center justify-center rounded-[8px] bg-fill-subtle">
                    <FileText className="size-5 text-foreground-hint" aria-hidden />
                  </span>
                  <div className="grid min-w-0 flex-1 gap-0.5">
                    <Text.Sans size="small" className="font-bold">
                      {file.name}
                    </Text.Sans>
                    <Meta>
                      {importLevel} {LEVEL_TITLES[importLevel]} · {Math.max(1, Math.round(file.size / 1024))} KB
                    </Meta>
                  </div>
                  <Badge appearance="soft" variant="success">
                    已选择
                  </Badge>
                  <Button variant="ghost" size="compact" onClick={() => setFile(null)}>
                    移除
                  </Button>
                </div>
              ) : (
                <button
                  type="button"
                  onClick={() => fileInputRef.current?.click()}
                  className="grid place-items-center gap-2 rounded-container border-[1.5px] border-dashed border-line-field bg-fill-subtle px-6 py-10 text-center transition-colors hover:bg-fill-medium focus-visible:shadow-focus focus-visible:outline-none"
                >
                  <Upload className="size-6 text-foreground-hint" aria-hidden />
                  <Text.Sans size="body" className="font-bold">
                    把文件拖到这里，或点击选择文件
                  </Text.Sans>
                  <Caption>
                    支持 PDF、Word、表格与纯文本 · 导入前自动拒绝含密码、私钥、令牌或恢复码的文件
                  </Caption>
                </button>
              )}
              <div className="flex items-start gap-2 rounded-container border border-line-hairline bg-fill-subtle p-3">
                <ShieldCheck className="mt-0.5 size-4 shrink-0 text-foreground-hint" aria-hidden />
                <Caption>
                  原件不可变，任何修改都会另存为新版本并保留内容哈希。导入在后台队列继续，可在「项目与资料」查看进度。
                </Caption>
              </div>
              <div className="flex flex-wrap items-center justify-between gap-3 border-t border-line-hairline pt-4">
                <Button variant="ghost" onClick={() => setCurrent(4)}>
                  <ArrowLeft />
                  上一步
                </Button>
                <div className="flex flex-wrap items-center gap-2">
                  <Button variant="ghost" disabled={busy} onClick={() => navigate("chat")}>
                    先跳过，直接进入
                  </Button>
                  <Button
                    variant="primary"
                    disabled={busy || (Boolean(file) && !importDatasetId)}
                    loading={busy}
                    loadingLabel="正在导入…"
                    onClick={() => void handleFinishImport()}
                  >
                    {file ? "完成设置并导入" : "完成设置并进入牍枢"}
                    <ArrowRight />
                  </Button>
                </div>
              </div>
            </>
          ) : null}
        </section>

        <div className="flex flex-wrap items-center justify-between gap-2 px-1">
          <span className="inline-flex items-center gap-1.5">
            <ShieldCheck className="size-3.5 text-foreground-hint" aria-hidden />
            <Caption>所有内容只保存在这台设备上；设置过程不会联网，也不会上传任何资料。模型组件与文档解析组件按需单独下载。</Caption>
          </span>
          <Meta>牍枢 · 首次运行向导</Meta>
        </div>
      </main>
    </div>
  );
}