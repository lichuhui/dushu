import { useEffect } from "react";
import { ThemeProvider, ToastProvider, TooltipProvider } from "@botiverse/raft-ui";
import { DUSHU_SESSION_INVALID_EVENT, getApiClient, reconnectApiClient } from "@/lib/api";
import { NavigationProvider, useNavigation } from "@/lib/router";
import { ChatWorkspace } from "@/pages/ChatPage";
import { InboxWorkspace } from "@/pages/InboxPage";
import { MembersWorkspace } from "@/pages/MembersPage";
import { MemoryWorkspace } from "@/pages/MemoryPage";
import { OnboardingWorkspace } from "@/pages/OnboardingPage";
import { OverviewWorkspace } from "@/pages/OverviewPage";
import { PrivacyWorkspace } from "@/pages/PrivacyPage";
import { ProjectsWorkspace } from "@/pages/ProjectsPage";
import { SettingsWorkspace } from "@/pages/SettingsPage";
import { TasksWorkspace } from "@/pages/TasksPage";

/**
 * Session gate: sessions live in per-window sessionStorage, so a fresh window (including
 * every app restart) has no session. Send the user to first-run onboarding when the space
 * is uninitialized, and to the login step when it is initialized but this window has no
 * session — instead of letting workspace pages fail with a misleading launch-token error.
 */
function SessionGate() {
  const { navigate, route } = useNavigation();
  const destination = route.destination;
  useEffect(() => {
    let cancelled = false;
    let timer: number | undefined;
    async function checkSession() {
      // A cold start can take longer than the discovery window (first-run key creation,
      // slow disks), so keep probing until the core answers instead of giving up once.
      const client = await getApiClient();
      if (cancelled) return;
      if (!client) {
        timer = window.setTimeout(() => {
          void reconnectApiClient().finally(() => {
            if (!cancelled) void checkSession();
          });
        }, 2000);
        return;
      }
      try {
        const status = await client.getOnboardingStatus();
        if (cancelled) return;
        if (!status.initialized) {
          if (destination !== "onboarding") navigate("onboarding", { replace: true });
          return;
        }
        if (!client.sessionToken && destination !== "onboarding") {
          navigate("onboarding?step=1", { replace: true });
        }
      } catch {
        /* Connection problems are shown by the workspace screens, not hidden here. */
      }
    }
    void checkSession();
    return () => {
      cancelled = true;
      if (timer !== undefined) window.clearTimeout(timer);
    };
  }, [navigate, destination]);

  useEffect(() => {
    const onSessionInvalid = () => navigate("onboarding?step=1", { replace: true });
    window.addEventListener(DUSHU_SESSION_INVALID_EVENT, onSessionInvalid);
    return () => window.removeEventListener(DUSHU_SESSION_INVALID_EVENT, onSessionInvalid);
  }, [navigate]);
  return null;
}

function Routed() {
  const { route } = useNavigation();
  const { destination, params } = route;

  switch (destination) {
    case "chat":
      return <ChatWorkspace conversation={params.c ?? "channel-qinglan"} />;
    case "inbox":
      return <InboxWorkspace />;
    case "tasks":
      return <TasksWorkspace taskId={params.task} view={params.view} />;
    case "projects":
      return <ProjectsWorkspace projectId={params.project} docId={params.doc} />;
    case "memory":
      return <MemoryWorkspace view={params.view ?? "long"} />;
    case "members":
      return <MembersWorkspace memberId={params.member} />;
    case "privacy":
      return <PrivacyWorkspace />;
    case "settings":
      return <SettingsWorkspace section={params.section} />;
    case "overview":
      return <OverviewWorkspace />;
    case "onboarding":
      return <OnboardingWorkspace step={params.step} />;
    default:
      return <ChatWorkspace conversation="channel-qinglan" />;
  }
}

export function App() {
  return (
    <ThemeProvider defaultMode="light" storageKey="dushu-raft-theme">
      <TooltipProvider delay={650}>
        <ToastProvider viewportPlacement="bottom-right">
          <NavigationProvider>
            <SessionGate />
            <Routed />
          </NavigationProvider>
        </ToastProvider>
      </TooltipProvider>
    </ThemeProvider>
  );
}