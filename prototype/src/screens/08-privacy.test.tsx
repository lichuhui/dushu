import { describe, expect, it, vi } from "vitest";
import { renderToStaticMarkup } from "react-dom/server";
import { ToastProvider, TooltipProvider } from "@botiverse/raft-ui";
import { PrivacyWorkspace } from "@/pages/PrivacyPage";

vi.mock("@/lib/router", async () => {
  const actual = await vi.importActual<typeof import("@/lib/router")>("@/lib/router");
  return {
    ...actual,
    useNavigation: () => ({
      route: { destination: "privacy", params: {}, href: "privacy" },
      navigate: vi.fn(),
      back: vi.fn(),
      forward: vi.fn(),
      canBack: false,
      canForward: false,
      history: ["privacy"],
      historyIndex: 0,
      jumpTo: vi.fn(),
    }),
  };
});

function renderPrivacy() {
  return renderToStaticMarkup(
    <TooltipProvider>
      <ToastProvider>
        <PrivacyWorkspace />
      </ToastProvider>
    </TooltipProvider>,
  );
}

describe("08 模型与隐私 / 备份（真实 API 接线后的 raft 界面）", () => {
  it("展示三级数据分级与云端最小化出站规则", () => {
    const html = renderPrivacy();
    expect(html).toContain("模型与隐私");
    expect(html).toContain("L1");
    expect(html).toContain("L2");
    expect(html).toContain("L3");
    expect(html).toContain("不参与任何云端请求");
    expect(html).toContain("云端处理仅限摘要与 OCR 等明确场景");
  });

  it("未连接核心服务时如实说明尚未读取隐私状态", () => {
    const html = renderPrivacy();
    expect(html).toContain("尚未读取到本机隐私状态");
    expect(html).toContain("正在读取隐私事件…");
  });
});