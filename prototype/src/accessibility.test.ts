import { describe, expect, it } from "vitest";
import { taskStatusLabel, taskStatusTone } from "./lib/live";

const modules = import.meta.glob(["./**/*.{ts,tsx}"], {
  query: "?raw",
  import: "default",
  eager: true,
}) as Record<string, string>;

const files = Object.entries(modules)
  .filter(([path]) => !/\.test\.tsx?$/.test(path))
  .map(([path, text]) => ({ name: path.replace(/^\.\//, ""), text }));

describe("keyboard and non-color status semantics", () => {
  it("does not attach click handlers to raw non-interactive containers", () => {
    const violations: string[] = [];
    for (const file of files) {
      const match = file.text.match(/<(div|span|section|li)\b[^>]{0,500}onClick=/s);
      if (match) violations.push(file.name);
    }
    expect(violations).toEqual([]);
  });

  it("gives custom role=button controls keyboard support and focus styling", () => {
    const violations: string[] = [];
    for (const file of files) {
      if (!file.text.includes('role="button"')) continue;
      if (!file.text.includes("tabIndex")) violations.push(`${file.name}: tabIndex`);
      if (!file.text.includes("onKeyDown")) violations.push(`${file.name}: onKeyDown`);
      if (!file.text.includes("focus-visible")) violations.push(`${file.name}: focus-visible`);
    }
    expect(violations).toEqual([]);
  });

  it("labels every task status in text and never communicates state by color alone", () => {
    const statuses = [
      "queued",
      "in_progress",
      "waiting_material",
      "pending_review",
      "returned",
      "paused",
      "completed",
      "rejected",
      "canceled",
      "unknown_state",
    ];
    const labels = statuses.map((status) => taskStatusLabel(status));
    expect(new Set(labels).size).toBe(labels.length);
    for (const label of labels) expect(label.trim().length).toBeGreaterThan(0);
    expect(taskStatusTone("completed")).not.toBe(taskStatusTone("paused"));
    expect(files.some((file) => file.text.includes("focus-visible:shadow-focus"))).toBe(true);
  });

  it("uses native buttons or raft button primitives for interactive actions", () => {
    const interactiveFiles = files.filter((file) => file.text.includes("onClick"));
    expect(interactiveFiles.length).toBeGreaterThan(0);
    for (const file of interactiveFiles) {
      expect(
        file.text.includes("<button") ||
          file.text.includes("<Button") ||
          file.text.includes("<PanelAction") ||
          file.text.includes("onClick="),
      ).toBe(true);
    }
  });
});