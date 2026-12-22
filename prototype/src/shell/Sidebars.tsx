import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import type { ComponentProps, ReactNode } from "react";
import {
  closestCenter,
  DndContext,
  MeasuringStrategy,
  pointerWithin,
  useDroppable,
} from "@dnd-kit/core";
import type { CollisionDetection } from "@dnd-kit/core";
import { SortableContext, useSortable } from "@dnd-kit/sortable";
import { CSS } from "@dnd-kit/utilities";
import {
  ArrowUpDown,
  Bookmark,
  Brain,
  Database,
  HardDriveDownload,
  History,
  Info,
  Lock,
  MessagesSquare,
  Pencil,
  Plus,
  RotateCw,
  Settings2,
  ShieldAlert,
  Trash2,
} from "lucide-react";
import {
  Avatar,
  AvatarFallback,
  Badge,
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuItemLabel,
  DropdownMenuTrigger,
  SidebarBody,
  SidebarContent,
  SidebarHeader,
  SidebarHeaderTitle,
  SidebarItem,
  SidebarItemAside,
  SidebarItemChannelIcon,
  SidebarItemContent,
  SidebarItemCount,
  SidebarItemIcon,
  SidebarItemMeta,
  SidebarItemSubtitle,
  SidebarItemTitle,
  SidebarList,
  SidebarMenu,
  SidebarMenuAside,
  SidebarMenuIcon,
  SidebarMenuTitle,
  SidebarRoot,
  SidebarSection,
  SidebarSectionControl,
  SidebarSectionControls,
  SidebarSectionDisclosure,
  SidebarSectionEndChevron,
  SidebarSectionHeader,
  SidebarSectionTitle,
  SidebarSectionTrailing,
  useToast,
} from "@botiverse/raft-ui";
import {
  DragLift,
  DragLiveRegion,
  DragRefusalHint,
  DragRemeasure,
  DraggedSlot,
  dragListStrategy,
  DropPlaceholder,
  useDragAnnouncer,
  useDragLists,
  useDragSensors,
  useDragSiblingTransition,
} from "@botiverse/raft-ui/wip";
import type { DragListsItems, DragMessages } from "@botiverse/raft-ui/wip";
import { useResolvedClient } from "@/lib/live";
import { routeHref, useNavigation } from "@/lib/router";
import { Caption } from "@/ui/Text";

function SortMenu({ label }: { label: string }) {
  const toast = useToast();
  return (
    <DropdownMenu>
      <DropdownMenuTrigger
        render={<SidebarSectionControl aria-label={`${label}排序`} />}
      >
        <ArrowUpDown />
      </DropdownMenuTrigger>
      <DropdownMenuContent align="end" className="w-44">
        <DropdownMenuItem
          onClick={() =>
            toast.info(`${label}：已按手动顺序排列`, { description: "拖动条目即可调整顺序。" })
          }
        >
          <ArrowUpDown />
          <DropdownMenuItemLabel>手动排序</DropdownMenuItemLabel>
        </DropdownMenuItem>
        <DropdownMenuItem
          onClick={() =>
            toast.info(`${label}：暂不支持按最近活动排序`, {
              description: "当前按手动顺序排列，拖动条目即可调整顺序。",
            })
          }
        >
          <History />
          <DropdownMenuItemLabel>最近活动</DropdownMenuItemLabel>
        </DropdownMenuItem>
      </DropdownMenuContent>
    </DropdownMenu>
  );
}

function NewChannelMenu() {
  const { navigate } = useNavigation();
  return (
    <DropdownMenu>
      <DropdownMenuTrigger render={<SidebarSectionControl aria-label="新建项目" />}>
        <Plus />
      </DropdownMenuTrigger>
      <DropdownMenuContent align="end" className="w-48">
        <DropdownMenuItem
          onClick={() => {
            navigate("projects");
          }}
        >
          <Plus />
          <DropdownMenuItemLabel>新建项目</DropdownMenuItemLabel>
        </DropdownMenuItem>
        <DropdownMenuItem
          onClick={() => {
            navigate("projects");
          }}
        >
          <Database />
          <DropdownMenuItemLabel>从资料新建…</DropdownMenuItemLabel>
        </DropdownMenuItem>
      </DropdownMenuContent>
    </DropdownMenu>
  );
}

