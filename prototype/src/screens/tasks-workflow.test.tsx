import { describe, expect, it, vi } from "vitest";
import { renderToStaticMarkup } from "react-dom/server";
import { ToastProvider, TooltipProvider } from "@botiverse/raft-ui";
import { InboxWorkspace } from "@/pages/InboxPage";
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

function render(node: React.ReactNode) {
  return renderToStaticMarkup(
    <TooltipProvider>
      <ToastProvider>{node}</ToastProvider>
    </TooltipProvider>,
  );
}

describe("任务流程（真实 API 接线后的 raft 界面）", () => {
  it("任务详情按任务 ID 读取本地核心服务，未连接时给出加载态", () => {
    const html = render(<TasksWorkspace taskId="T-2026-0139" />);
    expect(html).toContain("任务详情");
    expect(html).toContain("T-2026-0139");
    expect(html).toContain("正在读取任务…");
  });

  it("任务详情支持补充资料视图参数且不展示演示数据", () => {
    const html = render(<TasksWorkspace taskId="T-2026-0145" view="supplement" />);
    expect(html).toContain("任务详情");
    expect(html).not.toContain("只写入本次任务快照");
    expect(html).not.toContain("不改变项目资料");
  });

  it("收件箱读取真实通知，未连接时如实提示", () => {
    const html = render(<InboxWorkspace />);
    expect(html).toContain("收件箱");
    expect(html).toContain("正在从本地核心服务读取当前账号的通知");
  });
});