import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from "react";
import type { ReactNode } from "react";

export type Destination =
  | "chat"
  | "inbox"
  | "tasks"
  | "projects"
  | "memory"
  | "members"
  | "privacy"
  | "settings"
  | "overview"
  | "onboarding";

export type Route = {
  destination: Destination;
  params: Record<string, string>;
  href: string;
};

const DESTINATIONS: ReadonlyArray<Destination> = [
  "chat",
  "inbox",
  "tasks",
  "projects",
  "memory",
  "members",
  "privacy",
  "settings",
  "overview",
  "onboarding",
];

export const DESTINATION_LABELS: Record<Destination, string> = {
  chat: "对话",
  inbox: "收件箱",
  tasks: "任务",
  projects: "项目与资料",
  memory: "记忆",
  members: "成员与权限",
  privacy: "模型与隐私",
  settings: "设置与备份",
  overview: "设计总览",
  onboarding: "首次运行",
};

export function parseRoute(hash: string): Route {
  const clean = hash.replace(/^#\/?/, "");
  const [path = "", qs = ""] = clean.split("?");
  const [destRaw = "chat"] = path.split("/");
  const destination = (DESTINATIONS as ReadonlyArray<string>).includes(destRaw)
    ? (destRaw as Destination)
    : "chat";
  const params: Record<string, string> = {};
  new URLSearchParams(qs).forEach((value, key) => {
    params[key] = value;
  });
  return { destination, params, href: clean || "chat" };
}

export function routeHref(destination: Destination, params: Record<string, string> = {}): string {
  const qs = new URLSearchParams(params).toString();
  return qs ? `${destination}?${qs}` : destination;
}

type NavigateOptions = { replace?: boolean };

type NavigationValue = {
  route: Route;
  navigate: (to: string, options?: NavigateOptions) => void;
  back: () => void;
  forward: () => void;
  canBack: boolean;
  canForward: boolean;
  history: ReadonlyArray<string>;
  historyIndex: number;
  jumpTo: (index: number) => void;
};

const NavigationContext = createContext<NavigationValue | null>(null);

function writeHash(href: string, push: boolean) {
  const url = `#/${href}`;
  if (push && window.location.hash !== url) {
    window.history.pushState(null, "", url);
  } else {
    window.history.replaceState(null, "", url);
  }
}

export function NavigationProvider({ children }: { children: ReactNode }) {
  const initial = useMemo(() => {
    const raw = window.location.hash.replace(/^#\/?/, "");
    return raw ? raw : "chat";
  }, []);
  const [stack, setStack] = useState<string[]>(() => [initial]);
  const [index, setIndex] = useState(0);
  const stackRef = useRef(stack);
  const indexRef = useRef(index);
  stackRef.current = stack;
  indexRef.current = index;

  const route = useMemo(() => parseRoute(stack[index] ?? "chat"), [stack, index]);

  const navigate = useCallback((to: string, options: NavigateOptions = {}) => {
    const target = to.replace(/^#\/?/, "") || "chat";
    const currentStack = stackRef.current;
    const currentIndex = indexRef.current;
    if (currentStack[currentIndex] === target) return;
    const nextStack = options.replace
      ? [...currentStack.slice(0, currentIndex), target]
      : [...currentStack.slice(0, currentIndex + 1), target];
    const nextIndex = nextStack.length - 1;
    // replaceState keeps the browser history free of duplicate entries; this
    // provider owns the back/forward stack shown in the top bar.
    writeHash(target, false);
    setStack(nextStack);
    setIndex(nextIndex);
  }, []);

  const jumpTo = useCallback((nextIndex: number) => {
    const currentStack = stackRef.current;
    if (nextIndex < 0 || nextIndex >= currentStack.length || nextIndex === indexRef.current) return;
    writeHash(currentStack[nextIndex], false);
    setIndex(nextIndex);
  }, []);

  const back = useCallback(() => jumpTo(indexRef.current - 1), [jumpTo]);
  const forward = useCallback(() => jumpTo(indexRef.current + 1), [jumpTo]);

  useEffect(() => {
    if (!window.location.hash) {
      window.history.replaceState(null, "", `#/${initial}`);
    }
    const onHashChange = () => {
      const raw = window.location.hash.replace(/^#\/?/, "") || "chat";
      const currentStack = stackRef.current;
      const currentIndex = indexRef.current;
      if (currentStack[currentIndex] === raw) return;
      const nextStack = [...currentStack.slice(0, currentIndex + 1), raw];
      setStack(nextStack);
      setIndex(nextStack.length - 1);
    };
    window.addEventListener("hashchange", onHashChange);
    return () => window.removeEventListener("hashchange", onHashChange);
  }, [initial]);

  const value = useMemo<NavigationValue>(
    () => ({
      route,
      navigate,
      back,
      forward,
      canBack: index > 0,
      canForward: index < stack.length - 1,
      history: stack,
      historyIndex: index,
      jumpTo,
    }),
    [route, navigate, back, forward, index, stack, jumpTo],
  );

  return <NavigationContext.Provider value={value}>{children}</NavigationContext.Provider>;
}

export function useNavigation(): NavigationValue {
  const value = useContext(NavigationContext);
  if (!value) throw new Error("useNavigation must be used inside NavigationProvider");
  return value;
}