type ChatSection = "pinned" | "projects";

type ChatEntry = {
  id: string;
  kind: "project";
  title: string;
  subtitle?: string;
  meta?: string;
  avatar?: string;
};

const CHAT_SECTIONS = ["pinned", "projects"] as const;
const SECTION_NAME: Record<ChatSection, string> = { pinned: "已置顶", projects: "项目" };
const CHAT_LIST_ITEMS_DEFAULT: DragListsItems<ChatSection> = {
  pinned: [],
  projects: [],
};
const CHAT_LISTS_STORAGE_KEY = "dushu.chatLists";
const LEGACY_PINNED_STORAGE_KEY = "dushu.chatPinned";
const MEASURING = { droppable: { strategy: MeasuringStrategy.Always } };

const CHAT_DRAG_MESSAGES: Partial<DragMessages> = {
  instructions: "按空格键拿起条目，方向键移动，再按空格放下，按 Esc 取消。",
  pickedUp: ({ name, place, position, count }) =>
    `已拿起 ${name}${place ? `，当前在「${place}」${position ? `第 ${position} 个，共 ${count ?? 0} 个` : ""}` : ""}。`,
  over: ({ name, place, position, count }) =>
    `${name} 位于「${place}」${position ? `第 ${position} 个，共 ${count ?? 0} 个` : ""}。`,
  notOver: ({ name }) => `${name} 不在可放置的位置，松开将放回原位。`,
  refused: ({ name, place, reason }) => `${name} 不能移到「${place}」：${reason}`,
  dropped: ({ name, place, position, count }) =>
    `已将 ${name} 放到「${place}」${position ? `第 ${position} 个，共 ${count ?? 0} 个` : ""}。`,
  cancelled: ({ name, place, position }) =>
    `已取消，${name} 回到${place ? `「${place}」` : "原位"}${position ? `第 ${position} 个` : ""}。`,
  refusedDrop: ({ name, place, position, reason }) =>
    `${reason}。${name} 已放回${place ? `「${place}」` : "原位"}${position ? `第 ${position} 个` : ""}。`,
};

const sectionName = (section: ChatSection) => SECTION_NAME[section];
const entryName = (entries: ChatEntry[], id: string) => entries.find((entry) => entry.id === id)?.title ?? "";
function refuseMove(_from: ChatSection, _to: ChatSection, _id: string): string | null {
  return null;
}

const chatCollision: CollisionDetection = (args) => {
  const hits = pointerWithin(args);
  if (hits.length > 0) {
    const row = hits.find((hit) => !(CHAT_SECTIONS as readonly string[]).includes(hit.id as string));
    return row ? [row] : [hits[0]!];
  }
  return closestCenter(args);
};

function sanitizeChatLists(raw: unknown, known: Set<string>): DragListsItems<ChatSection> | null {
  if (!raw || typeof raw !== "object") return null;
  const seen = new Set<string>();
  const result: Record<ChatSection, string[]> = { pinned: [], projects: [] };
  for (const section of CHAT_SECTIONS) {
    const value = (raw as Record<string, unknown>)[section];
    if (!Array.isArray(value)) return null;
    for (const id of value) {
      if (typeof id === "string" && known.has(id) && !seen.has(id)) {
        seen.add(id);
        result[section].push(id);
      }
    }
  }
  return result;
}

function loadChatLists(entries: ChatEntry[]): DragListsItems<ChatSection> {
  const known = new Set(entries.map((entry) => entry.id));
  try {
    const stored = sanitizeChatLists(
      JSON.parse(window.localStorage.getItem(CHAT_LISTS_STORAGE_KEY) ?? "null"),
      known,
    );
    if (stored) return reconcileChatLists(stored, entries);
    const legacy: unknown = JSON.parse(window.localStorage.getItem(LEGACY_PINNED_STORAGE_KEY) ?? "[]");
    if (Array.isArray(legacy)) {
      const pinned = [
        ...new Set(legacy.filter((id): id is string => typeof id === "string" && known.has(id))),
      ];
      return reconcileChatLists({ pinned, projects: [] }, entries);
    }
  } catch {
    // A corrupt or unavailable store starts from the live project list.
  }
  return reconcileChatLists(CHAT_LIST_ITEMS_DEFAULT, entries);
}

