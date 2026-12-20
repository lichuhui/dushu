import { useCallback, useEffect, useMemo, useState } from "react";
import {
  Bot,
  Check,
  Copy,
  KeyRound,
  Link2,
  Loader2,
  Lock,
  Network,
  RefreshCw,
  ShieldAlert,
  ShieldCheck,
  UserPlus,
  Users,
  X,
} from "lucide-react";
import {
  Avatar,
  AvatarFallback,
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
  InvitationSummary,
  LanStatus,
  MemberDatasetScope,
  MemberSummary,
  PairedDeviceSummary,
  ProjectSummary,
  RevocationReceipt,
  RoleTemplateSummary,
} from "@/lib/api";
import { errorText, formatDateTime, useResolvedClient } from "@/lib/live";
import { useNavigation } from "@/lib/router";
import { Shell } from "@/shell/Shell";
import { Caption, Code, Meta } from "@/ui/Text";
import { SearchField, SectionLabel, ToneBadge } from "@/ui/Page";

const PERMISSIONS = ["read", "write", "delete", "share"] as const;
const PERMISSION_LABELS: Record<string, string> = {
  read: "读",
  write: "写",
  delete: "删除",
  share: "共享",
};
const ROLE_LABELS: Record<string, string> = {
  owner: "所有者",
  collaborative: "协作成员",
  submit: "提交成员",
  read_only: "只读成员",
  ai: "AI 服务身份",
};
const INVITATION_STATUS: Record<string, string> = {
  active: "有效",
  used: "已使用",
  revoked: "已撤销",
  expired: "已过期",
};
const DEVICE_STATUS: Record<string, string> = {
  active: "已配对",
  revoked: "已撤销",
};
const KIND_LABELS: Record<string, string> = {
  member_invite: "成员邀请",
  device_pairing: "设备配对",
};

const ROLE_TEMPLATE_DOC: { role: string; can: string; cannot: string; note: string }[] = [
  { role: "所有者", can: "全部权限：查看、更新、删除、分享、管理成员、恢复备份", cannot: "删除最后一位所有者", note: "至少保留 1 位；转让需本机解锁确认" },
  { role: "协作成员", can: "共享项目 read + write（可更新资料与改进记忆）", cannot: "默认禁止删除与再次分享、成员及安全设置", note: "角色只是模板，按项目数据集逐项授权" },
  { role: "提交成员", can: "指定项目 read；本人提交箱 read + write（含 task_input 快照）", cannot: "删除、再次分享、成员及安全设置", note: "用于审核助理提交内容；任务关闭后自动撤权" },
  { role: "只读成员", can: "共享项目 read", cannot: "更新、删除、再次分享、成员及安全设置", note: "只能在已授权项目内查看" },
  { role: "AI 服务身份", can: "仅任务明确授予的数据集（由任务调用）", cannot: "登录界面、默认私有空间、成员及安全设置", note: "撤销后未完成任务立即暂停" },
];

function roleLabel(member: MemberSummary): string {
  if (member.kind === "ai") return ROLE_LABELS.ai;
  if (member.is_owner) return ROLE_LABELS.owner;
  return "成员";
}

function roleTone(member: MemberSummary) {
  if (member.is_owner) return "accent" as const;
  if (member.kind === "ai") return "success" as const;
  return "information" as const;
}

function MemberAvatar({ member, size = "md" }: { member: MemberSummary; size?: "md" | "lg" }) {
  const type = member.kind === "ai" ? "agent" : "human";
  const fallback = (member.display_name || member.email || "?").slice(0, 1);
  return (
    <Avatar type={type} size={size} aria-label={member.display_name || member.email}>
      <AvatarFallback>{fallback}</AvatarFallback>
    </Avatar>
  );
}

function permissionAllowed(permissions: string[], permission: string): boolean {
  return permissions.includes(permission);
}

function PermissionChips({ permissions }: { permissions: string[] }) {
  return (
    <span className="inline-flex flex-wrap gap-1">
      {PERMISSIONS.map((permission) => {
        const on = permissionAllowed(permissions, permission);
        return (
          <Badge key={permission} appearance="outline" variant={on ? "default" : "muted"}>
            {`${PERMISSION_LABELS[permission]}：${on ? "允许" : "不可"}`}
          </Badge>
        );
      })}
    </span>
  );
}

function scopeSourceLabel(scope: MemberDatasetScope): string {
  if (scope.source === "inbox") return "提交箱";
  if (scope.source === "private") return "私有空间";
  return scope.project_name ?? "项目授权";
}

function ReceiptCard({ receipt, onDismiss }: { receipt: RevocationReceipt; onDismiss: () => void }) {
  const target = receipt.user_id ?? receipt.target_user_id ?? receipt.dataset_name ?? receipt.dataset_id ?? "目标";
  const accessOk = receipt.new_access_blocked;
  return (
    <section className="grid gap-3 rounded-container border-[1.5px] border-sticker-ink bg-fill-medium p-4">
      <div className="flex flex-wrap items-center gap-2">
        <ShieldCheck className="size-4 text-foreground-hint" aria-hidden />
        <Text.Sans size="small" className="font-bold">
          {receipt.disabled ? "成员已停用" : "访问已撤销"} · {target}
        </Text.Sans>
        <ToneBadge tone={accessOk ? "success" : "warning"}>{accessOk ? "已阻止新访问" : "未阻止"}</ToneBadge>
        {receipt.occurred_at ? <Meta>{formatDateTime(receipt.occurred_at)}</Meta> : null}
        <Button variant="ghost" size="compact" className="ms-auto" onClick={onDismiss}>
          收起回执
        </Button>
      </div>
      <div className="grid gap-3 md:grid-cols-3">
        <div className="grid gap-1 rounded-container border border-line-hairline bg-layer-card p-3">
          <Text.Sans size="caption" className="font-bold">新访问</Text.Sans>
          <Caption>
            {accessOk
              ? "下一次请求已被拒绝，旧会话与旧配对设备凭证同时失效。"
              : "服务端返回未撤销或未找到有效授权。"}
          </Caption>
          <Meta>收回权限版本：{receipt.permission_version ?? "未记录"} · 已关闭会话：{receipt.sessions_revoked}</Meta>
        </div>
        <div className="grid gap-1 rounded-container border border-line-hairline bg-layer-card p-3">
          <Text.Sans size="caption" className="font-bold">活动任务</Text.Sans>
          <Caption>
            {receipt.active_tasks_paused > 0
              ? `已暂停 ${receipt.active_tasks_paused} 个活动任务。`
              : "当前没有已知活动任务需要暂停。"}
          </Caption>
          <Meta>配对设备撤销：{receipt.devices_revoked ?? 0}</Meta>
        </div>
        <div className="grid gap-1 rounded-container border border-line-hairline bg-layer-card p-3">
          <Text.Sans size="caption" className="font-bold">历史缓存</Text.Sans>
          <Caption>
            {receipt.cache_cleared > 0
              ? `已清理 ${receipt.cache_cleared} 条检索缓存证据，不再返回撤权前内容。`
              : "当前没有与该用户或数据集关联的检索缓存。"}
          </Caption>
          <Meta>数据集 ACL 版本：{receipt.dataset_acl_version ?? "未变化"}</Meta>
        </div>
      </div>
    </section>
  );
}

