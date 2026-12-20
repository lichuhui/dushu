import { useCallback, useEffect, useState } from "react";
import type { ReactNode } from "react";
import {
  ArrowUpCircle,
  CheckCircle2,
  FolderOpen,
  HardDriveDownload,
  Info,
  Loader2,
  Lock,
  LogOut,
  RefreshCw,
  RotateCcw,
  Settings as SettingsIcon,
  ShieldCheck,
  Sparkles,
  Trash2,
} from "lucide-react";
import {
  Badge,
  Banner,
  BannerDescription,
  BannerTitle,
  Button,
  Panel,
  PanelBody,
  PanelHeader,
  PanelHeaderContent,
  PanelHeaderIcon,
  PanelHeading,
  PanelMeta,
  PanelScrollContent,
  PanelScrollViewport,
  PanelTitle,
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
  helperText,
  useToast,
} from "@botiverse/raft-ui";
import type {
  BackupScheduleStatus,
  DeletionReceipt,
  MemorySettings,
  PrivacySummary,
  RestoreReplayResult,
  UpdateConfigStatus,
  UpdateVerificationResult,
} from "@/lib/api";
import { isDesktopShell, pickDirectory, relocateDataDir } from "@/lib/desktop";
import { errorText, formatDateTime, useResolvedClient } from "@/lib/live";
import { useNavigation } from "@/lib/router";
import { Shell } from "@/shell/Shell";
import { SettingsSidebar } from "@/shell/Sidebars";
import { Caption, Meta } from "@/ui/Text";
import { FieldRow, SectionLabel, ToneBadge } from "@/ui/Page";

const inputClass =
  "h-control min-w-0 flex-1 rounded-control border-[1.5px] border-line-field bg-layer-card px-3 text-body outline-none placeholder:text-foreground-hint focus:shadow-focus disabled:opacity-60";

function SettingRow({
  title,
  description,
  control,
}: {
  title: string;
  description: string;
  control: ReactNode;
}) {
  return (
    <div className="flex items-center justify-between gap-4 rounded-container border border-line-hairline bg-layer-card px-4 py-3">
      <div className="grid min-w-0 gap-0.5">
        <Text.Sans size="small" className="font-bold">
          {title}
        </Text.Sans>
        <Caption>{description}</Caption>
      </div>
      <div className="shrink-0">{control}</div>
    </div>
  );
}

function SectionError({ message, onRetry }: { message: string; onRetry?: () => void }) {
  return (
    <div role="alert" className="flex flex-wrap items-center gap-2 rounded-container border border-danger-400 bg-layer-card p-3 text-footnote">
      <span className="min-w-0 flex-1">{message}</span>
      {onRetry ? (
        <Button variant="outline" size="compact" onClick={onRetry}>
          重试
        </Button>
      ) : null}
    </div>
  );
}

function DirectoryInputRow({
  label,
  value,
  onChange,
  onPick,
  picking,
  disabled = false,
  placeholder,
}: {
  label: string;
  value: string;
  onChange: (value: string) => void;
  onPick: () => void;
  picking: boolean;
  disabled?: boolean;
  placeholder?: string;
}) {
  return (
    <div className="flex flex-wrap items-center gap-2">
      <input
        className={inputClass}
        value={value}
        onChange={(event) => onChange(event.target.value)}
        placeholder={placeholder}
        aria-label={label}
        disabled={disabled}
      />
      <Button
        type="button"
        variant="outline"
        size="lg"
        disabled={disabled || picking}
        onClick={onPick}
      >
        <FolderOpen />
        {picking ? "选择中…" : "选择目录"}
      </Button>
    </div>
  );
}