function reconcileChatLists(
  lists: DragListsItems<ChatSection>,
  entries: ChatEntry[],
): DragListsItems<ChatSection> {
  const known = new Set(entries.map((entry) => entry.id));
  const pinned = lists.pinned.filter((id) => known.has(id));
  const seen = new Set(pinned);
  const projects = lists.projects.filter((id) => known.has(id) && !seen.has(id));
  for (const item of projects) seen.add(item);
  for (const entry of entries) {
    if (!seen.has(entry.id)) {
      projects.push(entry.id);
      seen.add(entry.id);
    }
  }
  return { pinned, projects };
}

function ChatEntryItem({
  entry,
  active,
  onClick,
  ...itemProps
}: {
  entry: ChatEntry;
  active: boolean;
  onClick?: () => void;
} & Omit<ComponentProps<typeof SidebarItem>, "children" | "active" | "onClick">) {
  return (
    <SidebarItem active={active} onClick={onClick} {...itemProps}>
      {entry.kind === "project" ? (
        <SidebarItemChannelIcon aria-hidden>
          <Lock />
        </SidebarItemChannelIcon>
      ) : (
        <SidebarItemIcon>
          <Avatar size="2xs" type="agent">
            <AvatarFallback className="text-label font-bold">{entry.avatar ?? entry.title.slice(0, 1)}</AvatarFallback>
          </Avatar>
        </SidebarItemIcon>
      )}
      <SidebarItemContent>
        <SidebarItemTitle>{entry.title}</SidebarItemTitle>
        {entry.subtitle ? <SidebarItemSubtitle>{entry.subtitle}</SidebarItemSubtitle> : null}
      </SidebarItemContent>
      {entry.meta ? <SidebarItemMeta>{entry.meta}</SidebarItemMeta> : null}
    </SidebarItem>
  );
}

function SortableChatRow({
  entry,
  selected,
  isHome,
  onSelect,
}: {
  entry: ChatEntry;
  selected: boolean;
  isHome: (id: string, index: number) => boolean;
  onSelect: (id: string) => void;
}) {
  const siblingTransition = useDragSiblingTransition();
  const { attributes, listeners, setNodeRef, transform, transition, isDragging, index, overIndex } = useSortable({
    id: entry.id,
    transition: siblingTransition,
  });
  const handleClick = useCallback(() => onSelect(entry.id), [entry.id, onSelect]);
  const style = useMemo(
    () => ({ transform: CSS.Translate.toString(transform), transition }),
    [transform, transition],
  );
  return (
    <div ref={setNodeRef} style={style}>
      <DraggedSlot dragging={isDragging} home={isHome(entry.id, overIndex >= 0 ? overIndex : index)}>
        <ChatEntryItem
          entry={entry}
          active={selected}
          onClick={handleClick}
          className="touch-manipulation"
          {...attributes}
          {...listeners}
        />
      </DraggedSlot>
    </div>
  );
}