function MemberDetailPanel({
  member,
  selfId,
  busy,
  projects,
  roleTemplates,
  onClose,
  onDisable,
  onEnsureWorkspace,
  onRevokeGrant,
}: {
  member: MemberSummary;
  selfId: string | null;
  busy: boolean;
  projects: ProjectSummary[];
  roleTemplates: RoleTemplateSummary[];
  onClose: () => void;
  onDisable: () => void;
  onEnsureWorkspace: () => void;
  onRevokeGrant: (datasetName: string, datasetId: string) => void;
}) {
  const isOwner = member.is_owner;
  const isAi = member.kind === "ai";
  const isSelf = selfId === member.id;
  const pendingWorkspace = member.kind === "human" && !isOwner && (!member.private_space_ready || !member.inbox_ready);
  const datasets = projects.flatMap((project) =>
    project.datasets.map((dataset) => ({
      id: dataset.id,
      label: `${project.name} / ${dataset.display_name}${dataset.is_inbox ? "（提交箱）" : ""}`,
    })),
  );
  const grantableRoles = roleTemplates.filter((role) => role.name !== "owner");
  const [grantDatasetId, setGrantDatasetId] = useState(datasets[0]?.id ?? "");
  const [grantRole, setGrantRole] = useState(grantableRoles[0]?.name ?? "read_only");

  return (
    <Panel edge="attached" className="flex size-full min-h-0 flex-col bg-layer-canvas">
      <PanelHeader>
        <PanelHeaderContent>
          <PanelHeading>
            <PanelTitle className="max-w-[200px] truncate">{member.display_name || member.email}</PanelTitle>
            <PanelStatus>
              <Badge appearance="soft" variant={member.disabled ? "muted" : isOwner ? "accent" : isAi ? "success" : "muted"}>
                {roleLabel(member)}
              </Badge>
            </PanelStatus>
          </PanelHeading>
          <PanelMeta>
            {member.email} · 权限版本 v{member.permission_version}
          </PanelMeta>
        </PanelHeaderContent>
        <PanelActions>
          <PanelAction aria-label="关闭详情" onClick={onClose}>
            <X />
          </PanelAction>
        </PanelActions>
      </PanelHeader>
      <PanelBody>
        <PanelScrollViewport>
          <PanelScrollContent>
            <PanelSection className="flex items-start gap-3">
              <MemberAvatar member={member} size="lg" />
              <div className="grid min-w-0 flex-1 gap-1">
                <Text.Sans size="body" className="font-bold">
                  {member.display_name || member.email}
                </Text.Sans>
                <Meta>{member.email}</Meta>
                <div className="flex flex-wrap items-center gap-2">
                  {member.disabled ? (
                    <ToneBadge tone="danger">已停用</ToneBadge>
                  ) : member.online ? (
                    <ToneBadge tone="success">在线</ToneBadge>
                  ) : (
                    <ToneBadge tone="muted">离线</ToneBadge>
                  )}
                  {isSelf ? <ToneBadge tone="information">当前账号</ToneBadge> : null}
                  <Meta>角色只是模板，实际授权按项目逐项生效</Meta>
                </div>
              </div>
            </PanelSection>

            <PanelSection className="grid gap-3">
              <Text.Sans render={<h3 />} size="group">
                数据集权限
              </Text.Sans>
              {member.datasets.length === 0 ? (
                <Caption>暂无可见数据集授权。</Caption>
              ) : (
                <div className="grid gap-2">
                  {member.datasets.map((scope) => (
                    <div
                      key={`${scope.dataset_id}-${scope.source}`}
                      className="grid gap-1.5 rounded-container border border-line-hairline bg-layer-card p-3"
                    >
                      <div className="flex flex-wrap items-center gap-2">
                        <Text.Sans size="small" className="font-bold">
                          {scope.dataset_name}
                        </Text.Sans>
                        <ToneBadge tone={scope.source === "grant" ? "information" : "muted"}>
                          {scopeSourceLabel(scope)}
                        </ToneBadge>
                        {scope.source === "grant" && !isOwner && !member.disabled ? (
                          <Button
                            variant="ghost"
                            size="compact"
                            className="ms-auto"
                            disabled={busy}
                            onClick={() => onRevokeGrant(scope.dataset_name, scope.dataset_id)}
                          >
                            <Lock />
                            撤销授权
                          </Button>
                        ) : null}
                      </div>
                      <PermissionChips permissions={scope.permissions} />
                    </div>
                  ))}
                </div>
              )}
            </PanelSection>

            {member.kind === "human" && !isOwner ? (
              <PanelSection className="grid gap-2">
                <Text.Sans render={<h3 />} size="group">
                  私有空间与提交箱
                </Text.Sans>
                <div className="flex flex-wrap gap-2">
                  <ToneBadge tone={member.private_space_ready ? "success" : "warning"}>
                    私有空间：{member.private_space_ready ? "已建立（仅本人）" : "未建立"}
                  </ToneBadge>
                  <ToneBadge tone={member.inbox_ready ? "success" : "warning"}>
                    提交箱：{member.inbox_ready ? "已建立" : "未建立"}
                  </ToneBadge>
                </div>
                {pendingWorkspace ? (
                  <Button
                    variant="outline"
                    size="md"
                    disabled={busy || member.disabled}
                    onClick={onEnsureWorkspace}
                  >
                    建立私有空间与提交箱
                  </Button>
                ) : null}
              </PanelSection>
            ) : null}

            {isAi && member.scope?.note ? (
              <PanelSection className="grid gap-2">
                <Text.Sans render={<h3 />} size="group">
                  身份说明
                </Text.Sans>
                <Caption>{member.scope.note}</Caption>
              </PanelSection>
            ) : null}

            {member.devices.length > 0 ? (
              <PanelSection className="grid gap-2">
                <Text.Sans render={<h3 />} size="group">
                  配对设备
                </Text.Sans>
                {member.devices.map((device) => (
                  <div
                    key={device.id}
                    className="flex flex-wrap items-center justify-between gap-2 rounded-container border border-line-hairline bg-layer-card p-3"
                  >
                    <div className="grid min-w-0 gap-0.5">
                      <Text.Sans size="caption" className="font-bold">
                        {device.device_name}
                      </Text.Sans>
                      <Meta>
                        {DEVICE_STATUS[device.status] ?? device.status} · 最近活动 {formatDateTime(device.last_seen_at)}
                      </Meta>
                    </div>
                  </div>
                ))}
              </PanelSection>
            ) : null}

            {!isOwner && !isAi && datasets.length > 0 && grantableRoles.length > 0 ? null : null}

            {!isOwner ? (
              <PanelSection className="grid gap-2">
                <Text.Sans render={<h3 />} size="group">
                  危险操作
                </Text.Sans>
                {member.disabled || isSelf ? (
                  <Button variant="outline" size="md" disabled>
                    <Check />
                    {member.disabled ? "成员已停用" : "不能停用当前账号"}
                  </Button>
                ) : (
                  <Button variant="danger-outline" size="md" disabled={busy} onClick={onDisable}>
                    <Lock />
                    {isAi ? "停用 AI 服务身份" : "停用成员并撤销全部访问"}
                  </Button>
                )}
                <Caption>
                  {isAi
                    ? "停用后未完成任务立即暂停；AI 服务身份不能被交互式登录。"
                    : "停用立即生效：新访问被阻止、活动任务暂停、历史缓存清理。"}
                </Caption>
              </PanelSection>
            ) : (
              <PanelSection className="grid gap-2">
                <Caption>所有者是这台设备的最高权限身份；至少保留 1 位。</Caption>
              </PanelSection>
            )}

            {grantDatasetId ? (
              <GrantSection
                member={member}
                projects={projects}
                roleTemplates={grantableRoles}
                datasetId={grantDatasetId}
                setDatasetId={setGrantDatasetId}
                role={grantRole}
                setRole={setGrantRole}
              />
            ) : null}
          </PanelScrollContent>
        </PanelScrollViewport>
      </PanelBody>
    </Panel>
  );
}

