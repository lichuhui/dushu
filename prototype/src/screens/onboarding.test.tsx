import { describe, expect, it, vi } from "vitest";
import { renderToStaticMarkup } from "react-dom/server";
import { ToastProvider, TooltipProvider } from "@botiverse/raft-ui";
import { OnboardingWorkspace, formatCheckDetail } from "@/pages/OnboardingPage";

vi.mock("@/lib/router", async () => {
  const actual = await vi.importActual<typeof import("@/lib/router")>("@/lib/router");
  return {
    ...actual,
    useNavigation: () => ({
      route: { destination: "onboarding", params: {}, href: "onboarding" },
      navigate: vi.fn(),
      back: vi.fn(),
      forward: vi.fn(),
      canBack: false,
      canForward: false,
      history: ["onboarding"],
      historyIndex: 0,
      jumpTo: vi.fn(),
    }),
  };
});

function renderOnboarding(step?: string) {
  return renderToStaticMarkup(
    <TooltipProvider>
      <ToastProvider>
        <OnboardingWorkspace step={step} />
      </ToastProvider>
    </TooltipProvider>,
  );
}

describe("首次运行引导（真实 API 接线后的 raft 界面）", () => {
  it("首次进入时先向本地核心服务读取空间初始化状态", () => {
    const html = renderOnboarding("1");
    expect(html).toContain("牍枢");
    expect(html).toContain("首次运行");
    expect(html).toContain("本机空间 · 不需要联网注册");
    expect(html).toContain("正在读取本机空间状态");
    expect(html).toContain("正在连接本地核心服务并读取初始化状态");
  });

  it("环境自检的兼容性明细支持字符串、数字与对象（磁盘空间），不会把对象直接渲染崩页", () => {
    expect(formatCheckDetail({ name: "python", ok: true, detail: "Python 3.12.8" })).toBe(
      "Python 3.12.8",
    );
    expect(formatCheckDetail({ name: "architecture", ok: true, detail: "AMD64" })).toBe("AMD64");
    expect(
      formatCheckDetail({
        name: "disk_space",
        ok: true,
        detail: { free_bytes: 512 * 1024 * 1024, required_bytes: 256 * 1024 * 1024 },
      }),
    ).toBe("磁盘可用 512 MB，至少需要 256 MB");
    expect(formatCheckDetail({ name: "disk_space", ok: false, detail: null, message: "" })).toBe(
      "disk_space 检查",
    );
    expect(formatCheckDetail({ name: "custom", ok: true, detail: { level: 2, tag: "ok" } })).toBe(
      "level: 2 · tag: ok",
    );
  });
});