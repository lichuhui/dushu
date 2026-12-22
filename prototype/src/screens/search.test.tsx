import { describe, expect, it } from "vitest";
import { buildSearchEntries, EMPTY_SEARCH_SOURCE, type SearchSource } from "@/shell/SearchDialog";
import type { DocumentSummary, MemberSummary, MemoryEntry, ProjectSummary, TaskSummary } from "@/lib/api";

describe("全局搜索只基于本机空间的真实数据", () => {
  it("没有数据时只保留页面入口，不出现演示项目、任务或成员", () => {
    const entries = buildSearchEntries(EMPTY_SEARCH_SOURCE);
    expect(entries.every((entry) => entry.group === "页面")).toBe(true);
    const text = entries.map((entry) => `${entry.title}${entry.subtitle}${entry.keywords}`).join(" ");
    expect(text).not.toContain("青岚山居");
    expect(text).not.toContain("周遥");
    expect(text).not.toContain("T-2026-");
  });

  it("任务、项目、资料、成员与记忆都指向真实 ID 与路由", () => {
    const source: SearchSource = {
      projects: [{ id: "p-1", name: "验收项目", datasets: [{ id: "d-1", display_name: "验收资料", is_private: true, data_class: "L2" }] }] as ProjectSummary[],
      documents: [
        {
          id: "doc-1",
          source_id: "s-1",
          dataset_id: "d-1",
          owner_user_id: "u-1",
          title: "周报",
          original_filename: "周报.md",
          media_type: "text/markdown",
          data_class: "L2",
          current_version: 1,
          current_hash: "h",
          status: "ready",
          created_at: null,
          updated_at: null,
          dataset_name: "验收资料",
        } as DocumentSummary,
      ],
      tasks: [
        { id: "task-1", title: "整理周报", status: "pending_review", task_type: "summarize", project_name: "验收项目", dataset_name: "验收资料" } as TaskSummary,
      ],
      members: [{ id: "u-1", email: "a@b.c", display_name: "林知远", kind: "human", is_owner: true } as MemberSummary],
      memories: [{ id: "m-1", kind: "fact", status: "current", text: "周报每周五提交", project_name: "验收项目" } as MemoryEntry],
    };
    const entries = buildSearchEntries(source);
    const hrefOf = (title: string) => entries.find((entry) => entry.title === title)?.href;
    expect(hrefOf("整理周报")).toBe("tasks?task=task-1");
    expect(hrefOf("验收项目")).toBe("projects?project=p-1");
    expect(hrefOf("周报")).toBe("projects?doc=doc-1");
    expect(hrefOf("林知远")).toBe("members?member=u-1");
    expect(hrefOf("周报每周五提交")).toBe("memory");
    expect(entries.some((entry) => entry.group === "任务" && entry.subtitle.includes("待我复核"))).toBe(true);
  });
});