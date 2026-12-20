// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from "vitest";
import {
  closeWindow,
  isDesktopShell,
  isWindowMaximized,
  minimizeWindow,
  pickDirectory,
  relocateDataDir,
  toggleMaximizeWindow,
} from "./desktop";

type TauriWindow = Window & {
  __TAURI_INTERNALS__?: { invoke?: (cmd: string, args?: Record<string, unknown>) => Promise<unknown> };
};

function setInvoker(invoke: ((cmd: string, args?: Record<string, unknown>) => Promise<unknown>) | undefined) {
  if (invoke) {
    (window as TauriWindow).__TAURI_INTERNALS__ = { invoke };
  } else {
    delete (window as TauriWindow).__TAURI_INTERNALS__;
  }
}

afterEach(() => {
  setInvoker(undefined);
  vi.restoreAllMocks();
});

describe("desktop bridge", () => {
  it("stays inert in a plain browser", async () => {
    expect(isDesktopShell()).toBe(false);
    expect(await pickDirectory("choose")).toBeNull();
    expect(await minimizeWindow()).toBe(false);
    expect(await toggleMaximizeWindow()).toBeNull();
    expect(await isWindowMaximized()).toBeNull();
    expect(await closeWindow()).toBe(false);
    expect(await relocateDataDir("D:/new")).toBeNull();
  });

  it("forwards native picker and window commands when the Tauri host is present", async () => {
    const invoke = vi.fn(async (cmd: string, args?: Record<string, unknown>) => {
      if (cmd === "pick_directory") return args?.title === "empty" ? "" : "D:/chosen";
      if (cmd === "window_toggle_maximize") return true;
      if (cmd === "window_is_maximized") return true;
      if (cmd === "relocate_data_dir") return "D:/moved";
      return null;
    });
    setInvoker(invoke);

    expect(isDesktopShell()).toBe(true);
    expect(await pickDirectory("pick")).toBe("D:/chosen");
    expect(await pickDirectory("empty")).toBeNull();
    expect(await minimizeWindow()).toBe(false);
    expect(await toggleMaximizeWindow()).toBe(true);
    expect(await isWindowMaximized()).toBe(true);
    expect(await closeWindow()).toBe(false);
    expect(await relocateDataDir("D:/new")).toBe("D:/moved");
    expect(invoke).toHaveBeenCalledWith("pick_directory", { title: "pick" });
    expect(invoke).toHaveBeenCalledWith("relocate_data_dir", { newDir: "D:/new" });
  });

  it("returns safe values when a native window probe fails", async () => {
    setInvoker(
      vi.fn(async (cmd: string) => {
        if (cmd === "window_is_maximized") throw new Error("not available");
        if (cmd === "window_toggle_maximize") return "not-a-boolean";
        if (cmd === "pick_directory") return 42;
        return null;
      }),
    );

    expect(await isWindowMaximized()).toBeNull();
    expect(await toggleMaximizeWindow()).toBeNull();
    expect(await pickDirectory("pick")).toBeNull();
  });
});