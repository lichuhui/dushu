import { useCallback, useEffect, useMemo, useState } from "react";
import type { ReactNode } from "react";
import {
  Brain,
  CheckSquare,
  CornerDownLeft,
  FileText,
  FolderClosed,
  Lock,
  MessagesSquare,
  Search,
  Settings,
  Users,
} from "lucide-react";
import {
  Dialog,
  DialogBody,
  DialogClose,
  DialogContent,
  DialogHeader,
  DialogTitle,
  IconTile,
  Kbd,
  ScrollArea,
  Text,
  useToast,
} from "@botiverse/raft-ui";
import type {
  DocumentSummary,
  MemberSummary,
  MemoryEntry,
  ProjectSummary,
  TaskSummary,
} from "@/lib/api";
import {
  errorText,
  taskStatusLabel,
  taskTypeLabel,
  useResolvedClient,
  type ClientProp,
} from "@/lib/live";
import { useNavigation } from "@/lib/router";
import { Caption, Meta } from "@/ui/Text";

type SearchGroup = "任务" | "项目与资料" | "成员" | "记忆" | "页面";

export type SearchEntry = {
  group: SearchGroup;
  title: string;
  subtitle: string;
  href: string;
  icon: ReactNode;
  keywords: string;
};

/** Real records the global search is built from; every list is fetched from the core service. */
export type SearchSource = {
  projects: ProjectSummary[];
  documents: (DocumentSummary & { dataset_name?: string; project_name?: string })[];
  tasks: TaskSummary[];
  members: MemberSummary[];
  memories: MemoryEntry[];
};

export const EMPTY_SEARCH_SOURCE: SearchSource = {
  projects: [],
  documents: [],
  tasks: [],
  members: [],
  memories: [],
};

const PAGE_ENTRIES: SearchEntry[] = [
  {
    group: "页面",
    title: "对话",
    subtitle: "向本地资料提问并查看引用",
    href: "chat",
    icon: <MessagesSquare />,
    keywords: "duihua chat 对话 问答 提问",
  },
  {
    group: "页面",
    title: "收件箱",
    subtitle: "任务通知与待处理提醒",
    href: "inbox",
    icon: <CheckSquare />,
    keywords: "shouxinxiang inbox 收件箱 通知 提醒",
  },
  {
    group: "页面",
    title: "任务",
    subtitle: "任务列表、复核与委派",
    href: "tasks",
    icon: <CheckSquare />,
    keywords: "renwu tasks 任务 复核 委派",
  },
  {
    group: "页面",
    title: "项目与资料",
    subtitle: "项目、数据集与文档导入",
    href: "projects",
    icon: <FolderClosed />,
    keywords: "xiangmu ziliao projects 项目 资料 文档",
  },
  {
    group: "页面",
    title: "记忆",
    subtitle: "记忆条目、冲突与校正",
    href: "memory",
    icon: <Brain />,
    keywords: "jiyi memory 记忆 偏好 冲突",
  },
  {
    group: "页面",
    title: "成员与权限",
    subtitle: "本机账号、成员与数据集权限",
    href: "members",
    icon: <Users />,
    keywords: "chengyuan members 成员 权限",
  },
  {
    group: "页面",
    title: "模型与隐私",
    subtitle: "云端路由、数据分级、授权记录与日志策略",
    href: "privacy",
    icon: <Lock />,
    keywords: "moxing yinsi 隐私 模型 云端 授权",
  },
  {
    group: "页面",
    title: "设置与备份",
    subtitle: "存储位置、更新、备份与恢复",
    href: "settings?section=backup",
    icon: <Settings />,
    keywords: "shezhi beifen 设置 备份 恢复",
  },
];

const DOCUMENT_STATUS_LABEL: Record<string, string> = {
  ready: "已就绪",
  queued: "排队中",
  processing: "处理中",
  importing: "导入中",
  failed: "处理失败",
  deleted: "已删除",
};

const MEMORY_KIND_LABEL: Record<string, string> = {
  decision: "决定",
  preference: "偏好",
  event: "事件",
  task: "任务",
  fact: "事实",
};

const MEMORY_STATUS_LABEL: Record<string, string> = {
  current: "生效中",
  superseded: "已被替代",
  disputed: "存在冲突",
};