function GeneralSection() {
  const { api, connecting, reconnect } = useResolvedClient();
  const { navigate } = useNavigation();
  const toast = useToast();
  const [settings, setSettings] = useState<MemorySettings | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [density, setDensity] = useState("comfortable");

  const load = useCallback(async () => {
    if (!api) return;
    setError(null);
    try {
      setSettings(await api.getMemorySettings());
    } catch (err) {
      setError(errorText(err));
    }
  }, [api]);

  useEffect(() => {
    if (!api) return;
    void load();
  }, [api, load]);

  const toggleConsent = async (checked: boolean) => {
    if (!api) return;
    setBusy(true);
    setError(null);
    try {
      const next = await api.setLearningConsent(checked);
      setSettings(next);
      toast.success(checked ? "已开启会话学习授权" : "已关闭会话学习授权", {
        description: checked
          ? "只有经你确认的会话内容才会进入学习队列，写入前仍需预览确认。"
          : "关闭后不再产生新的学习任务；已写入的长期记忆仍可在记忆页管理。",
      });
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  };

  const logout = async () => {
    if (!api) return;
    setBusy(true);
    try {
      await api.logout();
      toast.success("已退出当前账号");
      navigate("onboarding", { replace: true });
    } catch (err) {
      toast.error("退出未完成", { description: errorText(err) });
    } finally {
      setBusy(false);
    }
  };

  const user = api?.sessionUser ?? null;

  return (
    <div className="grid gap-5">
      {error ? <SectionError message={error} onRetry={() => void load()} /> : null}

      <section className="grid gap-2">
        <SectionLabel>当前账号</SectionLabel>
        {connecting && !user ? (
          <div className="flex items-center gap-2 rounded-container border border-line-hairline bg-layer-card px-4 py-6">
            <Loader2 className="size-4 animate-spin" aria-hidden />
            <Caption>正在读取本机账号…</Caption>
          </div>
        ) : !api ? (
          <div className="flex flex-wrap items-center justify-between gap-2 rounded-container border border-line-hairline bg-layer-card px-4 py-4">
            <Caption>尚未连接本地核心服务，无法读取当前账号。</Caption>
            <Button variant="outline" size="compact" onClick={() => void reconnect()}>
              <RefreshCw />
              重试连接
            </Button>
          </div>
        ) : (
          <div className="flex flex-wrap items-center justify-between gap-3 rounded-container border border-line-hairline bg-layer-card p-4">
            <div className="grid gap-1">
              <div className="flex flex-wrap items-center gap-2">
                <Text.Sans size="body" className="font-bold">
                  {user?.display_name || user?.email || "当前账号"}
                </Text.Sans>
                <ToneBadge tone={user?.is_owner ? "accent" : "information"}>
                  {user?.is_owner ? "所有者" : "成员"}
                </ToneBadge>
              </div>
              <Meta>{user?.email ?? "会话信息由本地核心服务提供"}</Meta>
              <Caption>同一时间只保持一个本机账号的活跃会话；切换账号会关闭当前会话。</Caption>
            </div>
            <div className="flex flex-wrap gap-2">
              <Button variant="outline" onClick={() => navigate("onboarding")}>
                切换账号
              </Button>
              <Button variant="ghost" disabled={busy} onClick={() => void logout()}>
                <LogOut />
                退出登录
              </Button>
            </div>
          </div>
        )}
      </section>

      <section className="grid gap-2">
        <SectionLabel>学习与记忆</SectionLabel>
        <SettingRow
          title="允许从会话中学习"
          description="开启后，只有经你确认的会话内容才会进入学习队列；写入长期记忆前必须预览确认，不会自动保存。"
          control={
            <Switch
              checked={Boolean(settings?.learning_consent)}
              disabled={!api || busy || !settings}
              onCheckedChange={(checked) => void toggleConsent(checked)}
              aria-label="允许从会话中学习"
            />
          }
        />
        {settings ? (
          <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
            <Meta>
              授权版本 v{settings.consent_version} · 更新于 {formatDateTime(settings.updated_at)}
            </Meta>
            {settings.modes && settings.modes.length > 0 ? (
              <Meta>标准会话保留 {settings.standard_ttl_hours ?? "—"} 小时</Meta>
            ) : null}
          </div>
        ) : null}
      </section>

      <section className="grid gap-2">
        <SectionLabel>外观与语言</SectionLabel>
        <div className="flex flex-wrap items-center justify-between gap-3 rounded-container border border-line-hairline bg-layer-card px-4 py-3">
          <div className="grid gap-0.5">
            <Text.Sans size="small" className="font-bold">
              界面密度
            </Text.Sans>
            <Caption>舒适模式留出更多呼吸空间；紧凑模式适合小屏幕同时看列表与详情。</Caption>
          </div>
          <SegmentedControl aria-label="界面密度" value={density} onValueChange={setDensity}>
            <SegmentedControlItem value="comfortable">
              <SegmentedControlLabel>舒适</SegmentedControlLabel>
            </SegmentedControlItem>
            <SegmentedControlItem value="compact">
              <SegmentedControlLabel>紧凑</SegmentedControlLabel>
            </SegmentedControlItem>
          </SegmentedControl>
        </div>
        <dl className="m-0 grid gap-2 rounded-container border border-line-hairline bg-layer-card p-4">
          <FieldRow label="界面语言">简体中文（P0 仅提供简体中文）</FieldRow>
          <FieldRow label="主题">浅色（可在左下角切换浅色 / 深色 / 跟随系统）</FieldRow>
          <FieldRow label="键盘操作">核心流程可全键盘完成 · Esc 关闭弹层</FieldRow>
        </dl>
      </section>
    </div>
  );
}

function StorageSection() {
  const { api } = useResolvedClient();
  const { navigate } = useNavigation();
  const toast = useToast();
  const [summary, setSummary] = useState<PrivacySummary | null>(null);
  const [receipts, setReceipts] = useState<DeletionReceipt[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState<"cleanup" | "replay" | "data" | null>(null);
  const [replay, setReplay] = useState<RestoreReplayResult | null>(null);
  const [dataDirDraft, setDataDirDraft] = useState("");
  const [picking, setPicking] = useState<"data" | "backup" | null>(null);
  const [confirmDataMove, setConfirmDataMove] = useState(false);
  const isOwner = Boolean(api?.sessionUser?.is_owner);

  const load = useCallback(async () => {
    if (!api) return;
    setError(null);
    try {
      const [nextSummary, nextReceipts] = await Promise.all([
        api.getPrivacySummary(),
        api.listDeletionReceipts(),
      ]);
      setSummary(nextSummary);
      setReceipts(nextReceipts.receipts);
      setDataDirDraft(nextSummary.data_dir);
    } catch (err) {
      setError(errorText(err));
    }
  }, [api]);

  useEffect(() => {
    if (!api) return;
    void load();
  }, [api, load]);

  const chooseDataDirectory = async () => {
    if (!isDesktopShell()) {
      toast.info("请在桌面应用中选择目录", {
        description: "浏览器预览无法读取本机目录的绝对路径，可直接手动输入。",
      });
      return;
    }
    setPicking("data");
    try {
      const picked = await pickDirectory("选择新的数据目录");
      if (picked) {
        setDataDirDraft(picked);
        setConfirmDataMove(false);
      }
    } catch (err) {
      toast.error("无法打开目录选择窗口", { description: errorText(err) });
    } finally {
      setPicking(null);
    }
  };

  const relocateDataDirectory = async () => {
    if (!api) return;
    const target = dataDirDraft.trim();
    if (!target) {
      toast.error("请选择新的数据目录");
      return;
    }
    if (!isDesktopShell()) {
      toast.info("请在桌面应用内迁移数据目录", {
        description: "需要桌面外壳停止本地核心服务、移动数据并自动重启。",
      });
      return;
    }
    setBusy("data");
    setError(null);
    try {
      const moved = await relocateDataDir(target);
      setConfirmDataMove(false);
      toast.success("数据目录已迁移", {
        description: `已迁移到 ${moved ?? target}，本地核心服务正在重启…`,
      });
      window.setTimeout(() => window.location.reload(), 1000);
    } catch (err) {
      setError(errorText(err));
      setBusy(null);
    }
  };

  const dataDirChanged = Boolean(summary && dataDirDraft.trim() && dataDirDraft.trim() !== summary.data_dir);

  const cleanup = async () => {
    if (!api) return;
    setBusy("cleanup");
    setError(null);
    try {
      const result = await api.cleanupMemory();
      toast.success("已清理过期临时记忆", {
        description: `过期会话 ${result.expired_sessions} 个 · 清理消息 ${result.purged_messages} 条。`,
      });
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(null);
    }
  };

  const replayLedger = async () => {
    if (!api) return;
    setBusy("replay");
    setError(null);
    try {
      const result = await api.replayDeletionLedger();
      setReplay(result);
      toast.success("已重放删除台账", {
        description: `重放 ${result.replayed_receipts} 条回执 · 清除 ${result.removed_documents} 份资料 · 成员访问${result.members_access_ready ? "已恢复" : "未恢复"}。`,
      });
      await load();
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(null);
    }
  };

  const pendingReceipts = receipts.filter((item) => !item.physical_erasure_complete).length;

  return (
    <div className="grid gap-5">
      {error ? <SectionError message={error} onRetry={() => void load()} /> : null}

      <section className="grid gap-2">
        <SectionLabel>数据目录</SectionLabel>
        <div className="grid gap-3 rounded-container border border-line-hairline bg-layer-card p-4">
          <div className="grid gap-2">
            <Meta>主数据目录（唯一写者：本地核心服务）</Meta>
            {summary ? (
              <DirectoryInputRow
                label="主数据目录"
                value={dataDirDraft}
                onChange={(value) => {
                  setDataDirDraft(value);
                  setConfirmDataMove(false);
                }}
                onPick={() => void chooseDataDirectory()}
                picking={picking === "data"}
                disabled={!api || busy !== null || !isOwner}
                placeholder="选择存放资料原件、索引与数据库的目录"
              />
            ) : (
              <Text.Sans size="small" className="font-mono">
                尚未读取
              </Text.Sans>
            )}
            <Caption>
              包含项目资料原件、索引、记忆、任务与备份；界面从不直接读写这些文件。修改后会先把全部数据迁移到新目录，再自动重启本地核心服务；新目录需为空或尚不存在。
            </Caption>
            {!isOwner && api ? <Meta>只有空间所有者可以修改数据目录。</Meta> : null}
            {confirmDataMove ? (
              <div className="grid gap-2 rounded-container border border-line-hairline bg-fill-subtle p-3">
                <Text.Sans size="small" className="font-bold">
                  确认迁移到新目录？
                </Text.Sans>
                <Caption>
                  将把当前数据目录中的全部内容迁移到 <span className="break-all font-mono">{dataDirDraft.trim()}</span>，完成后自动重启本地核心服务。
                </Caption>
                <div className="flex flex-wrap gap-2">
                  <Button disabled={busy !== null} onClick={() => void relocateDataDirectory()}>
                    {busy === "data" ? <Loader2 className="animate-spin" /> : <HardDriveDownload />}
                    确认迁移并重启
                  </Button>
                  <Button variant="outline" disabled={busy !== null} onClick={() => setConfirmDataMove(false)}>
                    取消
                  </Button>
                </div>
              </div>
            ) : (
              <div className="flex flex-wrap items-center gap-2">
                <Button
                  variant="outline"
                  size="compact"
                  disabled={!api || busy !== null || !isOwner || !dataDirChanged}
                  onClick={() => setConfirmDataMove(true)}
                >
                  <HardDriveDownload />
                  迁移数据目录
                </Button>
                <Meta>迁移前会停止本地核心服务，迁移完成后自动重启。</Meta>
              </div>
            )}
          </div>
          <dl className="m-0 grid gap-2 border-t border-line-hairline pt-3">
            <FieldRow label="备份目录">{summary?.backup_dir || "未设置"}</FieldRow>
            <FieldRow label="模型目录">{summary?.model_dir || "未设置"}</FieldRow>
            <FieldRow label="日志目录">{summary?.log_dir || "未设置"}</FieldRow>
            <FieldRow label="存储模式">
              {summary
                ? summary.storage_mode === "local"
                  ? "仅本地（云路由关闭）"
                  : `允许云端路由 · 云端路由${summary.cloud_route_enabled ? "已启用" : "已关闭"}`
                : "尚未读取"}
            </FieldRow>
          </dl>
          <div className="flex flex-wrap items-center gap-2">
            <Button variant="outline" size="compact" onClick={() => void load()} disabled={!api}>
              <RefreshCw />
              刷新
            </Button>
            <Button variant="ghost" size="compact" onClick={() => navigate("privacy")}>
              <Lock />
              在模型与隐私中修改出站设置
            </Button>
          </div>
          <div className="flex items-start gap-2 rounded-control bg-fill-subtle p-3">
            <ShieldCheck className="mt-0.5 size-4 shrink-0 text-foreground-hint" aria-hidden />
            <Caption>同一数据目录只允许一个核心服务进程写入。备份目录建议放在另一块磁盘。</Caption>
          </div>
        </div>
      </section>

      <section className="grid gap-2">
        <SectionLabel>清理与维护</SectionLabel>
        <SettingRow
          title="清理过期临时记忆"
          description="结束已过期会话并清除其临时消息；长期记忆、资料与任务不受影响。"
          control={
            <Button variant="outline" size="compact" disabled={!api || busy !== null} onClick={() => void cleanup()}>
              {busy === "cleanup" ? <Loader2 className="animate-spin" /> : <Trash2 />}
              清理
            </Button>
          }
        />
        <SettingRow
          title="重放删除台账"
          description={`当前共有 ${receipts.length} 条删除回执${pendingReceipts ? `，其中 ${pendingReceipts} 条尚未完成物理擦除` : ""}。重放会清除已删除内容的残留并重新校验成员访问。`}
          control={
            <Button variant="outline" size="compact" disabled={!api || busy !== null} onClick={() => void replayLedger()}>
              {busy === "replay" ? <Loader2 className="animate-spin" /> : <RotateCcw />}
              重放台账
            </Button>
          }
        />
        {replay ? (
          <div className="grid gap-1.5 rounded-container border border-line-hairline bg-layer-card p-4">
            <Text.Sans size="small" className="font-bold">
              上次重放结果
            </Text.Sans>
            <Meta>
              重放回执 {replay.replayed_receipts} · 清除资料 {replay.removed_documents} · 版本 {replay.removed_versions} · 切片{" "}
              {replay.removed_chunks} · 文件 {replay.removed_files} · 记忆 {replay.removed_memory_entries} · 撤销会话{" "}
              {replay.revoked_sessions}
            </Meta>
            <Caption>
              失效数据集 {replay.invalidated_datasets} · 失效用户 {replay.invalidated_users} · 成员访问{" "}
              {replay.members_access_ready ? "已恢复" : "仍在等待重放完成"}
            </Caption>
          </div>
        ) : null}
      </section>
    </div>
  );
}

function BackupScheduleSection() {
  const { api } = useResolvedClient();
  const toast = useToast();
  const [schedule, setSchedule] = useState<BackupScheduleStatus | null>(null);
  const [busy, setBusy] = useState(false);
  const isOwner = Boolean(api?.sessionUser?.is_owner);

  const load = useCallback(async () => {
    if (!api) return;
    try {
      setSchedule(await api.getBackupSchedule());
    } catch (err) {
      toast.error("无法读取自动备份状态", { description: errorText(err) });
    }
  }, [api, toast]);

  useEffect(() => {
    if (!api) return;
    void load();
  }, [api, load]);

  const toggle = async (enabled: boolean) => {
    if (!api) return;
    setBusy(true);
    try {
      setSchedule(await api.updateBackupSchedule({ enabled }));
      toast.success(enabled ? "已开启自动备份调度" : "已关闭自动备份调度");
    } catch (err) {
      toast.error("无法更新自动备份调度", { description: errorText(err) });
    } finally {
      setBusy(false);
    }
  };

  const runNow = async () => {
    if (!api) return;
    setBusy(true);
    try {
      const result = await api.runBackupSchedule();
      if (result.skipped) {
        toast.info("本次未创建新备份", { description: String(result.reason ?? "") });
      } else {
        toast.success("已创建计划备份", { description: `类型：${String(result.kind ?? "")}` });
      }
      await load();
    } catch (err) {
      toast.error("执行计划备份失败", { description: errorText(err) });
    } finally {
      setBusy(false);
    }
  };

  return (
    <section className="grid gap-2">
      <SectionLabel>自动备份调度</SectionLabel>
      {schedule?.alert ? (
        <Banner status="warning">
          <Info aria-hidden />
          <BannerTitle>最近一次备份失败</BannerTitle>
          <BannerDescription>
            {helperText(schedule.alert, { why: "consequence", about: "backup" })}
          </BannerDescription>
        </Banner>
      ) : null}
      <SettingRow
        title="每日 / 每周自动备份"
        description={
          schedule
            ? `每日 ${schedule.daily_time_utc} UTC；每周第 ${schedule.weekly_day} 天；最近日备份：${
                schedule.latest_daily?.created_at ? formatDateTime(schedule.latest_daily.created_at) : "暂无"
              }`
            : "正在读取调度状态"
        }
        control={
          <Switch
            checked={Boolean(schedule?.enabled)}
            disabled={!api || !isOwner || busy || !schedule}
            onCheckedChange={(checked) => void toggle(checked)}
            aria-label="开启自动备份调度"
          />
        }
      />
      <div className="flex flex-wrap items-center gap-2">
        <Button variant="outline" disabled={!api || !isOwner || busy || !schedule?.enabled} onClick={() => void runNow()}>
          <HardDriveDownload />
          立即执行计划备份
        </Button>
        <Button variant="outline" disabled={!api || busy} onClick={() => void load()}>
          <RefreshCw />
          刷新状态
        </Button>
        {schedule?.maintenance?.active ? <ToneBadge tone="warning">维护窗口进行中</ToneBadge> : null}
      </div>
    </section>
  );
}

function UpdateSection() {
  const { api } = useResolvedClient();
  const toast = useToast();
  const [config, setConfig] = useState<UpdateConfigStatus | null>(null);
  const [bundleDir, setBundleDir] = useState("");
  const [activeAppDir, setActiveAppDir] = useState("");
  const [verified, setVerified] = useState<UpdateVerificationResult | null>(null);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState<string | null>(null);
  const isOwner = Boolean(api?.sessionUser?.is_owner);

  useEffect(() => {
    if (!api) return;
    api
      .getUpdateConfig()
      .then(setConfig)
      .catch(() => setConfig(null));
  }, [api]);

  const choose = async (setter: (value: string) => void, title: string) => {
    if (!isDesktopShell()) {
      toast.info("请在桌面应用中选择目录", { description: "浏览器预览可直接手动输入本机绝对路径。" });
      return;
    }
    try {
      const picked = await pickDirectory(title);
      if (picked) {
        setter(picked);
        setVerified(null);
      }
    } catch (err) {
      toast.error("无法打开目录选择窗口", { description: errorText(err) });
    }
  };

  const verify = async () => {
    if (!api) return;
    setBusy(true);
    setMessage(null);
    try {
      const result = await api.verifyUpdate(bundleDir.trim());
      setVerified(result);
      setMessage(`签名与版本锁校验通过：${result.version}（${result.release_id}）`);
      toast.success("更新包校验通过");
    } catch (err) {
      setVerified(null);
      setMessage(errorText(err));
      toast.error("更新包校验失败，未做任何安装", { description: errorText(err) });
    } finally {
      setBusy(false);
    }
  };

  const apply = async () => {
    if (!api || !verified) return;
    setBusy(true);
    setMessage(null);
    try {
      const result = await api.applyUpdate(bundleDir.trim(), activeAppDir.trim());
      setMessage(`已更新到 ${result.version}；升级前备份：${result.backup_id}`);
      toast.success("更新已安装");
    } catch (err) {
      setMessage(errorText(err));
      toast.error("更新失败", { description: "如已进入迁移阶段，系统会自动回滚到上一版本与升级前备份。" });
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="grid gap-5">
      <section className="grid gap-2">
        <SectionLabel>当前版本</SectionLabel>
        <div className="flex flex-wrap items-start justify-between gap-3 rounded-container border border-line-hairline bg-layer-card p-4">
          <div className="flex items-start gap-3">
            <span className="inline-flex size-11 items-center justify-center rounded-[8px] border-[1.5px] border-sticker-ink bg-fill-frame-medium text-headline font-bold">
              牍
            </span>
            <div className="grid gap-0.5">
              <Text.Sans size="large" className="font-bold">
                牍枢
              </Text.Sans>
              <Meta>P0 预览版 · Windows 11 x64 · 本地优先</Meta>
              <div className="mt-1 flex flex-wrap gap-1.5">
                <ToneBadge tone="success">当前已安装版本</ToneBadge>
                <Badge appearance="outline" variant="muted">
                  P0 预览版
                </Badge>
              </div>
            </div>
          </div>
          <Button
            variant="outline"
            onClick={() =>
              toast.info("不内置在线检查更新", {
                description: "可选择本机离线更新包，校验签名与版本锁后安装；校验失败不会覆盖当前版本。",
              })
            }
          >
            <RefreshCw />
            更新说明
          </Button>
        </div>
      </section>

      <Banner status="info">
        <Info aria-hidden />
        <BannerTitle>更新过程会保护你的数据</BannerTitle>
        <BannerDescription>
          {helperText("每个安装包都需要通过离线签名校验；数据迁移前自动创建完整备份；迁移失败会回滚到上一版本与备份，不会留下半迁移状态。", {
            why: "recovery",
            about: "update",
          })}
        </BannerDescription>
      </Banner>

      <section className="grid gap-2">
        <SectionLabel>离线更新包</SectionLabel>
        <div className="grid gap-3 rounded-container border border-line-hairline bg-layer-card p-4">
          <Caption>
            {config
              ? config.signature_configured && config.pins_configured
                ? `已配置离线更新公钥与版本锁（${Object.entries(config.pinned_versions ?? {})
                    .map(([key, value]) => `${key}=${value}`)
                    .join("，")}）`
                : "未配置更新公钥或版本锁；为避免安装未经验证的更新，安装入口保持禁用。"
              : "正在读取更新配置"}
          </Caption>
          <div className="flex flex-wrap items-center gap-2">
            <input
              className={inputClass}
              placeholder="更新包目录（包含 manifest.json 与签名）"
              value={bundleDir}
              onChange={(event) => {
                setBundleDir(event.target.value);
                setVerified(null);
              }}
              aria-label="更新包目录"
            />
            <Button variant="outline" onClick={() => void choose(setBundleDir, "选择更新包目录")}>
              <FolderOpen />
              选择目录
            </Button>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <input
              className={inputClass}
              placeholder="当前应用目录（用于失败时恢复上一版本）"
              value={activeAppDir}
              onChange={(event) => setActiveAppDir(event.target.value)}
              aria-label="当前应用目录"
            />
            <Button variant="outline" onClick={() => void choose(setActiveAppDir, "选择当前应用目录")}>
              <FolderOpen />
              选择目录
            </Button>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <Button
              variant="outline"
              disabled={!api || !isOwner || busy || !bundleDir.trim() || !config?.signature_configured}
              onClick={() => void verify()}
            >
              {busy ? <Loader2 className="animate-spin" /> : <ShieldCheck />}
              验证更新包
            </Button>
            <Button
              variant="primary"
              disabled={
                !api ||
                !isOwner ||
                busy ||
                !verified ||
                !activeAppDir.trim() ||
                !config?.signature_configured ||
                !config?.pins_configured
              }
              onClick={() => void apply()}
            >
              <ArrowUpCircle />
              安装已验证更新
            </Button>
          </div>
          {message ? <Caption>{message}</Caption> : null}
        </div>
      </section>

      <section className="grid gap-2">
        <SectionLabel>版本约束</SectionLabel>
        <dl className="m-0 grid gap-2 rounded-container border border-line-hairline bg-layer-card p-4">
          <FieldRow label="更新方式">使用新版安装包覆盖安装；应用内不发起出站请求检查更新</FieldRow>
          <FieldRow label="数据兼容">升级前自动备份；数据库迁移失败会自动回滚</FieldRow>
          <FieldRow label="模型文件">不随安装包内置，按需独立下载并做哈希校验</FieldRow>
        </dl>
      </section>
    </div>
  );
}

function BackupSection() {
  const { api } = useResolvedClient();
  const { navigate } = useNavigation();
  const toast = useToast();
  const [summary, setSummary] = useState<PrivacySummary | null>(null);
  const [receipts, setReceipts] = useState<DeletionReceipt[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [savingBackup, setSavingBackup] = useState(false);
  const [backupDirDraft, setBackupDirDraft] = useState("");
  const [pickingBackup, setPickingBackup] = useState(false);
  const isOwner = Boolean(api?.sessionUser?.is_owner);

  const load = useCallback(async () => {
    if (!api) return;
    setError(null);
    try {
      const [nextSummary, nextReceipts] = await Promise.all([
        api.getPrivacySummary(),
        api.listDeletionReceipts(),
      ]);
      setSummary(nextSummary);
      setReceipts(nextReceipts.receipts);
      setBackupDirDraft(nextSummary.backup_dir);
    } catch (err) {
      setError(errorText(err));
    }
  }, [api]);

  useEffect(() => {
    if (!api) return;
    void load();
  }, [api, load]);

  const chooseBackupDirectory = async () => {
    if (!isDesktopShell()) {
      toast.info("请在桌面应用中选择目录", {
        description: "浏览器预览无法读取本机目录的绝对路径，可直接手动输入。",
      });
      return;
    }
    setPickingBackup(true);
    try {
      const picked = await pickDirectory("选择本机备份目录");
      if (picked) setBackupDirDraft(picked);
    } catch (err) {
      toast.error("无法打开目录选择窗口", { description: errorText(err) });
    } finally {
      setPickingBackup(false);
    }
  };

  const saveBackupDirectory = async () => {
    if (!api) return;
    const target = backupDirDraft.trim();
    if (!target) {
      toast.error("请填写备份目录");
      return;
    }
    setSavingBackup(true);
    setError(null);
    try {
      const next = await api.setBackupDir(target);
      setSummary(next);
      setBackupDirDraft(next.backup_dir);
      toast.success("本机备份目录已更新", { description: next.backup_dir });
    } catch (err) {
      setError(errorText(err));
    } finally {
      setSavingBackup(false);
    }
  };

  const backupDirChanged = Boolean(summary && backupDirDraft.trim() && backupDirDraft.trim() !== summary.backup_dir);

  const replayLedger = async () => {
    if (!api) return;
    setBusy(true);
    try {
      const result = await api.replayDeletionLedger();
      toast.success("删除台账已重放", {
        description: `重放 ${result.replayed_receipts} 条回执 · 成员访问${result.members_access_ready ? "已恢复" : "未恢复"}。`,
      });
      await load();
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="grid gap-5">
      {error ? <SectionError message={error} onRetry={() => void load()} /> : null}

      <section className="grid gap-2">
        <SectionLabel>备份位置与策略</SectionLabel>
        <div className="grid gap-3 rounded-container border border-line-hairline bg-layer-card p-4">
          <div className="flex flex-wrap items-start justify-between gap-3">
            <div className="grid gap-1">
              <div className="flex flex-wrap items-center gap-2">
                <Text.Sans size="body" className="font-bold">
                  本机备份目录
                </Text.Sans>
                <ToneBadge tone="information">仅本机磁盘</ToneBadge>
              </div>
              {summary ? (
                <DirectoryInputRow
                  label="本机备份目录"
                  value={backupDirDraft}
                  onChange={setBackupDirDraft}
                  onPick={() => void chooseBackupDirectory()}
                  picking={pickingBackup}
                  disabled={!api || savingBackup || !isOwner}
                  placeholder="选择保存本机加密备份的目录"
                />
              ) : (
                <Text.Sans size="small" className="font-mono">
                  尚未读取
                </Text.Sans>
              )}
              <Caption>备份范围：全部数据集、长期记忆、图索引与设置；不含模型文件。备份只写入本机，不上传到云端。</Caption>
              {!isOwner && api ? <Meta>只有空间所有者可以修改本机备份目录。</Meta> : null}
            </div>
            <div className="flex flex-wrap gap-2">
              <Button
                disabled={!api || savingBackup || !isOwner || !backupDirChanged}
                onClick={() => void saveBackupDirectory()}
              >
                {savingBackup ? <Loader2 className="animate-spin" /> : <HardDriveDownload />}
                保存备份目录
              </Button>
              <Button variant="outline" onClick={() => void load()} disabled={!api || savingBackup}>
                <RefreshCw />
                刷新备份状态
              </Button>
              <Button
                variant="outline"
                onClick={() =>
                  toast.info("恢复备份前必须先重放删除台账", {
                    description: "在阶段维护中先执行重放；重放完成后成员访问才会恢复，已删除的资料与记忆不会回来。",
                  })
                }
              >
                <RotateCcw />
                恢复前检查
              </Button>
            </div>
          </div>
          <div className="flex items-start gap-2 rounded-control bg-fill-subtle p-3">
            <ShieldCheck className="mt-0.5 size-4 shrink-0 text-foreground-hint" aria-hidden />
            <Caption>
              恢复任何备份前，会先重放删除台账：被删除的资料与记忆不会因恢复而回来；只有重放完成后，成员访问才会恢复。
            </Caption>
          </div>
        </div>
      </section>

      <section className="grid gap-2">
        <div className="flex items-center justify-between gap-2">
          <SectionLabel>删除台账</SectionLabel>
          <div className="flex items-center gap-2">
            <Meta>{receipts.length} 条回执</Meta>
            <Button variant="outline" size="compact" disabled={!api || busy} onClick={() => void replayLedger()}>
              {busy ? <Loader2 className="animate-spin" /> : <RotateCcw />}
              重放删除台账
            </Button>
          </div>
        </div>
        <div className="overflow-hidden rounded-container border border-line-hairline bg-layer-card">
          {receipts.length === 0 ? (
            <div className="px-4 py-8 text-center">
              <Caption>尚无删除回执。删除资料后，会在这里记录逻辑删除与物理擦除状态。</Caption>
            </div>
          ) : (
            <TableScroll>
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead>回执</TableHead>
                    <TableHead>删除时间</TableHead>
                    <TableHead>状态</TableHead>
                    <TableHead>逻辑删除</TableHead>
                    <TableHead>物理擦除</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {receipts.map((item) => (
                    <TableRow key={item.id}>
                      <TableCell className="whitespace-nowrap font-mono text-mono-meta">{item.receipt_id}</TableCell>
                      <TableCell className="whitespace-nowrap">{formatDateTime(item.deleted_at)}</TableCell>
                      <TableCell>{item.status}</TableCell>
                      <TableCell>
                        <span className="inline-flex items-center gap-1.5">
                          {item.logical_deletion_complete ? (
                            <CheckCircle2 className="size-3.5 text-foreground-hint" aria-hidden />
                          ) : null}
                          {item.logical_deletion_complete ? "已完成" : "未完成"}
                        </span>
                      </TableCell>
                      <TableCell>
                        <span className="inline-flex items-center gap-1.5">
                          {item.physical_erasure_complete ? (
                            <CheckCircle2 className="size-3.5 text-foreground-hint" aria-hidden />
                          ) : null}
                          {item.physical_erasure_complete ? "已完成" : "待完成"}
                        </span>
                      </TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            </TableScroll>
          )}
        </div>
        <Caption>
          逻辑删除不等于物理擦除：回执走到「备份轮换」后，旧备份中的副本才会失效。详见{" "}
          <button type="button" className="underline underline-offset-2" onClick={() => navigate("memory?view=delete")}>
            记忆 · 删除与回执
          </button>
          。
        </Caption>
      </section>
    </div>
  );
}

function AboutSection() {
  const { api } = useResolvedClient();
  const { navigate } = useNavigation();
  const [summary, setSummary] = useState<PrivacySummary | null>(null);

  useEffect(() => {
    if (!api) return;
    let cancelled = false;
    void api
      .getPrivacySummary()
      .then((next) => {
        if (!cancelled) setSummary(next);
      })
      .catch(() => {
        /* about 页的隐私摘要失败不阻塞其他内容 */
      });
    return () => {
      cancelled = true;
    };
  }, [api]);

  const user = api?.sessionUser ?? null;

  return (
    <div className="grid gap-5">
      <section className="flex flex-wrap items-start gap-4 rounded-container border border-line-hairline bg-layer-card p-5">
        <span className="inline-flex size-14 items-center justify-center rounded-[10px] border-[1.5px] border-sticker-ink bg-fill-frame-medium text-display leading-none font-bold">
          牍
        </span>
        <div className="grid min-w-0 flex-1 gap-1">
          <Text.Sans size="body" render={<h2 />} className="text-headline font-bold text-foreground">牍枢</Text.Sans>
          <Meta>P0 预览版 · 桌面端个人智能体</Meta>
          <Caption>
            你的资料、记忆与任务都在本机：私有知识底座、带引用问答、项目接续、按数据集强制的协作权限、可追踪的任务委派与复核，以及一致的备份、升级与恢复。
          </Caption>
        </div>
      </section>

      <section className="grid gap-2">
        <SectionLabel>运行信息</SectionLabel>
        <dl className="m-0 grid gap-2 rounded-container border border-line-hairline bg-layer-card p-4">
          <FieldRow label="当前账号">
            {user ? `${user.display_name || user.email}（${user.is_owner ? "所有者" : "成员"}）` : "尚未登录或未连接核心服务"}
          </FieldRow>
          <FieldRow label="本地核心服务">{api ? "已连接 · 127.0.0.1 本机服务" : "未连接"}</FieldRow>
          <FieldRow label="数据集数量">{summary ? `${summary.dataset_count} 个数据集` : "尚未读取"}</FieldRow>
          <FieldRow label="本地模型">
            {summary
              ? `${summary.local_model_usable ? "离线问答可用" : "未就绪（不伪造回答）"} · 目录 ${summary.model_dir || "未设置"}`
              : "尚未读取"}
          </FieldRow>
          <FieldRow label="存储模式">
            {summary
              ? summary.storage_mode === "local"
                ? "仅本地"
                : `允许云端路由（云端路由${summary.cloud_route_enabled ? "已启用" : "已关闭"}）`
              : "尚未读取"}
          </FieldRow>
          <FieldRow label="支持平台">Windows 11 x64</FieldRow>
        </dl>
      </section>

      <section className="grid gap-2">
        <SectionLabel>隐私与数据</SectionLabel>
        <div className="flex items-start gap-2 rounded-container border border-line-hairline bg-layer-card p-4">
          <Info className="mt-0.5 size-4 shrink-0 text-foreground-hint" aria-hidden />
          <Caption>
            本应用不包含遥测与云端同步；所有日志默认不记录正文。版本更新只在你确认后安装，并会在迁移前自动创建完整备份。
          </Caption>
        </div>
      </section>

      <section className="grid gap-2">
        <SectionLabel>卸载说明</SectionLabel>
        <div className="flex items-start gap-2 rounded-container border border-line-hairline bg-layer-card p-4">
          <Info className="mt-0.5 size-4 shrink-0 text-foreground-hint" aria-hidden />
          <Caption>
            卸载应用默认保留数据目录与备份目录，重新安装后可继续使用。彻底删除数据需在卸载后单独二次确认，才会删除本地资料、记忆、任务、日志与备份；删除前不会上传任何数据。
          </Caption>
        </div>
      </section>

      <section className="grid gap-2">
        <SectionLabel>快捷入口</SectionLabel>
        <div className="flex flex-wrap gap-2">
          <Button variant="outline" onClick={() => navigate("overview")}>
            <Sparkles />
            查看设计总览
          </Button>
          <Button variant="ghost" onClick={() => navigate("onboarding")}>
            <ArrowUpCircle />
            账号与首次设置
          </Button>
          <Button variant="ghost" onClick={() => navigate("privacy")}>
            <Lock />
            查看模型与隐私
          </Button>
          <Button variant="ghost" onClick={() => navigate("settings?section=backup")}>
            <HardDriveDownload />
            备份与删除台账
          </Button>
          <Button variant="ghost" onClick={() => navigate("settings?section=storage")}>
            <FolderOpen />
            存储目录
          </Button>
        </div>
      </section>
    </div>
  );
}

export function SettingsWorkspace({ section }: { section?: string }) {
  const SECTION_META: Record<string, { title: string; meta: string }> = {
    general: { title: "通用", meta: "当前账号、学习授权与外观" },
    storage: { title: "存储", meta: "数据目录、清理与删除台账 · 全部数据只保存在本机" },
    update: { title: "更新", meta: "P0 离线安装包更新 · 更新前自动备份" },
    backup: { title: "备份与恢复", meta: "本机备份目录 · 恢复前先重放删除台账" },
    about: { title: "关于牍枢", meta: "桌面端个人智能体 · 运行信息与隐私说明" },
  };
  const active = section && SECTION_META[section] ? section : "general";
  const meta = SECTION_META[active];

  return (
    <Shell sidebar={<SettingsSidebar section={active} />} resizable>
      <Panel edge="inset" className="flex size-full min-h-0 flex-1 flex-col bg-layer-canvas">
        <PanelHeader>
          <PanelHeaderIcon>
            <SettingsIcon />
          </PanelHeaderIcon>
          <PanelHeaderContent>
            <PanelHeading>
              <PanelTitle render={<h1 />}>{meta.title}</PanelTitle>
            </PanelHeading>
            <PanelMeta>{meta.meta}</PanelMeta>
          </PanelHeaderContent>
        </PanelHeader>

        <PanelBody>
          <PanelScrollViewport>
            <PanelScrollContent className="mx-auto grid w-full max-w-[1480px] content-start gap-4 px-(--page-inset) py-5">
              {active === "general" ? <GeneralSection /> : null}
              {active === "storage" ? <StorageSection /> : null}
              {active === "update" ? <UpdateSection /> : null}
              {active === "backup" ? (
                <>
                  <BackupSection />
                  <BackupScheduleSection />
                </>
              ) : null}
              {active === "about" ? <AboutSection /> : null}
            </PanelScrollContent>
          </PanelScrollViewport>
        </PanelBody>
      </Panel>
    </Shell>
  );
}