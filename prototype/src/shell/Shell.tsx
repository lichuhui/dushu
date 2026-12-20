import { useEffect, useRef, useState } from "react";
import type { ReactNode } from "react";
import { PanelRightOpen } from "lucide-react";
import {
  AppShellMainSlot,
  AppShellPanelSlot,
  AppShellRailSlot,
  AppShellRoot,
  AppShellSidebarSlot,
  ResizableGroup,
  ResizableHandle,
  ResizablePanel,
} from "@botiverse/raft-ui";
import { useResolvedClient } from "@/lib/live";
import { useNavigation } from "@/lib/router";
import { Rail } from "./Rail";
import { SearchDialog } from "./SearchDialog";
import { TopBar } from "./TopBar";

const SIDEBAR_MIN = 200;
const SIDEBAR_MAX = 400;
const SIDEBAR_DEFAULT = 288;
const SIDEBAR_STORAGE_KEY = "dushu.sidebarWidth";
const PANEL_MIN = 240;
const PANEL_DEFAULT = 336;
const PANEL_STORAGE_KEY = "dushu.panelWidth";
const COLLAPSE_DISTANCE = 40;

function loadWidth(key: string, fallback: number, min: number, max: number) {
  try {
    const raw = window.localStorage.getItem(key);
    const value = raw ? Number(raw) : NaN;
    if (Number.isFinite(value)) return Math.min(max, Math.max(min, Math.round(value)));
  } catch {
    // Storage can be unavailable; fall back to the default width.
  }
  return fallback;
}

function saveWidth(key: string, value: number) {
  try {
    window.localStorage.setItem(key, String(Math.round(value)));
  } catch {
    // Width remembering is a convenience; resizing still works without storage.
  }
}

