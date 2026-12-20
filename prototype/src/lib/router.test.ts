import { describe, expect, it } from "vitest";
import { parseRoute, routeHref } from "./router";
import { BACKUPS, INBOX, MEMBERS, PROJECTS, TASKS, TASK_0142_FINDINGS } from "./data";

describe("router", () => {
  it("defaults to the chat destination when the hash is empty", () => {
    const route = parseRoute("");
    expect(route.destination).toBe("chat");
    expect(route.params).toEqual({});
    expect(route.href).toBe("chat");
  });

  it("parses destination and query params", () => {
    const route = parseRoute("#/tasks?task=T-2026-0142&view=supplement");
    expect(route.destination).toBe("tasks");
    expect(route.params).toEqual({ task: "T-2026-0142", view: "supplement" });
  });

  it("falls back to chat for unknown destinations", () => {
    expect(parseRoute("#/nope").destination).toBe("chat");
  });

  it("builds hrefs without a trailing question mark", () => {
    expect(routeHref("chat")).toBe("chat");
    expect(routeHref("projects", { project: "qinglan", doc: "doc-plan-v3" })).toBe(
      "projects?project=qinglan&doc=doc-plan-v3",
    );
  });
});

describe("fixtures", () => {
  it("keeps the review task and its five findings aligned", () => {
    const task = TASKS.find((item) => item.id === "T-2026-0142");
    expect(task?.status).toBe("review");
    expect(TASK_0142_FINDINGS).toHaveLength(5);
  });

  it("keeps inbox unread count, members and projects coherent", () => {
    expect(INBOX.filter((item) => item.unread)).toHaveLength(3);
    expect(MEMBERS.map((member) => member.id)).toEqual(["lin", "xu", "zhouyao", "checker"]);
    expect(PROJECTS.find((project) => project.id === "qinglan")?.docs).toHaveLength(6);
    expect(BACKUPS[0]?.current).toBe(true);
  });
});