/** Turn live records into searchable entries; nothing here is demo data. */
export function buildSearchEntries(source: SearchSource): SearchEntry[] {
  const entries: SearchEntry[] = [];
  for (const task of source.tasks) {
    const scope = task.project_name || task.dataset_name || "";
    entries.push({
      group: "任务",
      title: task.title,
      subtitle: `${taskStatusLabel(task.status)} · ${taskTypeLabel(task.task_type)}`,
      href: `tasks?task=${encodeURIComponent(task.id)}`,
      icon: <CheckSquare />,
      keywords: `${task.id} ${task.title} ${scope} 任务 复核 委派`,
    });
  }
  for (const project of source.projects) {
    entries.push({
      group: "项目与资料",
      title: project.name,
      subtitle: `私有项目 · ${project.datasets.length} 个数据集`,
      href: `projects?project=${encodeURIComponent(project.id)}`,
      icon: <FolderClosed />,
      keywords: `${project.name} 项目`,
    });
  }
  for (const doc of source.documents) {
    const title = doc.title || doc.original_filename;
    entries.push({
      group: "项目与资料",
      title,
      subtitle: `${doc.dataset_name ?? "资料"} · ${DOCUMENT_STATUS_LABEL[doc.status] ?? doc.status} · ${doc.data_class}`,
      href: `projects?doc=${encodeURIComponent(doc.id)}`,
      icon: <FileText />,
      keywords: `${title} ${doc.original_filename} ${doc.dataset_name ?? ""} ${doc.data_class} 资料 文档`,
    });
  }
  for (const member of source.members) {
    entries.push({
      group: "成员",
      title: member.display_name || member.email,
      subtitle: `${member.is_owner ? "所有者" : member.kind === "human" ? "成员" : "搭档"} · ${member.email}`,
      href: `members?member=${encodeURIComponent(member.id)}`,
      icon: <Users />,
      keywords: `${member.display_name} ${member.email} 成员 账号 权限`,
    });
  }
  for (const memory of source.memories) {
    const kind = MEMORY_KIND_LABEL[memory.kind] ?? memory.kind;
    const status = MEMORY_STATUS_LABEL[memory.status] ?? memory.status;
    entries.push({
      group: "记忆",
      title: memory.text,
      subtitle: `${kind} · ${status}${memory.project_name ? ` · 项目 ${memory.project_name}` : ""}`,
      href: "memory",
      icon: <Brain />,
      keywords: `${memory.text} ${kind} ${memory.project_name ?? ""} 记忆`,
    });
  }
  entries.push(...PAGE_ENTRIES);
  return entries;
}

const GROUP_ORDER: SearchGroup[] = ["任务", "项目与资料", "成员", "记忆", "页面"];

