// @vitest-environment jsdom
import { act } from "react";
import { createRoot } from "react-dom/client";
import { beforeEach, describe, expect, it } from "vitest";
import { NavigationProvider, parseRoute, routeHref, useNavigation } from "./router";

let current: ReturnType<typeof useNavigation> | null = null;

function Probe() {
  current = useNavigation();
  return <output data-testid="href">{current.route.href}</output>;
}

async function mountProvider() {
  const container = document.createElement("div");
  document.body.appendChild(container);
  const root = createRoot(container);
  await act(async () => {
    root.render(
      <NavigationProvider>
        <Probe />
      </NavigationProvider>,
    );
  });
  return {
    container,
    unmount: async () => {
      await act(async () => root.unmount());
      container.remove();
    },
  };
}

beforeEach(() => {
  (globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;
  current = null;
  window.history.replaceState(null, "", "/");
});

describe("router edge parsing", () => {
  it("keeps empty values, repeated keys and unknown destinations deterministic", () => {
    expect(parseRoute("#/tasks?view=&view=supplement&novalue")).toEqual({
      destination: "tasks",
      params: { view: "supplement", novalue: "" },
      href: "tasks?view=&view=supplement&novalue",
    });
    expect(parseRoute("#settings/extra?tab=backup")).toEqual({
      destination: "settings",
      params: { tab: "backup" },
      href: "settings/extra?tab=backup",
    });
    expect(routeHref("settings", { section: "backup", empty: "" })).toBe(
      "settings?section=backup&empty=",
    );
  });
});

describe("NavigationProvider", () => {
  it("defaults to chat, pushes/replaces stack entries, and supports jump/back/forward", async () => {
    const mounted = await mountProvider();
    expect(current!.route.destination).toBe("chat");
    expect(window.location.hash).toBe("#/chat");

    await act(async () => current!.navigate("tasks?task=t1"));
    expect(current!.route.href).toBe("tasks?task=t1");
    expect(current!.canBack).toBe(true);
    expect(current!.canForward).toBe(false);
    expect(window.location.hash).toBe("#/tasks?task=t1");

    await act(async () => current!.navigate("tasks?task=t1"));
    expect(current!.history).toHaveLength(2);

    await act(async () => current!.navigate("memory", { replace: true }));
    expect(current!.history).toEqual(["chat", "memory"]);
    expect(current!.historyIndex).toBe(1);
    expect(current!.canForward).toBe(false);

    await act(async () => current!.back());
    expect(current!.route.destination).toBe("chat");
    expect(current!.canForward).toBe(true);
    await act(async () => current!.forward());
    expect(current!.route.destination).toBe("memory");

    await act(async () => current!.jumpTo(0));
    expect(current!.route.destination).toBe("chat");
    await act(async () => current!.jumpTo(-1));
    await act(async () => current!.jumpTo(99));
    await act(async () => current!.jumpTo(0));
    expect(current!.historyIndex).toBe(0);

    await act(async () => current!.navigate("#/projects?project=p1"));
    expect(current!.route.destination).toBe("projects");
    expect(current!.route.params).toEqual({ project: "p1" });
    await mounted.unmount();
  });

  it("follows browser hash changes without duplicating the current entry", async () => {
    window.history.replaceState(null, "", "#/inbox");
    const mounted = await mountProvider();
    expect(current!.route.destination).toBe("inbox");

    await act(async () => {
      window.history.replaceState(null, "", "#/privacy");
      window.dispatchEvent(new HashChangeEvent("hashchange"));
    });
    expect(current!.route.destination).toBe("privacy");
    expect(current!.history).toEqual(["inbox", "privacy"]);

    await act(async () => {
      window.dispatchEvent(new HashChangeEvent("hashchange"));
    });
    expect(current!.history).toHaveLength(2);

    await act(async () => {
      window.history.replaceState(null, "", "#/");
      window.dispatchEvent(new HashChangeEvent("hashchange"));
    });
    expect(current!.route.href).toBe("chat");
    await mounted.unmount();
  });

  it("rejects useNavigation outside the provider", () => {
    expect(() => {
      const container = document.createElement("div");
      const root = createRoot(container);
      act(() => root.render(<Probe />));
    }).toThrow("useNavigation must be used inside NavigationProvider");
  });
});