import { describe, expect, it, vi } from "vitest";
import { renderToStaticMarkup } from "react-dom/server";
import { ToastProvider, TooltipProvider } from "@botiverse/raft-ui";
import { ProjectsWorkspace } from "@/pages/ProjectsPage";

vi.mock("@/lib/router", async () => {
  const actual = await vi.importActual<typeof import("@/lib/router")>("@/lib/router");
  return {
    ...actual,
    useNavigation: () => ({
      route: { destination: "projects", params: {}, href: "projects" },
      navigate: vi.fn(),
      back: vi.fn(),
      forward: vi.fn(),
      canBack: false,
      canForward: false,
      history: ["projects"],
      historyIndex: 0,
      jumpTo: vi.fn(),
    }),
  };
});

function renderProjects(projectId?: string, docId?: string) {
  return renderToStaticMarkup(
    <TooltipProvider>
      <ToastProvider>
        <ProjectsWorkspace projectId={projectId} docId={docId} />
      </ToastProvider>
    </TooltipProvider>,
  );
}

describe("03 项目与资料（真实 API 接线后的 raft 界面）", () => {
  it("展示项目与资料操作入口和数据不变量说明", () => {
    const html = renderProjects();
    expect(html).toContain("项目与资料");
    expect(html).toContain("导入资料");
    expect(html).toContain("新建项目");
    expect(html).toContain("原件不可变：所有修改另存为新版本并保留内容哈希");
    expect(html).toContain("导入前自动拒绝密码、私钥、令牌与恢复码");
  });

  it("未连接核心服务时显示加载态而不是演示项目", () => {
    const html = renderProjects();
    expect(html).toContain("正在读取项目与资料…");
    expect(html).not.toContain("青岚山居改造");
  });
});