export function SearchDialog({
  open,
  onOpenChange,
  client,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  client?: ClientProp;
}) {
  const { navigate } = useNavigation();
  const toast = useToast();
  const { api, connecting, reconnect } = useResolvedClient(client);
  const [query, setQuery] = useState("");
  const [source, setSource] = useState<SearchSource>(EMPTY_SEARCH_SOURCE);
  const [loading, setLoading] = useState(false);
  const [loadError, setLoadError] = useState<string | null>(null);

  const load = useCallback(async () => {
    if (!api) return;
    setLoading(true);
    setLoadError(null);
    try {
      const [projectsRes, tasksRes, membersRes, memoriesRes] = await Promise.all([
        api.listProjects().catch(() => ({ projects: [] as ProjectSummary[] })),
        api.listTasks().catch(() => ({ tasks: [] as TaskSummary[] })),
        // Members are owner-only; a member simply sees no member results.
        api.listMembers().catch(() => ({ members: [] as MemberSummary[] })),
        api.listMemoryEntries().catch(() => ({ entries: [] as MemoryEntry[] })),
      ]);
      const documentLists = await Promise.all(
        projectsRes.projects.flatMap((project) =>
          project.datasets.map(async (dataset) => {
            const res = await api.listDocuments(dataset.id).catch(() => ({ documents: [] }));
            return res.documents.map((doc) => ({
              ...doc,
              dataset_name: dataset.display_name,
              project_name: project.name,
            }));
          }),
        ),
      );
      setSource({
        projects: projectsRes.projects,
        documents: documentLists.flat(),
        tasks: tasksRes.tasks,
        members: membersRes.members,
        memories: memoriesRes.entries,
      });
    } catch (error) {
      setLoadError(errorText(error));
    } finally {
      setLoading(false);
    }
  }, [api]);

  const entries = useMemo(() => buildSearchEntries(source), [source]);

  useEffect(() => {
    if (!open) {
      setQuery("");
      return;
    }
    void load();
  }, [open, load]);

  const results = useMemo(() => {
    const q = query.trim().toLowerCase();
    const matched = q
      ? entries.filter((entry) =>
          `${entry.title} ${entry.subtitle} ${entry.keywords}`.toLowerCase().includes(q),
        )
      : entries.filter((entry) => entry.group !== "页面").slice(0, 8).concat(
          PAGE_ENTRIES.slice(0, 4),
        );
    return GROUP_ORDER.map((group) => ({
      group,
      items: matched.filter((entry) => entry.group === group),
    })).filter((section) => section.items.length > 0);
  }, [entries, query]);

  const openEntry = (entry: SearchEntry) => {
    onOpenChange(false);
    navigate(entry.href);
  };

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent size="lg" placement="top">
        <DialogHeader>
          <DialogTitle>搜索</DialogTitle>
          <DialogClose />
        </DialogHeader>
        <DialogBody className="grid gap-3">
          <div className="flex items-center gap-2 rounded-control border-[1.5px] border-line-field bg-layer-card px-3 focus-within:shadow-focus">
            <Search className="size-[18px] shrink-0 text-foreground-hint" aria-hidden />
            <input
              // oxlint-disable-next-line jsx-a11y/no-autofocus -- 打开搜索对话框时聚焦输入框是预期行为
              autoFocus
              value={query}
              onChange={(event) => setQuery(event.target.value)}
              onKeyDown={(event) => {
                if (event.key === "Enter" && results[0]?.items[0]) {
                  openEntry(results[0].items[0]);
                }
              }}
              aria-label="搜索牍枢内容"
              placeholder="搜索任务、项目、资料、成员或记忆…"
              className="h-9 min-w-0 flex-1 border-0 bg-transparent px-0 text-body text-foreground outline-none placeholder:text-foreground-hint"
            />
            <Kbd>Esc</Kbd>
          </div>

          <ScrollArea className="max-h-[min(56vh,460px)]" contentClassName="grid content-start gap-3 pe-0.5">
            {!api ? (
              <div className="grid justify-items-center gap-2 px-4 py-10 text-center">
                <Text.Sans size="small" className="font-bold">
                  {connecting ? "正在连接本地核心服务…" : "尚未连接本地核心服务"}
                </Text.Sans>
                {!connecting ? (
                  <>
                    <Caption>连接成功后即可搜索本机空间里的任务、资料与成员。</Caption>
                    <button
                      type="button"
                      className="text-caption font-medium text-foreground underline underline-offset-2 hover:no-underline"
                      onClick={() => void reconnect()}
                    >
                      重新连接
                    </button>
                  </>
                ) : null}
              </div>
            ) : results.length === 0 ? (
              <div className="grid justify-items-center gap-1 px-4 py-10 text-center">
                <Text.Sans size="small" className="font-bold">
                  {loading ? "正在读取本机空间内容…" : loadError ? "暂时无法读取本机空间内容" : `没有找到「${query}」`}
                </Text.Sans>
                <Caption>
                  {loadError ?? (loading ? "稍等片刻，正在读取任务、项目与资料。" : "换个关键词试试，或直接搜索页面名称。")}
                </Caption>
              </div>
            ) : (
              results.map((section) => (
                <div key={section.group} className="grid gap-0.5">
                  <Meta className="px-2 pb-1">
                    {section.group}
                  </Meta>
                  {section.items.map((entry) => (
                    <button
                      key={entry.href + entry.title}
                      type="button"
                      onClick={() => openEntry(entry)}
                      className="flex w-full items-center gap-3 rounded-control px-2 py-2 text-left hover:bg-fill-medium focus-visible:shadow-focus focus-visible:outline-none"
                    >
                      <IconTile size="sm" aria-hidden>
                        {entry.icon}
                      </IconTile>
                      <span className="min-w-0 flex-1">
                        <Text.Sans size="small" className="block truncate font-bold">
                          {entry.title}
                        </Text.Sans>
                        <Caption className="block truncate">
                          {entry.subtitle}
                        </Caption>
                      </span>
                      <CornerDownLeft className="size-4 shrink-0 text-foreground-hint" aria-hidden />
                    </button>
                  ))}
                </div>
              ))
            )}
          </ScrollArea>
          <div className="flex items-center justify-between border-t border-line-hairline pt-2">
            <Caption>
              只搜索你有权访问的项目与资料
            </Caption>
            <button
              type="button"
              className="text-caption font-medium text-foreground underline underline-offset-2 hover:no-underline"
              onClick={() => {
                onOpenChange(false);
                toast.info("搜索只覆盖已授权范围", {
                  description: "未授权项目、L3 资料与已删除条目的内容不会出现在结果里。",
                });
              }}
            >
              搜索范围说明
            </button>
          </div>
        </DialogBody>
      </DialogContent>
    </Dialog>
  );
}