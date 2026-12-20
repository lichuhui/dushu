import { describe, expect, it, vi } from "vitest";
import { renderToStaticMarkup } from "react-dom/server";
import { ToastProvider, TooltipProvider } from "@botiverse/raft-ui";
import { MembersWorkspace } from "@/pages/MembersPage";

vi.mock("@/lib/router", async () => {
  const actual = await vi.importActual<typeof import("@/lib/router")>("@/lib/router");
  return {
    ...actual,
    useNavigation: () => ({
      route: { destination: "members", params: {}, href: "members" },
      navigate: vi.fn(),
      back: vi.fn(),
      forward: vi.fn(),
      canBack: false,
      canForward: false,
      history: ["members"],
      historyIndex: 0,
      jumpTo: vi.fn(),
    }),
  };
});

function renderMembers(memberId?: string) {
  return renderToStaticMarkup(
    <TooltipProvider>
      <ToastProvider>
        <MembersWorkspace memberId={memberId} />
      </ToastProvider>
    </TooltipProvider>,
  );
}

describe("06 成员与权限（真实 API 接线后的 raft 界面）", () => {
  it("成员列表与角色模板说明并存，权限按项目逐项生效", () => {
    const html = renderMembers();
    expect(html).toContain("成员与权限");
    expect(html).toContain("角色模板");
    expect(html).toContain("角色只是模板");
    expect(html).toContain("邀请成员");
    expect(html).toContain("正在读取成员与权限…");
  });

  it("强调服务端与检索 ACL 双重校验和单篇任务快照边界", () => {
    const html = renderMembers();
    expect(html).toContain("界面隐藏按钮不算授权，实际权限在服务端与检索 ACL 双重校验");
    expect(html).toContain("是安全边界");
    expect(html).toContain("NodeSet 只用于检索过滤");
  });
});