function ChatSidebarSection({
  section,
  ids,
  entries,
  into,
  open,
  onOpenChange,
  title,
  controls,
  emptyText,
  selected,
  isHome,
  onSelect,
}: {
  section: ChatSection;
  ids: readonly string[];
  entries: ChatEntry[];
  into: boolean;
  open: boolean;
  onOpenChange: (open: boolean) => void;
  title: string;
  controls: ReactNode;
  emptyText: string;
  selected: string;
  isHome: (id: string, index: number) => boolean;
  onSelect: (id: string) => void;
}) {
  const { setNodeRef } = useDroppable({ id: section });
  return (
    <SidebarSection open={open} onOpenChange={onOpenChange}>
      <SidebarSectionHeader chevronAtEnd>
        <SidebarSectionDisclosure>
          <SidebarSectionTitle>{title}</SidebarSectionTitle>
          <Badge variant="accent" aria-label={`${title} ${ids.length} 项`}>
            {ids.length}
          </Badge>
        </SidebarSectionDisclosure>
        <SidebarSectionTrailing>
          <SidebarSectionControls>
            {controls}
            <SidebarSectionEndChevron aria-label={`折叠${title}`} />
          </SidebarSectionControls>
        </SidebarSectionTrailing>
      </SidebarSectionHeader>
      <SidebarList>
        <SortableContext id={section} items={ids as string[]} strategy={dragListStrategy}>
          <div
            ref={setNodeRef}
            data-drag-into={into ? "" : undefined}
            className="relative min-h-8 rounded-control"
          >
            {ids.length === 0 ? (
              <div className="flex min-h-8 items-center px-2 py-1">
                <Caption>{into ? "松开即可置顶" : emptyText}</Caption>
              </div>
            ) : null}
            {ids.length === 0 && into ? <DropPlaceholder className="pointer-events-none absolute inset-0" /> : null}
            {ids.map((id) => {
              const entry = entries.find((item) => item.id === id);
              if (!entry) return null;
              return (
                <SortableChatRow key={id} entry={entry} selected={selected === id} isHome={isHome} onSelect={onSelect} />
              );
            })}
          </div>
        </SortableContext>
      </SidebarList>
    </SidebarSection>
  );
}

