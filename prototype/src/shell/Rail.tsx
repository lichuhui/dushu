import type { ComponentProps, ReactNode } from "react";
import {
  Activity,
  Brain,
  ClipboardCheck,
  CircleHelp,
  Cpu,
  Ellipsis,
  FileCode2,
  ListChecks,
  Lock,
  MessageSquare,
  PanelLeftClose,
  PanelLeftOpen,
  Settings,
  Users,
} from "lucide-react";
import {
  AppRailFooter,
  AppRailItem,
  AppRailItemAttention,
  AppRailItemIcon,
  AppRailItemLabel,
  AppRailNav,
  AppRailRoot,
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuItemLabel,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
  Tooltip,
  TooltipContent,
  TooltipTrigger,
} from "@botiverse/raft-ui";
import { useNavigation } from "@/lib/router";
import type { Destination } from "@/lib/router";

function RailItem({
  selected,
  label,
  icon,
  attention,
  onClick,
  render,
}: {
  selected?: boolean;
  label: string;
  icon: ReactNode;
  attention?: ReactNode;
  onClick?: () => void;
  render?: ComponentProps<typeof AppRailItem>["render"];
}) {
  return (
    <Tooltip>
      <TooltipTrigger
        render={
          <AppRailItem
            selected={selected}
            render={
              render ?? (
                <button
                  type="button"
                  aria-label={label}
                  aria-current={selected ? "page" : undefined}
                  onClick={onClick}
                />
              )
            }
          />
        }
      >
        <AppRailItemIcon>
          {icon}
          {attention}
        </AppRailItemIcon>
        <AppRailItemLabel>{label}</AppRailItemLabel>
      </TooltipTrigger>
      <TooltipContent side="right">{label}</TooltipContent>
    </Tooltip>
  );
}

const PRIMARY_ITEMS: { destination: Destination; label: string; icon: ReactNode }[] = [
  { destination: "chat", label: "对话", icon: <MessageSquare /> },
  { destination: "inbox", label: "收件箱", icon: <Activity /> },
  { destination: "tasks", label: "任务", icon: <ListChecks /> },
  { destination: "projects", label: "项目与资料", icon: <FileCode2 /> },
  { destination: "memory", label: "记忆", icon: <Brain /> },
  { destination: "members", label: "成员与权限", icon: <Users /> },
  { destination: "privacy", label: "模型与隐私", icon: <Cpu /> },
];

export function Rail({
  active,
  sidebarAvailable,
  sidebarOpen,
  onToggleSidebar,
  inboxUnread,
}: {
  active: Destination;
  sidebarAvailable: boolean;
  sidebarOpen: boolean;
  onToggleSidebar: () => void;
  inboxUnread: number;
}) {
  const { navigate } = useNavigation();

  return (
    <AppRailRoot>
      <AppRailNav aria-label="主导航">
        {PRIMARY_ITEMS.map((item) => (
          <RailItem
            key={item.destination}
            selected={active === item.destination}
            label={item.label}
            icon={item.icon}
            attention={
              item.destination === "inbox" && inboxUnread > 0 ? (
                <AppRailItemAttention title={`${inboxUnread} 条未读`} />
              ) : undefined
            }
            onClick={() => navigate(item.destination)}
          />
        ))}

        <DropdownMenu>
          <Tooltip>
            <TooltipTrigger
              render={
                <DropdownMenuTrigger
                  render={<AppRailItem render={<button type="button" aria-label="更多" />} />}
                />
              }
            >
              <AppRailItemIcon>
                <Ellipsis />
              </AppRailItemIcon>
              <AppRailItemLabel>更多</AppRailItemLabel>
            </TooltipTrigger>
            <TooltipContent side="right">更多</TooltipContent>
          </Tooltip>
          <DropdownMenuContent side="right" align="end" className="w-56">
            <DropdownMenuItem onClick={() => navigate("onboarding?step=1")}>
              <Lock />
              <DropdownMenuItemLabel>登录与切换账号</DropdownMenuItemLabel>
            </DropdownMenuItem>
            <DropdownMenuSeparator />
            <DropdownMenuItem onClick={() => navigate("settings?section=backup")}>
              <Settings />
              <DropdownMenuItemLabel>备份与恢复</DropdownMenuItemLabel>
            </DropdownMenuItem>
            <DropdownMenuItem onClick={() => navigate("settings?section=about")}>
              <ClipboardCheck />
              <DropdownMenuItemLabel>更新与关于</DropdownMenuItemLabel>
            </DropdownMenuItem>
          </DropdownMenuContent>
        </DropdownMenu>
      </AppRailNav>

      <AppRailFooter>
        <RailItem
          label={sidebarOpen ? "折叠侧栏" : "展开侧栏"}
          icon={sidebarOpen ? <PanelLeftClose /> : <PanelLeftOpen />}
          onClick={sidebarAvailable ? onToggleSidebar : undefined}
          render={
            sidebarAvailable ? undefined : (
              <button type="button" disabled aria-disabled aria-label={sidebarOpen ? "折叠侧栏" : "展开侧栏"} />
            )
          }
        />
        <DropdownMenu>
          <Tooltip>
            <TooltipTrigger
              render={
                <DropdownMenuTrigger
                  render={<AppRailItem render={<button type="button" aria-label="帮助" />} />}
                />
              }
            >
              <AppRailItemIcon>
                <CircleHelp />
              </AppRailItemIcon>
              <AppRailItemLabel>帮助</AppRailItemLabel>
            </TooltipTrigger>
            <TooltipContent side="right">帮助</TooltipContent>
          </Tooltip>
          <DropdownMenuContent side="right" align="end" className="w-56">
            <DropdownMenuItem onClick={() => navigate("onboarding?step=1")}>
              <Lock />
              <DropdownMenuItemLabel>登录与切换账号</DropdownMenuItemLabel>
            </DropdownMenuItem>
            <DropdownMenuItem onClick={() => navigate("settings?section=backup")}>
              <FileCode2 />
              <DropdownMenuItemLabel>备份与恢复</DropdownMenuItemLabel>
            </DropdownMenuItem>
            <DropdownMenuSeparator />
            <DropdownMenuItem onClick={() => navigate("settings?section=about")}>
              <CircleHelp />
              <DropdownMenuItemLabel>关于牍枢</DropdownMenuItemLabel>
            </DropdownMenuItem>
          </DropdownMenuContent>
        </DropdownMenu>
        <RailItem
          selected={active === "settings"}
          label="设置与备份"
          icon={<Settings />}
          onClick={() => navigate("settings")}
        />
      </AppRailFooter>
    </AppRailRoot>
  );
}
