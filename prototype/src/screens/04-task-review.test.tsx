import { describe, expect, it, vi } from "vitest";
import { renderToStaticMarkup } from "react-dom/server";
import { ToastProvider, TooltipProvider } from "@botiverse/raft-ui";
import { TasksWorkspace } from "@/pages/TasksPage";

vi.mock("@/lib/router", async () => {
  const actual = await vi.importActual<typeof import("@/lib/router")>("@/lib/router");
  return {
    ...actual,
    useNavigation: () => ({
      route: { destination: "tasks", params: {}, href: "tasks" },
      navigate: vi.fn(),
      back: vi.fn(),
      forward: vi.fn(),
      canBack: false,
      canForward: false,
      history: ["tasks"],
      historyIndex: 0,
      jumpTo: vi.fn(),
    }),
  };
});

function renderTasks(taskId?: string, view?: string) {
  return renderToStaticMarkup(
    <TooltipProvider>
      <ToastProvider>
        <TasksWorkspace taskId={taskId} view={view} />
      </ToastProvider>
    </TooltipProvider>,
  );
}

describe("04 任务复核（真实 API 接线后的 raft 界面）", () => {
  it("任务列表提供全部范围筛选与新建入口", () => {
    const html = renderTasks();
    expect(html).toContain("任务");
    for (const label of ["全部任务", "待我复核", "待我处理", "我发起", "已结束"]) {
      expect(html).toContain(label);
    }
    expect(html).toContain("扫描计时器");
    expect(html).toContain("新建任务");
  });

  it("未连接核心服务时显示连接提示，不展示演示任务", () => {
    const html = renderTasks();
    expect(html).toContain("正在连接本地核心服务…");
    expect(html).toContain("连接后会自动加载");
    expect(html).toContain("提交不等于完成：所有结果都必须经你复核");
    expect(html).not.toContain("T-2026-0142");
    expect(html).not.toContain("青岚山居改造");
  });
});