function GrantSection({
  member,
  projects,
  roleTemplates,
  datasetId,
  setDatasetId,
  role,
  setRole,
}: {
  member: MemberSummary;
  projects: ProjectSummary[];
  roleTemplates: RoleTemplateSummary[];
  datasetId: string;
  setDatasetId: (value: string) => void;
  role: string;
  setRole: (value: string) => void;
}) {
  return (
    <PanelSection className="grid gap-2">
      <Text.Sans render={<h3 />} size="group">
        按数据集授权
      </Text.Sans>
      <GrantForm
        member={member}
        projects={projects}
        roleTemplates={roleTemplates}
        datasetId={datasetId}
        setDatasetId={setDatasetId}
        role={role}
        setRole={setRole}
      />
    </PanelSection>
  );
}

function GrantForm({
  member,
  projects,
  roleTemplates,
  datasetId,
  setDatasetId,
  role,
  setRole,
}: {
  member: MemberSummary;
  projects: ProjectSummary[];
  roleTemplates: RoleTemplateSummary[];
  datasetId: string;
  setDatasetId: (value: string) => void;
  role: string;
  setRole: (value: string) => void;
}) {
  const { api } = useResolvedClient();
  const toast = useToast();
  const [busy, setBusy] = useState(false);
  const datasets = projects.flatMap((project) =>
    project.datasets.map((dataset) => ({
      id: dataset.id,
      label: `${project.name} / ${dataset.display_name}${dataset.is_inbox ? "（提交箱）" : ""}`,
    })),
  );

  const submit = async () => {
    if (!api || !datasetId) return;
    setBusy(true);
    try {
      await api.grantDataset(datasetId, { target_user_id: member.id, role_template: role });
      toast.success(`已为 ${member.display_name || member.email} 授权`, {
        description: `角色模板：${ROLE_LABELS[role] ?? role}；授权变更会递增权限版本并吊销目标旧会话。`,
      });
    } catch (err) {
      toast.error("授权未完成", { description: errorText(err) });
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="grid gap-2 rounded-container border border-line-hairline bg-layer-card p-3">
      <div className="grid gap-2 sm:grid-cols-2">
        <label className="grid gap-1">
          <Caption>数据集</Caption>
          <select
            aria-label="授权数据集"
            value={datasetId}
            onChange={(event) => setDatasetId(event.target.value)}
            className="h-control rounded-control border-[1.5px] border-line-field bg-layer-card px-3 text-body outline-none focus:shadow-focus"
          >
            {datasets.map((dataset) => (
              <option key={dataset.id} value={dataset.id}>
                {dataset.label}
              </option>
            ))}
          </select>
        </label>
        <label className="grid gap-1">
          <Caption>角色模板</Caption>
          <select
            aria-label="授权角色模板"
            value={role}
            onChange={(event) => setRole(event.target.value)}
            className="h-control rounded-control border-[1.5px] border-line-field bg-layer-card px-3 text-body outline-none focus:shadow-focus"
          >
            {roleTemplates.map((item) => (
              <option key={item.name} value={item.name}>
                {`${ROLE_LABELS[item.name] ?? item.name}（${item.permissions.join("/") || "无"}）`}
              </option>
            ))}
          </select>
        </label>
      </div>
      <div className="flex items-center gap-2">
        <Button variant="outline" size="compact" disabled={busy || !datasetId} onClick={() => void submit()}>
          {busy ? <Loader2 className="animate-spin" /> : <KeyRound />}
          授权 / 更新权限
        </Button>
        <Meta>授权变更会递增权限版本、吊销旧会话与配对设备并清理检索缓存。</Meta>
      </div>
    </div>
  );
}

function InviteDialog({
  open,
  onOpenChange,
  projects,
  roleTemplates,
  onCreated,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  projects: ProjectSummary[];
  roleTemplates: RoleTemplateSummary[];
  onCreated: (invitation: InvitationSummary) => void;
}) {
  const toast = useToast();
  const { api } = useResolvedClient();
  const [kind, setKind] = useState<"member_invite" | "device_pairing">("member_invite");
  const [email, setEmail] = useState("");
  const [displayName, setDisplayName] = useState("");
  const [ttl, setTtl] = useState("24");
  const [datasetId, setDatasetId] = useState("");
  const [role, setRole] = useState("read_only");
  const [busy, setBusy] = useState(false);
  const [created, setCreated] = useState<InvitationSummary | null>(null);
  const [error, setError] = useState<string | null>(null);

  const datasets = projects.flatMap((project) =>
    project.datasets.map((dataset) => ({
      id: dataset.id,
      label: `${project.name} / ${dataset.display_name}${dataset.is_inbox ? "（提交箱）" : ""}`,
    })),
  );
  const grantableRoles = roleTemplates.filter((item) => item.name !== "owner");

  const reset = () => {
    setCreated(null);
    setError(null);
    setEmail("");
    setDisplayName("");
    setDatasetId("");
    setTtl("24");
    setKind("member_invite");
  };

  const submit = async () => {
    if (!api) {
      setError("尚未连接本地核心服务，无法创建邀请。");
      return;
    }
    const trimmed = email.trim();
    if (!trimmed) {
      setError("请输入受邀成员邮箱。");
      return;
    }
    const hours = Number(ttl);
    if (!Number.isFinite(hours) || hours < 1 || hours > 168) {
      setError("有效期必须在 1 到 168 小时之间。");
      return;
    }
    setBusy(true);
    setError(null);
    try {
      const invitation = await api.createInvitation({
        email: trimmed,
        display_name: kind === "device_pairing" ? "" : displayName.trim(),
        kind,
        role_template: kind === "member_invite" && datasetId ? role : null,
        dataset_id: kind === "member_invite" && datasetId ? datasetId : null,
        ttl_hours: hours,
      });
      setCreated(invitation);
      onCreated(invitation);
      toast.success(`${KIND_LABELS[invitation.kind] ?? invitation.kind}已生成`, {
        description: `有效期至 ${formatDateTime(invitation.expires_at)}；邀请码仅显示一次。`,
      });
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  };

  const copy = () => {
    const code = created?.invite_code;
    if (!code) return;
    if (typeof navigator !== "undefined" && navigator.clipboard) {
      void navigator.clipboard.writeText(code).then(
        () => toast.success("邀请码已复制"),
        () => toast.error("无法访问剪贴板，请手动复制邀请码"),
      );
      return;
    }
    toast.info("当前环境不支持自动复制，请手动选择邀请码复制");
  };

  return (
    <Dialog
      open={open}
      onOpenChange={(next) => {
        if (!next) reset();
        onOpenChange(next);
      }}
    >
      <DialogContent size="md">
        <DialogHeader>
          <DialogTitle>生成一次性邀请码</DialogTitle>
          <DialogClose />
        </DialogHeader>
        <DialogBody className="grid gap-4">
          <DialogDescription>
            {helperText("邀请使用短期邀请码或一次性设备配对，不依赖邮件服务器；邀请可撤销、会过期，对方加入后默认没有任何项目访问权。", {
              why: "audience",
              about: "members",
            })}
          </DialogDescription>
          {error ? (
            <div role="alert" className="rounded-container border border-danger-400 bg-layer-card p-3 text-footnote">
              {error}
            </div>
          ) : null}
          {created?.invite_code ? (
            <div className="grid gap-3 rounded-container border-[1.5px] border-sticker-ink bg-fill-medium p-4">
              <div className="flex items-center gap-2">
                <KeyRound className="size-4 text-foreground-hint" aria-hidden />
                <Text.Sans size="small" className="font-bold">
                  {`${KIND_LABELS[created.kind] ?? created.kind} · ${created.email}`}
                </Text.Sans>
              </div>
              <div className="flex items-center gap-2">
                <Code className="block break-all text-body">{created.invite_code}</Code>
                <Button variant="outline" size="compact" onClick={copy}>
                  <Copy />
                  复制
                </Button>
              </div>
              <Caption>
                有效期至 {formatDateTime(created.expires_at)} · 仅显示一次，请立即安全交付。
                {created.role_template ? ` 角色模板：${ROLE_LABELS[created.role_template] ?? created.role_template}。` : ""}
              </Caption>
            </div>
          ) : (
            <>
              <div className="grid gap-1.5">
                <span className="text-footnote font-medium">邀请方式</span>
                <SegmentedControl
                  aria-label="邀请方式"
                  value={kind}
                  onValueChange={(value) => setKind(value as typeof kind)}
                >
                  <SegmentedControlItem value="member_invite">
                    <SegmentedControlLabel>成员邀请</SegmentedControlLabel>
                  </SegmentedControlItem>
                  <SegmentedControlItem value="device_pairing">
                    <SegmentedControlLabel>一次性设备配对</SegmentedControlLabel>
                  </SegmentedControlItem>
                </SegmentedControl>
              </div>
              <div className="grid gap-1.5">
                <span className="text-footnote font-medium">邮箱</span>
                <input
                  aria-label="受邀邮箱"
                  type="email"
                  value={email}
                  onChange={(event) => setEmail(event.target.value)}
                  placeholder="member@example.test"
                  className="h-control rounded-control border-[1.5px] border-line-field bg-layer-card px-3 text-body outline-none placeholder:text-foreground-hint focus:shadow-focus"
                />
              </div>
              <div className="grid grid-cols-2 gap-4">
                <label className="grid gap-1.5">
                  <span className="text-footnote font-medium">显示名（可选）</span>
                  <input
                    aria-label="显示名"
                    value={displayName}
                    onChange={(event) => setDisplayName(event.target.value)}
                    disabled={kind === "device_pairing"}
                    placeholder="仅成员邀请使用"
                    className="h-control rounded-control border-[1.5px] border-line-field bg-layer-card px-3 text-body outline-none placeholder:text-foreground-hint focus:shadow-focus disabled:opacity-50"
                  />
                </label>
                <label className="grid gap-1.5">
                  <span className="text-footnote font-medium">有效期（小时）</span>
                  <input
                    aria-label="有效期小时"
                    type="number"
                    min={1}
                    max={168}
                    value={ttl}
                    onChange={(event) => setTtl(event.target.value)}
                    className="h-control rounded-control border-[1.5px] border-line-field bg-layer-card px-3 text-body outline-none focus:shadow-focus"
                  />
                </label>
              </div>
              <div className="grid grid-cols-2 gap-4">
                <label className="grid gap-1.5">
                  <span className="text-footnote font-medium">授权数据集（可选）</span>
                  <select
                    aria-label="邀请授权数据集"
                    value={datasetId}
                    onChange={(event) => setDatasetId(event.target.value)}
                    disabled={kind === "device_pairing"}
                    className="h-control rounded-control border-[1.5px] border-line-field bg-layer-card px-3 text-body outline-none focus:shadow-focus disabled:opacity-50"
                  >
                    <option value="">仅邀请账号，不授予数据集</option>
                    {datasets.map((dataset) => (
                      <option key={dataset.id} value={dataset.id}>
                        {dataset.label}
                      </option>
                    ))}
                  </select>
                </label>
                <label className="grid gap-1.5">
                  <span className="text-footnote font-medium">角色模板</span>
                  <select
                    aria-label="邀请角色模板"
                    value={role}
                    onChange={(event) => setRole(event.target.value)}
                    disabled={kind === "device_pairing" || !datasetId}
                    className="h-control rounded-control border-[1.5px] border-line-field bg-layer-card px-3 text-body outline-none focus:shadow-focus disabled:opacity-50"
                  >
                    {grantableRoles.length === 0 ? (
                      <option value="read_only">{ROLE_LABELS.read_only}</option>
                    ) : (
                      grantableRoles.map((item) => (
                        <option key={item.name} value={item.name}>
                          {`${ROLE_LABELS[item.name] ?? item.name}（${item.permissions.join("/") || "无"}）`}
                        </option>
                      ))
                    )}
                  </select>
                </label>
              </div>
              <div className="flex items-start gap-2 rounded-control border border-line-hairline bg-fill-subtle p-3">
                <ShieldCheck className="mt-0.5 size-4 shrink-0 text-foreground-hint" aria-hidden />
                <Caption>邀请码短期有效、可撤销、仅可使用一次；角色模板必须绑定具体数据集才生效。</Caption>
              </div>
            </>
          )}
        </DialogBody>
        <DialogFooter>
          {created ? (
            <Button
              variant="primary"
              onClick={() => {
                onOpenChange(false);
                reset();
              }}
            >
              完成
            </Button>
          ) : (
            <>
              <Button variant="ghost" onClick={() => onOpenChange(false)}>
                取消
              </Button>
              <Button variant="primary" disabled={busy} onClick={() => void submit()}>
                {busy ? <Loader2 className="animate-spin" /> : <Link2 />}
                生成邀请码
              </Button>
            </>
          )}
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

function LanDialog({ open, onOpenChange }: { open: boolean; onOpenChange: (open: boolean) => void }) {
  const { api } = useResolvedClient();
  const toast = useToast();
  const [lan, setLan] = useState<LanStatus | null>(null);
  const [host, setHost] = useState("127.0.0.1");
  const [port, setPort] = useState("8443");
  const [probeUrl, setProbeUrl] = useState("");
  const [probeResult, setProbeResult] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const apply = useCallback((status: LanStatus) => {
    setLan(status);
    setHost(status.bind_host);
    setPort(String(status.port));
    if (status.base_url) setProbeUrl(status.base_url);
  }, []);

  useEffect(() => {
    if (!open || !api) return;
    let cancelled = false;
    void api
      .getLanSettings()
      .then((status) => {
        if (!cancelled) {
          apply(status);
          setError(null);
        }
      })
      .catch((err) => {
        if (!cancelled) setError(errorText(err));
      });
    return () => {
      cancelled = true;
    };
  }, [open, api, apply]);

  const toggle = async () => {
    if (!api) return;
    const enabled = !(lan?.enabled ?? false);
    const numericPort = Number(port);
    if (!Number.isInteger(numericPort) || numericPort < 1024 || numericPort > 65535) {
      setError("端口必须在 1024 到 65535 之间。");
      return;
    }
    setBusy(true);
    setError(null);
    try {
      const updated = await api.updateLanSettings({ enabled, bind_host: host.trim() || "127.0.0.1", port: numericPort });
      apply(updated);
      toast.success(enabled ? "局域网 HTTPS 协作已开启" : "局域网 HTTPS 协作已关闭");
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  };

  const probe = async () => {
    if (!api) return;
    const url = (probeUrl || lan?.base_url || "").trim();
    if (!url) {
      setError("请填写主机 HTTPS 地址，例如 https://192.168.1.10:8443。");
      return;
    }
    setBusy(true);
    setError(null);
    try {
      const result = await api.probeLan(url);
      setProbeResult(result.available ? "主机在线" : `主机离线：${result.message ?? "操作未完成"}`);
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  };

  const enabled = lan?.enabled ?? false;

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent size="md">
        <DialogHeader>
          <DialogTitle>局域网 HTTPS 协作</DialogTitle>
          <DialogClose />
        </DialogHeader>
        <DialogBody className="grid gap-4">
          <DialogDescription>
            {helperText("局域网协作默认关闭；所有者显式开启后，助理设备通过 HTTPS 连接本机，主机离线时显示不可用。", {
              why: "consequence",
              about: "lan",
            })}
          </DialogDescription>
          {error ? (
            <div role="alert" className="rounded-container border border-danger-400 bg-layer-card p-3 text-footnote">
              {error}
            </div>
          ) : null}
          <div className="flex flex-wrap items-center gap-2">
            <ToneBadge tone={enabled ? "success" : "muted"}>{enabled ? "已由所有者开启" : "默认关闭"}</ToneBadge>
            <Meta>
              {lan
                ? `状态：${lan.state} · 服务运行：${lan.server_running ? "是" : "否"}`
                : "正在读取局域网设置…"}
            </Meta>
          </div>
          <Caption>
            {lan?.presence
              ? `${lan.presence.available ? "主机在线" : "当前不可用"}：${lan.presence.message ?? lan.presence.state}`
              : "可见接口仅 /lan/health 与 /lan/me，不暴露 Cognee 管理接口。"}
          </Caption>
          <div className="grid grid-cols-2 gap-4">
            <label className="grid gap-1.5">
              <span className="text-footnote font-medium">绑定地址</span>
              <input
                aria-label="局域网绑定地址"
                value={host}
                onChange={(event) => setHost(event.target.value)}
                disabled={enabled}
                className="h-control rounded-control border-[1.5px] border-line-field bg-layer-card px-3 text-body outline-none focus:shadow-focus disabled:opacity-50"
              />
            </label>
            <label className="grid gap-1.5">
              <span className="text-footnote font-medium">HTTPS 端口</span>
              <input
                aria-label="局域网 HTTPS 端口"
                type="number"
                min={1024}
                max={65535}
                value={port}
                onChange={(event) => setPort(event.target.value)}
                disabled={enabled}
                className="h-control rounded-control border-[1.5px] border-line-field bg-layer-card px-3 text-body outline-none focus:shadow-focus disabled:opacity-50"
              />
            </label>
          </div>
          <Button variant={enabled ? "outline" : "primary"} size="md" disabled={busy || !api} onClick={() => void toggle()}>
            {enabled ? "关闭局域网适配" : "开启局域网 HTTPS"}
          </Button>
          <div className="grid gap-1.5 border-t border-line-hairline pt-3">
            <span className="text-footnote font-medium">探测主机</span>
            <div className="flex items-center gap-2">
              <input
                aria-label="主机 HTTPS 地址"
                value={probeUrl}
                onChange={(event) => setProbeUrl(event.target.value)}
                placeholder="https://192.168.1.10:8443"
                className="h-control min-w-0 flex-1 rounded-control border-[1.5px] border-line-field bg-layer-card px-3 text-body outline-none placeholder:text-foreground-hint focus:shadow-focus"
              />
              <Button variant="outline" size="compact" disabled={busy || !api} onClick={() => void probe()}>
                探测
              </Button>
            </div>
            {probeResult ? (
              <output className="block">
                <Caption>{probeResult}</Caption>
              </output>
            ) : null}
          </div>
        </DialogBody>
        <DialogFooter>
          <Button variant="primary" onClick={() => onOpenChange(false)}>
            完成
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

export function MembersWorkspace({ memberId }: { memberId?: string }) {
  const { navigate } = useNavigation();
  const { api, connecting, reconnect } = useResolvedClient();
  const toast = useToast();
  const [members, setMembers] = useState<MemberSummary[]>([]);
  const [roleTemplates, setRoleTemplates] = useState<RoleTemplateSummary[]>([]);
  const [invitations, setInvitations] = useState<InvitationSummary[]>([]);
  const [devices, setDevices] = useState<PairedDeviceSummary[]>([]);
  const [projects, setProjects] = useState<ProjectSummary[]>([]);
  const [loaded, setLoaded] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [filter, setFilter] = useState<"all" | "people" | "assistants">("all");
  const [query, setQuery] = useState("");
  const [inviteOpen, setInviteOpen] = useState(false);
  const [lanOpen, setLanOpen] = useState(false);
  const [revokeTarget, setRevokeTarget] = useState<MemberSummary | null>(null);
  const [receipt, setReceipt] = useState<RevocationReceipt | null>(null);

  const load = useCallback(async () => {
    if (!api) return;
    setError(null);
    try {
      const [memberData, invitationData, deviceData, projectData] = await Promise.all([
        api.listMembers(),
        api.listInvitations(),
        api.listDevices(),
        api.listProjects(),
      ]);
      setMembers(memberData.members);
      setRoleTemplates(memberData.role_templates);
      setInvitations(invitationData.invitations);
      setDevices(deviceData.devices);
      setProjects(projectData.projects);
    } catch (err) {
      setError(errorText(err));
    } finally {
      setLoaded(true);
    }
  }, [api]);

  useEffect(() => {
    setLoaded(false);
    if (!api) return;
    void load();
  }, [api, load]);

  const counts = useMemo(
    () => ({
      all: members.length,
      people: members.filter((member) => member.kind === "human").length,
      assistants: members.filter((member) => member.kind !== "human").length,
    }),
    [members],
  );
  const onlineCount = members.filter((member) => member.online && !member.disabled).length;
  const aiCount = members.filter((member) => member.kind === "ai").length;
  const selfId = api?.sessionUser?.id ?? null;

  const selected = members.find((member) => member.id === memberId) ?? null;
  const visible = members.filter((member) => {
    if (filter === "people" && member.kind !== "human") return false;
    if (filter === "assistants" && member.kind === "human") return false;
    const needle = query.trim().toLowerCase();
    if (needle && !`${member.display_name} ${member.email} ${roleLabel(member)}`.toLowerCase().includes(needle)) return false;
    return true;
  });

  const disableMember = async (member: MemberSummary) => {
    if (!api) return;
    setBusy(true);
    try {
      const result = await api.disableMember(member.id);
      setReceipt(result);
      toast.success(`已停用 ${member.display_name || member.email}`, {
        description: `撤销 ${result.sessions_revoked} 个会话 · ${result.devices_revoked ?? 0} 台配对设备 · 清理 ${result.cache_cleared} 条检索缓存。`,
      });
      await load();
    } catch (err) {
      toast.error("停用未完成", { description: errorText(err) });
    } finally {
      setBusy(false);
    }
  };

  const ensureWorkspace = async (member: MemberSummary) => {
    if (!api) return;
    setBusy(true);
    try {
      await api.ensureMemberWorkspace(member.id);
      toast.success("已建立私有空间与提交箱", { description: member.display_name || member.email });
      await load();
    } catch (err) {
      toast.error("建立私有空间未完成", { description: errorText(err) });
    } finally {
      setBusy(false);
    }
  };

  const revokeGrant = async (member: MemberSummary, datasetName: string, datasetId: string) => {
    if (!api) return;
    setBusy(true);
    try {
      const result = await api.revokeDatasetGrant(datasetId, member.id);
      setReceipt(result);
      toast.success(`已撤销「${datasetName}」授权`, {
        description: result.revoked
          ? "已立即清理旧会话、配对设备与检索缓存。"
          : "该授权不存在或已经撤销，未重复变更版本。",
      });
      await load();
    } catch (err) {
      toast.error("撤销授权未完成", { description: errorText(err) });
    } finally {
      setBusy(false);
    }
  };

  const revokeInvitation = async (invitation: InvitationSummary) => {
    if (!api) return;
    setBusy(true);
    try {
      const result = await api.revokeInvitation(invitation.id);
      toast.success("邀请已撤销", { description: `状态：${INVITATION_STATUS[result.status] ?? result.status}` });
      await load();
    } catch (err) {
      toast.error("撤销邀请未完成", { description: errorText(err) });
    } finally {
      setBusy(false);
    }
  };

  const revokeDevice = async (device: PairedDeviceSummary) => {
    if (!api) return;
    setBusy(true);
    try {
      await api.revokeDevice(device.id);
      toast.success("配对设备已撤销", { description: "该设备的下一次请求将被拒绝。" });
      await load();
    } catch (err) {
      toast.error("撤销设备未完成", { description: errorText(err) });
    } finally {
      setBusy(false);
    }
  };

  const activeInvitations = invitations.filter((item) => item.status === "active");

  return (
    <Shell
      panel={
        selected ? (
          <MemberDetailPanel
            key={selected.id}
            member={selected}
            selfId={selfId}
            busy={busy}
            projects={projects}
            roleTemplates={roleTemplates}
            onClose={() => navigate("members")}
            onDisable={() => setRevokeTarget(selected)}
            onEnsureWorkspace={() => void ensureWorkspace(selected)}
            onRevokeGrant={(name, id) => void revokeGrant(selected, name, id)}
          />
        ) : undefined
      }
      panelClassName="w-[392px]"
    >
      <Panel edge="inset" className="flex size-full min-h-0 flex-1 flex-col bg-layer-canvas">
        <header className="shrink-0 border-b border-line-hairline bg-layer-canvas">
          <div className="mx-auto flex w-full max-w-[1480px] flex-wrap items-center gap-2.5 px-6 pt-4 pb-3">
            <PanelHeaderIcon>
              <Users />
            </PanelHeaderIcon>
            <div className="flex min-w-0 flex-wrap items-baseline gap-x-3 gap-y-0.5">
              <h1 className="m-0 font-sans text-headline text-foreground">成员与权限</h1>
              <Meta>
                {onlineCount} 位在线 · {counts.people} 位人员 · {aiCount} 个 AI 服务身份
              </Meta>
            </div>
            <div className="ms-auto flex items-center gap-2">
              <Button variant="outline" size="compact" disabled={!api || busy} onClick={() => void load()}>
                {loaded && connecting ? <Loader2 className="animate-spin" /> : <RefreshCw />}
                刷新
              </Button>
              <Button variant="outline" size="compact" disabled={!api} onClick={() => setLanOpen(true)}>
                <Network />
                局域网协作
              </Button>
            </div>
          </div>
        </header>

        <div className="shrink-0 border-b border-line-hairline bg-layer-canvas">
          <div className="mx-auto flex w-full max-w-[1480px] flex-wrap items-center gap-2 px-6 py-1.5">
            <SegmentedControl
              aria-label="成员范围"
              value={filter}
              onValueChange={(value) => setFilter(value as typeof filter)}
              className="shrink-0"
            >
              <SegmentedControlItem value="all">
                <SegmentedControlLabel>全部</SegmentedControlLabel>
                <SegmentedControlCount>{counts.all}</SegmentedControlCount>
              </SegmentedControlItem>
              <SegmentedControlItem value="people">
                <SegmentedControlLabel>人员</SegmentedControlLabel>
                <SegmentedControlCount>{counts.people}</SegmentedControlCount>
              </SegmentedControlItem>
              <SegmentedControlItem value="assistants">
                <SegmentedControlLabel>AI 与服务</SegmentedControlLabel>
                <SegmentedControlCount>{counts.assistants}</SegmentedControlCount>
              </SegmentedControlItem>
            </SegmentedControl>
            <SearchField value={query} onChange={setQuery} placeholder="搜索成员" className="min-w-[200px] flex-1" />
            <Button variant="primary" disabled={!api} onClick={() => setInviteOpen(true)} className="shrink-0">
              <UserPlus />
              邀请成员
            </Button>
          </div>
        </div>

        <PanelBody>
          <PanelScrollViewport>
            <PanelScrollContent className="mx-auto grid w-full max-w-[1480px] content-start gap-5 px-6 py-5">
              {error ? (
                <div role="alert" className="flex flex-wrap items-center gap-2 rounded-container border border-danger-400 bg-layer-card p-3 text-footnote">
                  <span className="min-w-0 flex-1">{error}</span>
                  <Button variant="outline" size="compact" onClick={() => void reconnect()}>
                    重试连接
                  </Button>
                </div>
              ) : null}

              {receipt ? <ReceiptCard receipt={receipt} onDismiss={() => setReceipt(null)} /> : null}

              {connecting && !loaded ? (
                <div className="flex items-center justify-center gap-2 rounded-container border border-line-hairline bg-layer-card px-6 py-14">
                  <Loader2 className="size-4 animate-spin" aria-hidden />
                  <Caption>正在读取成员与权限…</Caption>
                </div>
              ) : !api && !loaded ? (
                <div className="grid place-items-center gap-2 rounded-container border border-dashed border-line-seam px-6 py-14 text-center">
                  <Text.Sans size="small" className="font-bold">核心服务未连接</Text.Sans>
                  <Caption>无法读取真实成员、邀请或撤权状态，不展示静态演示数据。</Caption>
                  <Button variant="outline" size="compact" onClick={() => void reconnect()}>
                    重试连接
                  </Button>
                </div>
              ) : (
                <div className="grid gap-4 md:grid-cols-2">
                  {visible.map((member) => {
                    const isSelected = member.id === memberId;
                    const grantCount = member.datasets.filter((scope) => scope.source === "grant").length;
                    return (
                      <article
                        key={member.id}
                        className={`grid gap-3 rounded-container border p-4 transition-colors ${
                          isSelected
                            ? "border-sticker-ink bg-fill-medium"
                            : "border-line-hairline bg-layer-card hover:bg-fill-subtle"
                        }`}
                      >
                        <div className="flex items-start gap-3">
                          <MemberAvatar member={member} size="lg" />
                          <div className="min-w-0 flex-1">
                            <div className="flex flex-wrap items-center gap-2">
                              <Text.Sans size="body" className="font-bold">
                                {member.display_name || member.email}
                              </Text.Sans>
                              <ToneBadge tone={roleTone(member)}>{roleLabel(member)}</ToneBadge>
                              {member.disabled ? <ToneBadge tone="danger">已停用</ToneBadge> : null}
                              {selfId === member.id ? <ToneBadge tone="information">当前账号</ToneBadge> : null}
                            </div>
                            <Caption className="block">{member.email}</Caption>
                            <Meta>
                              权限版本 v{member.permission_version} · {member.disabled ? "已停用" : member.online ? "在线" : "离线"}
                            </Meta>
                          </div>
                        </div>
                        <div className="flex flex-wrap gap-1.5">
                          <Badge appearance="outline" variant="muted">
                            {grantCount} 项项目授权
                          </Badge>
                          {member.kind === "human" && !member.is_owner ? (
                            <>
                              <Badge appearance="outline" variant={member.private_space_ready ? "default" : "muted"}>
                                私有空间 {member.private_space_ready ? "已建立" : "未建立"}
                              </Badge>
                              <Badge appearance="outline" variant={member.inbox_ready ? "default" : "muted"}>
                                提交箱 {member.inbox_ready ? "已建立" : "未建立"}
                              </Badge>
                            </>
                          ) : null}
                          {member.kind === "ai" ? (
                            <Badge appearance="outline" variant="muted">
                              AI 服务身份
                            </Badge>
                          ) : null}
                        </div>
                        <div className="flex flex-wrap items-center gap-2 border-t border-line-hairline pt-3">
                          <Button variant="outline" size="compact" onClick={() => navigate(`members?member=${member.id}`)}>
                            查看权限与回执
                          </Button>
                          {!member.is_owner && selfId !== member.id && !member.disabled ? (
                            <Button variant="ghost" size="compact" disabled={busy} onClick={() => setRevokeTarget(member)}>
                              <Lock />
                              停用并撤销访问
                            </Button>
                          ) : null}
                          <Meta className="ms-auto">{member.devices.length} 台配对设备</Meta>
                        </div>
                      </article>
                    );
                  })}
                  {visible.length === 0 ? (
                    <div className="grid place-items-center gap-2 rounded-container border border-dashed border-line-seam px-6 py-14 text-center md:col-span-2">
                      <Text.Sans size="small" className="font-bold">
                        {members.length === 0 ? "尚无成员" : "没有符合条件的身份"}
                      </Text.Sans>
                      <Caption>
                        {members.length === 0 ? "所有者可通过「邀请成员」生成一次性邀请码添加成员。" : "换个关键词，或把范围切回「全部」。"}
                      </Caption>
                    </div>
                  ) : null}
                </div>
              )}

              <section className="grid gap-2">
                <SectionLabel>角色模板与具体权限</SectionLabel>
                <div className="overflow-hidden rounded-container border border-line-hairline bg-layer-card">
                  {roleTemplates.length > 0 ? (
                    <TableScroll>
                      <Table>
                        <TableHeader>
                          <TableRow>
                            <TableHead>角色模板</TableHead>
                            <TableHead>读</TableHead>
                            <TableHead>写</TableHead>
                            <TableHead>删除</TableHead>
                            <TableHead>共享</TableHead>
                          </TableRow>
                        </TableHeader>
                        <TableBody>
                          {roleTemplates.map((role) => (
                            <TableRow key={role.name}>
                              <TableCell className="whitespace-nowrap">
                                <span className="font-medium">{ROLE_LABELS[role.name] ?? role.name}</span>
                                <Meta className="ms-2">{role.name}</Meta>
                              </TableCell>
                              {PERMISSIONS.map((permission) => {
                                const on = permissionAllowed(role.permissions, permission);
                                return (
                                  <TableCell key={permission}>
                                    <span className={on ? "inline-flex items-center gap-1" : undefined}>
                                      {on ? (
                                        <>
                                          <Check className="size-3.5" aria-hidden />
                                          允许
                                        </>
                                      ) : (
                                        <Caption>不可</Caption>
                                      )}
                                    </span>
                                  </TableCell>
                                );
                              })}
                            </TableRow>
                          ))}
                        </TableBody>
                      </Table>
                    </TableScroll>
                  ) : (
                    <TableScroll>
                      <Table>
                        <TableHeader>
                          <TableRow>
                            <TableHead>角色模板</TableHead>
                            <TableHead>默认可以做</TableHead>
                            <TableHead>默认不可以做</TableHead>
                            <TableHead>说明</TableHead>
                          </TableRow>
                        </TableHeader>
                        <TableBody>
                          {ROLE_TEMPLATE_DOC.map((row) => (
                            <TableRow key={row.role}>
                              <TableCell className="whitespace-nowrap">
                                <span className="inline-flex items-center gap-1.5 font-medium">
                                  {row.role === "AI 服务身份" ? (
                                    <Bot className="size-3.5" aria-hidden />
                                  ) : row.role === "所有者" ? (
                                    <ShieldCheck className="size-3.5" aria-hidden />
                                  ) : (
                                    <Users className="size-3.5" aria-hidden />
                                  )}
                                  {row.role}
                                </span>
                              </TableCell>
                              <TableCell>{row.can}</TableCell>
                              <TableCell>{row.cannot}</TableCell>
                              <TableCell>
                                <Caption>{row.note}</Caption>
                              </TableCell>
                            </TableRow>
                          ))}
                        </TableBody>
                      </Table>
                    </TableScroll>
                  )}
                </div>
                <div className="flex flex-wrap items-center gap-x-4 gap-y-1 pt-1">
                  <span className="inline-flex items-center gap-1.5">
                    <ShieldAlert className="size-3.5 text-foreground-hint" aria-hidden />
                    <Caption>角色只是模板；界面隐藏按钮不算授权，实际权限在服务端与检索 ACL 双重校验。</Caption>
                  </span>
                  <span className="inline-flex items-center gap-1.5">
                    <Lock className="size-3.5 text-foreground-hint" aria-hidden />
                    <Caption>
                      单篇任务快照 <Code>task_input</Code> 是安全边界，NodeSet 只用于检索过滤。
                    </Caption>
                  </span>
                </div>
              </section>

              <section className="grid gap-3 lg:grid-cols-2">
                <div className="grid content-start gap-2">
                  <SectionLabel>邀请记录</SectionLabel>
                  <div className="overflow-hidden rounded-container border border-line-hairline bg-layer-card">
                    {invitations.length === 0 ? (
                      <div className="px-4 py-8 text-center">
                        <Caption>尚无邀请记录。</Caption>
                      </div>
                    ) : (
                      invitations.map((invitation) => (
                        <div
                          key={invitation.id}
                          className="flex flex-wrap items-center justify-between gap-2 border-b border-line-hairline px-4 py-3 last:border-b-0"
                        >
                          <div className="grid min-w-0 gap-0.5">
                            <Text.Sans size="caption" className="font-bold">
                              {`${KIND_LABELS[invitation.kind] ?? invitation.kind} · ${invitation.email}`}
                            </Text.Sans>
                            <Meta>
                              {`${INVITATION_STATUS[invitation.status] ?? invitation.status} · 到期 ${formatDateTime(invitation.expires_at)}${
                                invitation.role_template ? ` · 模板 ${ROLE_LABELS[invitation.role_template] ?? invitation.role_template}` : ""
                              }`}
                            </Meta>
                          </div>
                          {invitation.status === "active" ? (
                            <Button variant="ghost" size="compact" disabled={busy} onClick={() => void revokeInvitation(invitation)}>
                              撤销邀请
                            </Button>
                          ) : null}
                        </div>
                      ))
                    )}
                  </div>
                  {activeInvitations.length > 0 ? (
                    <Meta>{`${activeInvitations.length} 个邀请仍有效；邀请码只在生成时显示一次。`}</Meta>
                  ) : null}
                </div>

                <div className="grid content-start gap-2">
                  <SectionLabel>配对设备</SectionLabel>
                  <div className="overflow-hidden rounded-container border border-line-hairline bg-layer-card">
                    {devices.length === 0 ? (
                      <div className="px-4 py-8 text-center">
                        <Caption>尚无配对设备。</Caption>
                      </div>
                    ) : (
                      devices.map((device) => (
                        <div
                          key={device.id}
                          className="flex flex-wrap items-center justify-between gap-2 border-b border-line-hairline px-4 py-3 last:border-b-0"
                        >
                          <div className="grid min-w-0 gap-0.5">
                            <Text.Sans size="caption" className="font-bold">
                              {`${device.device_name} · ${DEVICE_STATUS[device.status] ?? device.status}`}
                            </Text.Sans>
                            <Meta>
                              {`最近活动 ${formatDateTime(device.last_seen_at)} · 成员 ${device.user_id.slice(0, 8)}`}
                            </Meta>
                          </div>
                          {device.status === "active" ? (
                            <Button variant="ghost" size="compact" disabled={busy} onClick={() => void revokeDevice(device)}>
                              撤销设备
                            </Button>
                          ) : null}
                        </div>
                      ))
                    )}
                  </div>
                </div>
              </section>
            </PanelScrollContent>
          </PanelScrollViewport>
        </PanelBody>
      </Panel>

      <InviteDialog
        open={inviteOpen}
        onOpenChange={setInviteOpen}
        projects={projects}
        roleTemplates={roleTemplates}
        onCreated={() => void load()}
      />
      <LanDialog open={lanOpen} onOpenChange={setLanOpen} />

      <Dialog open={Boolean(revokeTarget)} onOpenChange={(open) => !open && setRevokeTarget(null)}>
        <DialogContent size="md">
          <DialogHeader>
            <DialogTitle>停用 {revokeTarget?.display_name || revokeTarget?.email} 并撤销全部访问？</DialogTitle>
            <DialogClose />
          </DialogHeader>
          <DialogBody className="grid gap-3">
            <DialogDescription>
              {helperText("停用立即生效，不能撤回；重新启用需要重新建立权限版本，已暂停的任务不会自动重开。", {
                why: "consequence",
                about: "members",
              })}
            </DialogDescription>
            <ul className="m-0 grid list-disc gap-1.5 ps-5 text-subhead">
              <li>
                <span className="font-medium">新访问已阻止</span>：服务端与检索 ACL 同时拒绝之后的读取请求。
              </li>
              <li>
                <span className="font-medium">活动任务已暂停</span>：保留检查点，等待你决定是否恢复。
              </li>
              <li>
                <span className="font-medium">历史缓存已清理</span>：相关会话检索缓存失效。
              </li>
            </ul>
            <div className="flex items-start gap-2 rounded-control border border-line-hairline bg-fill-subtle p-3">
              <Lock className="mt-0.5 size-4 shrink-0 text-foreground-hint" aria-hidden />
              <Caption>停用后会把服务端返回的真实撤权回执显示在成员页顶部。</Caption>
            </div>
          </DialogBody>
          <DialogFooter>
            <Button variant="ghost" onClick={() => setRevokeTarget(null)}>
              取消
            </Button>
            <Button
              variant="danger"
              disabled={busy}
              onClick={() => {
                const target = revokeTarget;
                setRevokeTarget(null);
                if (target) void disableMember(target);
              }}
            >
              确认停用并生成回执
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </Shell>
  );
}