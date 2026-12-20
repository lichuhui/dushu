import { useEffect } from "react";
import { ThemeProvider, ToastProvider, TooltipProvider } from "@botiverse/raft-ui";
import { getApiClient } from "@/lib/api";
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

/** First run: if the local core is reachable and not initialized, send the user to onboarding. */
function FirstRunGate() {
  const { navigate } = useNavigation();
  useEffect(() => {
    let cancelled = false;
    async function checkFirstRun() {
      const client = await getApiClient();
      if (!client || cancelled) return;
      try {
        const status = await client.getOnboardingStatus();
        if (!status.initialized && !cancelled) navigate("onboarding", { replace: true });
      } catch {
        /* Connection problems are shown by the onboarding screens, not hidden here. */
      }
    }
    void checkFirstRun();
    return () => {
      cancelled = true;
    };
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
            <FirstRunGate />
            <Routed />
          </NavigationProvider>
        </ToastProvider>
      </TooltipProvider>
    </ThemeProvider>
  );
}