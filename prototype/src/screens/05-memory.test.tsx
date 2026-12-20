import { describe, expect, it, vi } from "vitest";
import { renderToStaticMarkup } from "react-dom/server";
import { ToastProvider, TooltipProvider } from "@botiverse/raft-ui";
import { MemoryWorkspace } from "@/pages/MemoryPage";

vi.mock("@/lib/router", async () => {
  const actual = await vi.importActual<typeof import("@/lib/router")>("@/lib/router");
  return {
    ...actual,
    useNavigation: () => ({
      route: { destination: "memory", params: {}, href: "memory" },
      navigate: vi.fn(),
      back: vi.fn(),
      forward: vi.fn(),
      canBack: false,
      canForward: false,
      history: ["memory"],
      historyIndex: 0,
      jumpTo: vi.fn(),
    }),
  };
});

function renderMemory(view: string) {
  return renderToStaticMarkup(
    <TooltipProvider>
      <ToastProvider>
        <MemoryWorkspace view={view} />
      </ToastProvider>
    </TooltipProvider>,
  );
}

describe("05 记忆治理（真实 API 接线后的 raft 界面）", () => {
  it("长期记忆展示来源与生效说明，未连接时不展示演示条目", () => {
    const html = renderMemory("long");
    expect(html).toContain("长期记忆");
    expect(html).toContain("只有你确认过的内容才会写入");
    expect(html).toContain("记忆范围");
    expect(html).toContain("正在读取记忆中心…");
    expect(html).not.toContain("青岚山居改造");
  });

  it("会话、冲突与删除视图都有对应分区", () => {
    expect(renderMemory("session")).toContain("会话记忆");
    expect(renderMemory("conflicts")).toContain("冲突与待确认");
    expect(renderMemory("deletion")).toContain("删除回执");
  });
});