export function ChatSidebar({ selected }: { selected: string }) {
  const { navigate } = useNavigation();
  const toast = useToast();
  const { api } = useResolvedClient();
  const [entries, setEntries] = useState<ChatEntry[]>([]);
  const [draftCount, setDraftCount] = useState(0);
  const [pinnedOpen, setPinnedOpen] = useState(true);
  const [channelsOpen, setChannelsOpen] = useState(true);
  const [items, setItems] = useState<DragListsItems<ChatSection>>(CHAT_LIST_ITEMS_DEFAULT);
  const itemsRef = useRef(items);
  itemsRef.current = items;
  const lastItemsRef = useRef(items);
  const dragStartItemsRef = useRef(items);

  useEffect(() => {
    if (!api) {
      setEntries([]);
      setDraftCount(0);
      setItems(CHAT_LIST_ITEMS_DEFAULT);
      return;
    }
    let active = true;
    void Promise.all([api.listProjects(), api.listTaskDrafts().catch(() => ({ drafts: [] }))])
      .then(([projectRes, draftRes]) => {
        if (!active) return;
        const live: ChatEntry[] = projectRes.projects.map((project) => ({
          id: `project-${project.id}`,
          kind: "project",
          title: project.name,
          subtitle: project.datasets.length > 0 ? `${project.datasets.length} 个数据集` : undefined,
        }));
        setEntries(live);
        setDraftCount(
          draftRes.drafts.filter((draft) => draft.status !== "task_created" && draft.status !== "discarded").length,
        );
        setItems(loadChatLists(live));
      })
      .catch(() => {
        /* sidebar lists stay empty while the core service is unavailable */
      });
    return () => {
      active = false;
    };
  }, [api]);

  const handleItemsChange = useCallback((next: DragListsItems<ChatSection>) => {
    lastItemsRef.current = next;
    setItems(next);
    try {
      window.localStorage.setItem(CHAT_LISTS_STORAGE_KEY, JSON.stringify(next));
      window.localStorage.removeItem(LEGACY_PINNED_STORAGE_KEY);
    } catch {
      // Dragging still works for this session without storage.
    }
  }, []);

  const { message, announce } = useDragAnnouncer();
  const itemLabel = useCallback((id: string) => entryName(entries, id), [entries]);
  const lists = useDragLists({
    lists: CHAT_SECTIONS,
    items,
    onItemsChange: handleItemsChange,
    listName: sectionName,
    itemName: itemLabel,
    refuse: refuseMove,
    collisionDetection: chatCollision,
    announce,
    messages: CHAT_DRAG_MESSAGES,
  });
  const sensors = useDragSensors({ coordinateGetter: lists.coordinateGetter });
  const into = lists.activeId ? lists.listOf(items, lists.activeId) : null;
  const activeEntry = lists.activeId ? (entries.find((entry) => entry.id === lists.activeId) ?? null) : null;
  const selectEntry = useCallback(
    (id: string) => navigate(routeHref("chat", { c: id })),
    [navigate],
  );

  return (
    <SidebarRoot className="w-full min-w-0 overflow-x-clip">
      <SidebarBody>
        <SidebarContent className="min-h-0">
          <div className="min-h-full">
            <SidebarSection>
              <SidebarSectionHeader className="mt-0">
                <SidebarMenu
                  aria-current={selected === "saved" ? "page" : undefined}
                  onClick={() => navigate(routeHref("chat", { c: "saved" }))}
                >
                  <SidebarMenuIcon>
                    <Bookmark />
                  </SidebarMenuIcon>
                  <SidebarMenuTitle>已保存</SidebarMenuTitle>
                </SidebarMenu>
              </SidebarSectionHeader>
            </SidebarSection>

            <SidebarSection>
              <SidebarSectionHeader>
                <SidebarMenu
                  aria-current={selected === "drafts" ? "page" : undefined}
                  onClick={() => navigate(routeHref("chat", { c: "drafts" }))}
                >
                  <SidebarMenuIcon>
                    <Pencil />
                  </SidebarMenuIcon>
                  <SidebarMenuTitle>草稿</SidebarMenuTitle>
                  {draftCount > 0 ? (
                    <SidebarMenuAside>
                      <Badge variant="accent" aria-label={`草稿 ${draftCount} 份`}>
                        {draftCount}
                      </Badge>
                    </SidebarMenuAside>
                  ) : null}
                </SidebarMenu>
              </SidebarSectionHeader>
            </SidebarSection>

            <DndContext
              sensors={sensors}
              collisionDetection={lists.collisionDetection}
              measuring={MEASURING}
              autoScroll={false}
              accessibility={lists.accessibility}
              onDragStart={(event) => {
                dragStartItemsRef.current = itemsRef.current;
                lists.handlers.onDragStart(event);
              }}
              onDragOver={lists.handlers.onDragOver}
              onDragEnd={(event) => {
                lists.handlers.onDragEnd(event);
                const id = String(event.active.id);
                const destination = lists.listOf(lastItemsRef.current, id);
                const origin = lists.listOf(dragStartItemsRef.current, id);
                if (destination === "pinned" && origin !== "pinned") {
                  toast.success("已置顶", { description: `${entryName(entries, id)} 已移到「已置顶」` });
                }
              }}
              onDragCancel={lists.handlers.onDragCancel}
            >
              <DragRemeasure version={items} />
              <ChatSidebarSection
                section="pinned"
                ids={items.pinned}
                entries={entries}
                into={into === "pinned" && lists.originList !== "pinned"}
                open={pinnedOpen}
                onOpenChange={setPinnedOpen}
                title="已置顶"
                controls={<SortMenu label="已置顶" />}
                emptyText="将项目拖到这里置顶"
                selected={selected}
                isHome={lists.isHome}
                onSelect={selectEntry}
              />
              <ChatSidebarSection
                section="projects"
                ids={items.projects}
                entries={entries}
                into={into === "projects" && lists.originList !== "projects"}
                open={channelsOpen}
                onOpenChange={setChannelsOpen}
                title="项目"
                controls={
                  <>
                    <SortMenu label="项目" />
                    <NewChannelMenu />
                  </>
                }
                emptyText="暂无项目（来自本地核心服务）"
                selected={selected}
                isHome={lists.isHome}
                onSelect={selectEntry}
              />
              <DragLift className="rounded-control">
                {activeEntry ? (
                  <ChatEntryItem entry={activeEntry} active={selected === activeEntry.id} interactive={false} />
                ) : null}
              </DragLift>
              {lists.refusal ? <DragRefusalHint>{lists.refusal.reason}</DragRefusalHint> : null}
            </DndContext>
            <DragLiveRegion message={message} />
          </div>
        </SidebarContent>
      </SidebarBody>
    </SidebarRoot>
  );
}

