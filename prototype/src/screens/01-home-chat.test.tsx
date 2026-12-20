import { describe, expect, it, vi } from "vitest";
import { renderToStaticMarkup } from "react-dom/server";
import { ToastProvider, TooltipProvider } from "@botiverse/raft-ui";
import { ChatWorkspace } from "@/pages/ChatPage";

vi.mock("@/lib/router", async () => {
  const actual = await vi.importActual<typeof import("@/lib/router")>("@/lib/router");
  return {
    ...actual,
    useNavigation: () => ({
      route: { destination: "chat", params: { c: "channel-qinglan" }, href: "chat?c=channel-qinglan" },
      navigate: vi.fn(),
      back: vi.fn(),
      forward: vi.fn(),
      canBack: false,
      canForward: false,
      history: ["chat"],
      historyIndex: 0,
      jumpTo: vi.fn(),
    }),
  };
});

function renderChat(conversation = "channel-qinglan") {
  return renderToStaticMarkup(
    <TooltipProvider>
      <ToastProvider>
        <ChatWorkspace conversation={conversation} />
      </ToastProvider>
    </TooltipProvider>,
  );
}

describe("01 对话工作台（真实 API 接线后的 raft 界面）", () => {
  it("渲染范围选择、引用依据与项目接续面板", () => {
    const html = renderChat();
    expect(html).toContain("依据与范围");
    expect(html).toContain("回答只引用你授权范围内的内容");
    expect(html).toContain("选择项目范围");
    expect(html).toContain("选择数据集范围");
    expect(html).toContain("选择会话模式");
    expect(html).toContain("引用依据");
    expect(html).toContain("项目接续");
    expect(html).toContain("记录项目状态");
    expect(html).toContain("尚无引用");
  });

  it("未连接核心服务时明确提示，不展示演示数据", () => {
    const html = renderChat();
    expect(html).toContain("首页问答");
    expect(html).toContain("正在连接本地核心服务…");
    expect(html).toContain("尚未连接本地核心服务");
    expect(html).not.toContain("青岚山居改造");
    expect(html).not.toContain("T-2026-0142");
  });

  it("已保存视图如实说明本地尚未接入收藏接口", () => {
    const html = renderChat("saved");
    expect(html).toContain("当前没有已保存的消息");
    expect(html).not.toContain("已保存到「已保存」");
  });

  it("草稿视图读取真实任务草稿并在未连接时给出重连入口", () => {
    const html = renderChat("drafts");
    expect(html).toContain("任务草稿");
    expect(html).toContain("正在连接本地核心服务…");
  });
});