export function Shell({
  children,
  sidebar,
  panel,
  panelClassName = "w-[336px]",
  resizable = false,
  panelExpandLabel = "展开侧边面板",
}: {
  children: ReactNode;
  sidebar?: ReactNode;
  panel?: ReactNode;
  panelClassName?: string;
  resizable?: boolean;
  panelExpandLabel?: string;
}) {
  const { route } = useNavigation();
  const [sidebarOpen, setSidebarOpen] = useState(true);
  const [panelOpen, setPanelOpen] = useState(true);
  const [searchOpen, setSearchOpen] = useState(false);
  const { api } = useResolvedClient();
  const [inboxUnread, setInboxUnread] = useState(0);

  useEffect(() => {
    if (!api) {
      setInboxUnread(0);
      return;
    }
    let active = true;
    api
      .listNotifications({ unreadOnly: true, limit: 50 })
      .then((response) => {
        if (active) setInboxUnread(response.notifications.length);
      })
      .catch(() => {
        /* unread badge is best-effort; inbox page still reports real errors */
      });
    return () => {
      active = false;
    };
  }, [api, route.href]);

  useEffect(() => {
    if (!api) return;
    let active = true;
    const poll = async () => {
      try {
        const response = await api.listDesktopNotifications(10);
        for (const notification of response.notifications) {
          if (!active) return;
          try {
            if (typeof Notification !== "undefined") {
              if (Notification.permission === "granted") {
                new Notification(notification.title || "牍枢提醒", {
                  body: notification.body || "",
                });
              } else if (Notification.permission === "default") {
                await Notification.requestPermission();
              }
            }
          } catch {
            /* desktop notification is best-effort; inbox keeps the durable copy */
          }
          await api.acknowledgeDesktopNotification(notification.id);
        }
      } catch {
        /* polling is best-effort; the inbox page reports real errors */
      }
    };
    void poll();
    const timer = window.setInterval(() => void poll(), 15000);
    return () => {
      active = false;
      window.clearInterval(timer);
    };
  }, [api]);

  const sidebarWidthRef = useRef(loadWidth(SIDEBAR_STORAGE_KEY, SIDEBAR_DEFAULT, SIDEBAR_MIN, SIDEBAR_MAX));
  const panelWidthRef = useRef(loadWidth(PANEL_STORAGE_KEY, PANEL_DEFAULT, PANEL_MIN, 960));
  const sidebarSaveTimer = useRef<number | undefined>(undefined);
  const panelSaveTimer = useRef<number | undefined>(undefined);
  const sidebarLiveRef = useRef(false);
  const panelLiveRef = useRef(false);
  const [sidebarPanel, setSidebarPanel] = useState<{
    collapse: () => void;
    expand: () => void;
    resize: (size: number | string) => void;
  } | null>(null);
  const [panelHandle, setPanelHandle] = useState<{
    collapse: () => void;
    expand: () => void;
    resize: (size: number | string) => void;
  } | null>(null);

  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "k") {
        event.preventDefault();
        setSearchOpen((open) => !open);
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, []);

  const sidebarAvailable = Boolean(sidebar);
  const showSidebar = sidebarAvailable && sidebarOpen;

  const toggleSidebar = () => {
    const next = !sidebarOpen;
    setSidebarOpen(next);
    if (next) {
      sidebarPanel?.expand();
      sidebarPanel?.resize(sidebarWidthRef.current);
    } else {
      sidebarPanel?.collapse();
    }
  };

  const handleSidebarResize = (size: { inPixels: number }) => {
    if (size.inPixels < 1) {
      if (sidebarLiveRef.current) {
        sidebarLiveRef.current = false;
        window.clearTimeout(sidebarSaveTimer.current);
        if (sidebarOpen) setSidebarOpen(false);
      }
      return;
    }
    sidebarLiveRef.current = true;
    if (!sidebarOpen) setSidebarOpen(true);
    if (size.inPixels >= SIDEBAR_MIN && size.inPixels <= SIDEBAR_MAX) {
      const width = Math.round(size.inPixels);
      window.clearTimeout(sidebarSaveTimer.current);
      sidebarSaveTimer.current = window.setTimeout(() => {
        sidebarWidthRef.current = width;
        saveWidth(SIDEBAR_STORAGE_KEY, width);
      }, 200);
    }
  };

  const handlePanelResize = (size: { inPixels: number }) => {
    if (size.inPixels < 1) {
      if (panelLiveRef.current) {
        panelLiveRef.current = false;
        window.clearTimeout(panelSaveTimer.current);
        if (panelOpen) setPanelOpen(false);
      }
      return;
    }
    panelLiveRef.current = true;
    if (!panelOpen) setPanelOpen(true);
    if (size.inPixels >= PANEL_MIN) {
      const width = Math.round(size.inPixels);
      window.clearTimeout(panelSaveTimer.current);
      panelSaveTimer.current = window.setTimeout(() => {
        panelWidthRef.current = width;
        saveWidth(PANEL_STORAGE_KEY, width);
      }, 200);
    }
  };

  const rail = (
    <AppShellRailSlot>
      <Rail
        active={route.destination}
        sidebarAvailable={sidebarAvailable}
        sidebarOpen={sidebarOpen}
        onToggleSidebar={toggleSidebar}
        inboxUnread={inboxUnread}
      />
    </AppShellRailSlot>
  );

  return (
    <div className="flex h-dvh w-full flex-col overflow-hidden bg-layer-frame">
      <TopBar onOpenSearch={() => setSearchOpen(true)} />
      <AppShellRoot className="relative min-h-0 flex-1">
        {rail}
        {resizable ? (
          <>
            <ResizableGroup orientation="horizontal" className="h-full min-w-0 flex-1">
              {sidebarAvailable ? (
                <>
                  <ResizablePanel
                    id="app-sidebar"
                    panelRef={setSidebarPanel}
                    defaultSize={sidebarWidthRef.current}
                    minSize={SIDEBAR_MIN}
                    maxSize={SIDEBAR_MAX}
                    collapsible
                    collapsedSize={0}
                    collapsedThreshold={COLLAPSE_DISTANCE}
                    onResize={handleSidebarResize}
                    className="flex min-h-0"
                  >
                    <AppShellSidebarSlot className="w-full min-w-0" inert={!sidebarOpen ? true : undefined}>
                      {sidebar}
                    </AppShellSidebarSlot>
                  </ResizablePanel>
                  <ResizableHandle aria-label="拖动调整左侧栏宽度，拖到最窄自动收起" />
                </>
              ) : null}
              <ResizablePanel id="app-main" minSize={360} className="flex min-h-0">
                <AppShellMainSlot>{children}</AppShellMainSlot>
              </ResizablePanel>
              {panel ? (
                <>
                  <ResizableHandle aria-label="拖动调整右侧面板宽度，拖到最窄自动收起" />
                  <ResizablePanel
                    id="app-panel"
                    panelRef={setPanelHandle}
                    defaultSize={panelWidthRef.current}
                    minSize={PANEL_MIN}
                    collapsible
                    collapsedSize={0}
                    collapsedThreshold={COLLAPSE_DISTANCE}
                    onResize={handlePanelResize}
                    className="flex min-h-0"
                  >
                    <AppShellPanelSlot className="w-full min-w-0" inert={!panelOpen ? true : undefined}>
                      {panel}
                    </AppShellPanelSlot>
                  </ResizablePanel>
                </>
              ) : null}
            </ResizableGroup>
            {panel && !panelOpen ? (
              <button
                type="button"
                aria-label={panelExpandLabel}
                title={panelExpandLabel}
                onClick={() => {
                  setPanelOpen(true);
                  panelHandle?.expand();
                  panelHandle?.resize(panelWidthRef.current);
                }}
                className="absolute top-1/2 right-0 z-raised inline-flex h-20 w-7 -translate-y-1/2 items-center justify-center rounded-l-container border border-r-0 border-line-hairline bg-layer-card text-foreground shadow-float transition-colors hover:bg-fill-subtle focus-visible:shadow-focus focus-visible:outline-none"
              >
                <PanelRightOpen className="size-4" aria-hidden />
              </button>
            ) : null}
          </>
        ) : (
          <>
            {showSidebar ? <AppShellSidebarSlot>{sidebar}</AppShellSidebarSlot> : null}
            <AppShellMainSlot>{children}</AppShellMainSlot>
            {panel ? (
              <AppShellPanelSlot className={`${panelClassName} shrink-0`}>{panel}</AppShellPanelSlot>
            ) : null}
          </>
        )}
      </AppShellRoot>
      <SearchDialog open={searchOpen} onOpenChange={setSearchOpen} />
    </div>
  );
}