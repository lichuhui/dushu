type TauriInternals = {
  invoke?: (cmd: string, args?: Record<string, unknown>) => Promise<unknown>;
};

function internals(): TauriInternals | null {
  if (typeof window === "undefined") return null;
  return (window as Window & { __TAURI_INTERNALS__?: TauriInternals }).__TAURI_INTERNALS__ ?? null;
}

/** True only inside the Tauri desktop shell; in a plain browser these actions are previews. */
export function isDesktopShell(): boolean {
  return Boolean(internals()?.invoke);
}

async function invokeDesktop<T>(
  command: string,
  args?: Record<string, unknown>,
): Promise<T | null> {
  const invoker = internals()?.invoke;
  if (!invoker) return null;
  return (await invoker(command, args)) as T;
}

/** Opens the native folder picker; returns null in a plain browser or when cancelled. */
export async function pickDirectory(title?: string): Promise<string | null> {
  if (!isDesktopShell()) return null;
  const result = await invokeDesktop<string | null>("pick_directory", { title });
  return typeof result === "string" && result.length > 0 ? result : null;
}

export async function minimizeWindow(): Promise<boolean> {
  return (await invokeDesktop("window_minimize")) !== null;
}

/** Returns the new maximized state, or null in a plain browser preview. */
export async function toggleMaximizeWindow(): Promise<boolean | null> {
  const result = await invokeDesktop<boolean>("window_toggle_maximize");
  return typeof result === "boolean" ? result : null;
}

export async function isWindowMaximized(): Promise<boolean | null> {
  if (!isDesktopShell()) return null;
  try {
    const result = await invokeDesktop<boolean>("window_is_maximized");
    return typeof result === "boolean" ? result : null;
  } catch {
    return null;
  }
}

export async function closeWindow(): Promise<boolean> {
  return (await invokeDesktop("window_close")) !== null;
}

/** Migrates the local data directory and restarts the bundled core service. */
export async function relocateDataDir(newDir: string): Promise<string | null> {
  if (!isDesktopShell()) return null;
  return await invokeDesktop<string>("relocate_data_dir", { newDir });
}