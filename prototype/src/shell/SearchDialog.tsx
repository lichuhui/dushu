import { useEffect, useMemo, useState } from "react";
import type { ReactNode } from "react";
import {
  Brain,
  CheckSquare,
  CornerDownLeft,
  FileText,
  FolderClosed,
  Lock,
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
import { useNavigation } from "@/lib/router";
import { Caption, Meta } from "@/ui/Text";

type SearchEntry = {
  group: "任务" | "项目与资料" | "成员" | "记忆" | "页面";
  title: string;
  subtitle: string;
  href: string;
  icon: ReactNode;
  keywords: string;
};

const ENTRIES: SearchEntry[] = [
  {
    group: "任务",
    title: "核对《青岚山居改造方案 V3》",
    subtitle: "T-2026-0142 · 待我复核 · 5 条问题",
    href: "tasks?task=T-2026-0142",
    icon: <CheckSquare />,
    keywords: "hedui qinglan fangan v3 核对 复核 任务",
  },
  {
    group: "任务",
    title: "补充《消防指引》正式版全文",
    subtitle: "T-2026-0145 · 需补充资料",
    href: "tasks?task=T-2026-0145&view=supplement",
    icon: <CheckSquare />,
    keywords: "xiaofang zhiyin 补充资料 消防",
  },
  {
    group: "任务",
    title: "汇总 12 月客户访谈的共性诉求",
    subtitle: "T-2026-0141 · 待我复核",
    href: "tasks?task=T-2026-0141",
    icon: <CheckSquare />,
    keywords: "fangtan 客户访谈 汇总",
  },
  {
    group: "项目与资料",
    title: "青岚山居改造",
    subtitle: "私有项目 · ds_qinglan · 6 份资料",
    href: "projects?project=qinglan",
    icon: <FolderClosed />,
    keywords: "qinglan 青岚 山居 项目",
  },
  {
    group: "项目与资料",
    title: "青岚山居改造方案 V3",
    subtitle: "文稿 · 已就绪 · sha 9f2a41c7…",
    href: "projects?doc=doc-plan-v3",
    icon: <FileText />,
    keywords: "fangan v3 方案 资料 文档",
  },
  {
    group: "项目与资料",
    title: "预算明细表 V2",
    subtitle: "表格 · 已就绪 · 合计 121.60 万元",
    href: "projects?doc=doc-budget-v2",
    icon: <FileText />,
    keywords: "yusuan 预算 明细表 v2",
  },
  {
    group: "成员",
    title: "周遥",
    subtitle: "提交助理 · 内置模型 Qwen3-14B（本地）",
    href: "members?member=zhouyao",
    icon: <Users />,
    keywords: "zhouyao 周遥 助理 agent",
  },
  {
    group: "成员",
    title: "许安",
    subtitle: "成员 · 季度复盘 可更新",
    href: "members?member=xu",
    icon: <Users />,
    keywords: "xuan 许安 成员",
  },
  {
    group: "记忆",
    title: "青岚山居改造的预算口径以《预算明细表 V2》为准",
    subtitle: "事实 · 生效中 · 项目 青岚山居改造",
    href: "memory?view=long",
    icon: <Brain />,
    keywords: "jiyi 记忆 预算 口径",
  },
  {
    group: "记忆",
    title: "施工周期：90 天还是 92 天？",
    subtitle: "冲突 · 待裁决",
    href: "memory?view=conflicts",
    icon: <Brain />,
    keywords: "chongtu 冲突 工期 施工周期",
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

const GROUP_ORDER: SearchEntry["group"][] = ["任务", "项目与资料", "成员", "记忆", "页面"];

export function SearchDialog({
  open,
  onOpenChange,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
}) {
  const { navigate } = useNavigation();
  const toast = useToast();
  const [query, setQuery] = useState("");

  useEffect(() => {
    if (!open) setQuery("");
  }, [open]);

  const results = useMemo(() => {
    const q = query.trim().toLowerCase();
    const matched = q
      ? ENTRIES.filter((entry) =>
          `${entry.title} ${entry.subtitle} ${entry.keywords}`.toLowerCase().includes(q),
        )
      : ENTRIES.slice(0, 8);
    return GROUP_ORDER.map((group) => ({
      group,
      items: matched.filter((entry) => entry.group === group),
    })).filter((section) => section.items.length > 0);
  }, [query]);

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
            {results.length === 0 ? (
              <div className="grid justify-items-center gap-1 px-4 py-10 text-center">
                <Text.Sans size="small" className="font-bold">
                  没有找到「{query}」
                </Text.Sans>
                <Caption>
                  换个关键词试试，例如「方案」「复核」「预算」。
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