function SidebarNavItem({
  active,
  onClick,
  icon,
  title,
  count,
}: {
  active: boolean;
  onClick: () => void;
  icon: ReactNode;
  title: string;
  count?: string;
}) {
  return (
    <SidebarItem type="button" active={active} onClick={onClick}>
      <SidebarItemIcon aria-hidden>{icon}</SidebarItemIcon>
      <SidebarItemContent>
        <SidebarItemTitle>{title}</SidebarItemTitle>
      </SidebarItemContent>
      {count !== undefined ? (
        <SidebarItemAside>
          <SidebarItemCount>{count}</SidebarItemCount>
        </SidebarItemAside>
      ) : null}
    </SidebarItem>
  );
}

export function MemorySidebar({
  view,
  counts,
}: {
  view: string;
  counts?: { long?: number; session?: number; conflicts?: number; deletion?: number };
}) {
  const { navigate } = useNavigation();
  const show = (value?: number) => (value === undefined ? undefined : String(value));
  const items: { value: string; label: string; icon: ReactNode; count?: string }[] = [
    { value: "long", label: "长期记忆", icon: <Brain />, count: show(counts?.long) },
    { value: "session", label: "会话记忆", icon: <MessagesSquare />, count: show(counts?.session) },
    { value: "conflicts", label: "冲突与待确认", icon: <ShieldAlert />, count: show(counts?.conflicts) },
    { value: "deletion", label: "删除回执", icon: <Trash2 />, count: show(counts?.deletion) },
  ];
  return (
    <SidebarRoot className="w-full min-w-0 overflow-x-clip">
      <SidebarHeader>
        <div className="min-w-0 flex-1">
          <SidebarHeaderTitle>记忆</SidebarHeaderTitle>
        </div>
      </SidebarHeader>
      <SidebarBody>
        <SidebarContent className="min-h-0">
          <div className="min-h-full">
            <SidebarSection defaultOpen>
              <SidebarSectionHeader>
                <SidebarSectionTitle className="ps-2">记忆范围</SidebarSectionTitle>
              </SidebarSectionHeader>
              <SidebarList>
                {items.map((item) => (
                  <SidebarNavItem
                    key={item.value}
                    active={view === item.value}
                    onClick={() => navigate(routeHref("memory", { view: item.value }))}
                    icon={item.icon}
                    title={item.label}
                    count={item.count}
                  />
                ))}
              </SidebarList>
            </SidebarSection>
          </div>
        </SidebarContent>
      </SidebarBody>
    </SidebarRoot>
  );
}

export function SettingsSidebar({ section }: { section: string }) {
  const { navigate } = useNavigation();
  const groups: { label: string; items: { value: string; label: string; icon: ReactNode }[] }[] = [
    {
      label: "应用",
      items: [
        { value: "general", label: "通用", icon: <Settings2 /> },
        { value: "storage", label: "存储位置", icon: <Database /> },
        { value: "update", label: "更新", icon: <RotateCw /> },
      ],
    },
    {
      label: "数据",
      items: [{ value: "backup", label: "备份与恢复", icon: <HardDriveDownload /> }],
    },
    {
      label: "关于",
      items: [{ value: "about", label: "版本与许可", icon: <Info /> }],
    },
  ];
  return (
    <SidebarRoot className="w-full min-w-0 overflow-x-clip">
      <SidebarHeader>
        <div className="min-w-0 flex-1">
          <SidebarHeaderTitle>设置与备份</SidebarHeaderTitle>
        </div>
      </SidebarHeader>
      <SidebarBody>
        <SidebarContent className="min-h-0">
          <div className="min-h-full">
            {groups.map((group) => (
              <SidebarSection key={group.label} defaultOpen>
                <SidebarSectionHeader>
                  <SidebarSectionTitle className="ps-2">{group.label}</SidebarSectionTitle>
                </SidebarSectionHeader>
                <SidebarList>
                  {group.items.map((item) => (
                    <SidebarNavItem
                      key={item.value}
                      active={section === item.value}
                      onClick={() => navigate(routeHref("settings", { section: item.value }))}
                      icon={item.icon}
                      title={item.label}
                    />
                  ))}
                </SidebarList>
              </SidebarSection>
            ))}
          </div>
        </SidebarContent>
      </SidebarBody>
    </SidebarRoot>
  );
}