import { useState } from "react";
import {
  ArrowRight,
  CheckCircle2,
  Component,
  Compass,
  Info,
  Layers,
  MousePointerClick,
  Palette,
  RotateCcw,
  Sparkles,
  Type,
} from "lucide-react";
import {
  Badge,
  Banner,
  BannerDescription,
  BannerTitle,
  Button,
  Card,
  CardContent,
  CardHeader,
  CardTitle,
  Dialog,
  DialogBody,
  DialogClose,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
  IconTile,
  Panel,
  PanelAction,
  PanelActions,
  PanelBody,
  PanelHeader,
  PanelHeaderContent,
  PanelHeaderIcon,
  PanelHeading,
  PanelMeta,
  PanelScrollContent,
  PanelScrollViewport,
  PanelTitle,
  SegmentedControl,
  SegmentedControlItem,
  SegmentedControlLabel,
  Status,
  Switch,
  Text,
  helperText,
  useToast,
} from "@botiverse/raft-ui";
import type { Destination } from "@/lib/router";
import { useNavigation } from "@/lib/router";
import { Shell } from "@/shell/Shell";
import { Caption, Code, Meta } from "@/ui/Text";
import { SectionLabel } from "@/ui/Page";

const SWATCHES = [
  { name: "外层框架 · 黄", token: "layer-frame", cls: "bg-layer-frame border-sticker-ink" },
  { name: "侧栏 · 奶油", token: "layer-sidebar", cls: "bg-layer-sidebar border-line-hairline" },
  { name: "画布", token: "layer-canvas", cls: "bg-layer-canvas border-line-hairline" },
  { name: "卡片", token: "layer-card", cls: "bg-layer-card border-line-hairline" },
  { name: "贴纸墨 · 黑", token: "sticker-ink", cls: "bg-sticker-ink border-sticker-ink" },
  { name: "你 · 粉", token: "you", cls: "bg-you border-sticker-ink" },
  { name: "注意", token: "attention", cls: "bg-attention border-sticker-ink" },
  { name: "注意 · 亮点", token: "attention-400", cls: "bg-attention-400 border-sticker-ink" },
  { name: "弱填充", token: "fill-subtle", cls: "bg-fill-subtle border-line-hairline" },
  { name: "中填充", token: "fill-medium", cls: "bg-fill-medium border-line-hairline" },
  { name: "框架中填充", token: "fill-frame-medium", cls: "bg-fill-frame-medium border-sticker-ink" },
  { name: "选中", token: "selected", cls: "bg-selected border-sticker-ink" },
];

const TYPE_ROWS = [
  { cls: "text-title font-bold", label: "Title · 22/28", sample: "牍枢 · 先给结论，再给依据" },
  { cls: "text-headline font-bold", label: "Headline · 17/22", sample: "任务提交不等于完成" },
  { cls: "text-body", label: "Body · 16/24", sample: "资料只在本机，授权按项目逐项生效。" },
  { cls: "text-subhead", label: "Subhead · 15/20", sample: "任务必须经所有者复核后才能关闭。" },
  { cls: "text-callout", label: "Callout · 14/20", sample: "用于卡片标题下方的一行说明。" },
  { cls: "text-footnote", label: "Footnote · 13/18", sample: "这是列表行与卡片正文使用的字号。" },
  { cls: "text-caption font-medium", label: "Caption · 12/16", sample: "辅助数据：范围、版本与恢复方式。" },
  { cls: "text-label uppercase tracking-wider", label: "Label · 11/13", sample: "Section label" },
  { cls: "font-mono text-mono-code", label: "Mono Code · 13/20", sample: "bk-20261218-0300" },
  { cls: "font-mono text-mono-meta", label: "Mono Meta · 12/16", sample: "sha256:3b2c…9d41 · v8" },
];

const PAGE_INDEX: { dest: Destination; href: string; title: string; desc: string; layout: string }[] = [
  { dest: "chat", href: "chat", title: "对话", desc: "带引用问答、项目接续、任务草稿确认；左侧为项目与私信", layout: "Rail + Sidebar + 右侧依据面板" },
  { dest: "inbox", href: "inbox", title: "收件箱", desc: "任务结果、权限与安全回执、系统通知；今天/昨天分组", layout: "无 Sidebar（Raft Activity 规则）" },
  { dest: "tasks", href: "tasks?task=T-2026-0142", title: "任务", desc: "待复核问题的采纳/拒绝、完成复核并关闭、退回与补充资料", layout: "无 Sidebar + 416px 详情面板" },
  { dest: "projects", href: "projects", title: "项目与资料", desc: "项目卡片、资料状态与进度、原文片段、哈希与版本", layout: "无 Sidebar + 360px 详情面板" },
  { dest: "memory", href: "memory?view=long", title: "记忆", desc: "长期记忆、会话记忆与模式、冲突裁决、删除回执", layout: "Rail + MemorySidebar" },
  { dest: "members", href: "members?member=zhouyao", title: "成员与权限", desc: "角色模板、逐项目授权、撤销回执（三项即时结果）", layout: "无 Sidebar + 392px 详情面板" },
  { dest: "privacy", href: "privacy", title: "模型与隐私", desc: "模型路由、L1/L2/L3 分级、出站记录、日志策略", layout: "WebTopBar + Rail（无 Sidebar）" },
  { dest: "settings", href: "settings?section=general", title: "设置与备份", desc: "通用、存储、更新、备份与恢复（重放删除台账）、关于", layout: "Rail + SettingsSidebar" },
  { dest: "overview", href: "overview", title: "设计总览", desc: "当前页面：色板、字阶、按钮、状态与页面索引", layout: "WebTopBar + Rail（无 Sidebar）" },
  { dest: "onboarding", href: "onboarding", title: "首次运行", desc: "创建所有者、模型模式、数据目录与自检、导入第一份资料", layout: "独立全屏流程（无顶栏与 Rail）" },
];

export function OverviewWorkspace() {
  const { navigate } = useNavigation();
  const toast = useToast();
  const [segment, setSegment] = useState("one");
  const [checked, setChecked] = useState(true);
  const [dialogOpen, setDialogOpen] = useState(false);
  const [loading, setLoading] = useState(false);

  return (
    <Shell>
      <Panel edge="inset" className="flex size-full min-h-0 flex-1 flex-col bg-layer-canvas">
        <PanelHeader>
          <PanelHeaderIcon>
            <Compass />
          </PanelHeaderIcon>
          <PanelHeaderContent>
            <PanelHeading>
              <PanelTitle>设计总览</PanelTitle>
            </PanelHeading>
            <PanelMeta>牍枢 原型 · 基于 raft 设计规范（@botiverse/raft-ui 0.120.3）· 浅色主题</PanelMeta>
          </PanelHeaderContent>
          <PanelActions>
            <PanelAction aria-label="重新演示首次运行" onClick={() => navigate("onboarding")}>
              <Sparkles />
            </PanelAction>
          </PanelActions>
        </PanelHeader>

        <PanelBody>
          <PanelScrollViewport>
            <PanelScrollContent className="mx-auto grid w-full max-w-[980px] content-start gap-6 px-(--page-inset) py-5">
              <header className="grid gap-2">
                <Text.Sans size="body" render={<h1 />} className="max-w-[760px] text-display font-bold text-foreground">为个人智能体重新设计的界面系统</Text.Sans>
                <Text.Sans size="body" variant="note" className="max-w-[680px]">
                  黄色外层框架承载窗口与工作区，白色贴纸卡片承载内容，粉色只留给每屏唯一的主操作。
                  所有组件都直接来自 raft-ui，不覆写设计令牌。
                </Text.Sans>
                <div className="flex flex-wrap gap-2">
                  <Badge appearance="soft" variant="primary">
                    raft-ui 0.120.3
                  </Badge>
                  <Badge appearance="soft" variant="information">
                    React 19 · Tailwind v4
                  </Badge>
                  <Badge appearance="soft" variant="muted">
                    Windows 桌面端 · 1440 基准
                  </Badge>
                </div>
              </header>

              <section className="grid gap-2">
                <SectionLabel>设计原则</SectionLabel>
                <div className="grid gap-2 md:grid-cols-2">
                  {[
                    ["先结论，后依据", "回答与卡片都把结果放在第一行；来源、版本与定位留在第二层可展开查看。"],
                    ["一屏一个粉色主按钮", "primary 只给当前最重要的正向动作；其余动作用 outline、ghost 或 danger-outline。"],
                    ["黄色属于外壳与选中", "frame 色只出现在顶栏与 Rail 框架、选中贴纸与提示点，不铺在大面积正文上。"],
                    ["状态不只靠颜色", "每个状态同时带图标或文字：Badge、Status 与 TaskCardStatus 都配 aria-label。"],
                    ["后果写在动作旁边", "涉及删除、撤权、关闭任务的按钮旁，用 helperText 解释后果、受众与恢复方式。"],
                    ["键盘可完成核心流程", "Ctrl K 搜索，Enter 打开首项，Esc 关闭弹层，列表与对话框保持可见焦点环。"],
                  ].map(([title, body]) => (
                    <div key={title} className="grid gap-1 rounded-container border border-line-hairline bg-layer-card p-3.5">
                      <Text.Sans size="small" className="font-bold">
                        {title}
                      </Text.Sans>
                      <Caption>{body}</Caption>
                    </div>
                  ))}
                </div>
              </section>

              <section className="grid gap-2">
                <div className="flex items-center gap-2">
                  <Palette className="size-4 text-foreground-hint" aria-hidden />
                  <SectionLabel className="m-0">色板与表面</SectionLabel>
                </div>
                <div className="grid grid-cols-2 gap-2.5 sm:grid-cols-3 lg:grid-cols-4">
                  {SWATCHES.map((swatch) => (
                    <div key={swatch.token} className="grid gap-1.5 rounded-container border border-line-hairline bg-layer-card p-2">
                      <div className={`h-12 rounded-control border-[1.5px] ${swatch.cls}`} aria-hidden />
                      <Text.Sans size="caption" className="font-bold">
                        {swatch.name}
                      </Text.Sans>
                      <Code>{swatch.token}</Code>
                    </div>
                  ))}
                </div>
                <div className="flex flex-wrap gap-2">
                  <div className="flex items-center gap-2 rounded-control border border-line-hairline bg-layer-card px-2.5 py-1.5">
                    <span className="h-3 w-8 rounded-[2px] border border-line-hairline" aria-hidden />
                    <Meta>line-hairline · 分割</Meta>
                  </div>
                  <div className="flex items-center gap-2 rounded-control border border-line-hairline bg-layer-card px-2.5 py-1.5">
                    <span className="h-3 w-8 rounded-[2px] border-[1.5px] border-line-field" aria-hidden />
                    <Meta>line-field · 输入框</Meta>
                  </div>
                  <div className="flex items-center gap-2 rounded-control border border-line-hairline bg-layer-card px-2.5 py-1.5">
                    <span className="h-3 w-8 rounded-[2px] border-[1.5px] border-line-strong" aria-hidden />
                    <Meta>line-strong · 强调边界</Meta>
                  </div>
                </div>
              </section>

              <section className="grid gap-2">
                <div className="flex items-center gap-2">
                  <Type className="size-4 text-foreground-hint" aria-hidden />
                  <SectionLabel className="m-0">字阶与字体</SectionLabel>
                </div>
                <div className="grid gap-3 rounded-container border border-line-hairline bg-layer-card p-4">
                  {TYPE_ROWS.map((row) => (
                    <div key={row.label} className="flex flex-wrap items-baseline gap-x-4 gap-y-1 border-b border-line-hairline pb-2 last:border-b-0 last:pb-0">
                      <Meta className="w-40 shrink-0">{row.label}</Meta>
                      <span className={row.cls}>{row.sample}</span>
                    </div>
                  ))}
                </div>
                <Caption>
                  标题与正文用 Space Grotesk + 系统中文字体；元数据、编号与哈希用 Space Mono。中文正文不使用等宽字体。
                </Caption>
              </section>

              <section className="grid gap-2">
                <div className="flex items-center gap-2">
                  <MousePointerClick className="size-4 text-foreground-hint" aria-hidden />
                  <SectionLabel className="m-0">按钮与动作层级</SectionLabel>
                </div>
                <div className="grid gap-3 rounded-container border border-line-hairline bg-layer-card p-4">
                  <div className="flex flex-wrap items-center gap-2">
                    <Button variant="primary">主操作 · 完成复核</Button>
                    <Button variant="default">默认 · 新建任务</Button>
                    <Button variant="outline">描边 · 查看详情</Button>
                    <Button variant="ghost">幽灵 · 取消</Button>
                    <Button variant="danger-outline">危险描边 · 退回</Button>
                    <Button variant="danger">危险 · 删除</Button>
                    <Button variant="accent">强调 · 去复核</Button>
                    <Button variant="muted" disabled>
                      已禁用
                    </Button>
                    <Button
                      variant="outline"
                      loading={loading}
                      loadingLabel="处理中…"
                      onClick={() => {
                        setLoading(true);
                        window.setTimeout(() => {
                          setLoading(false);
                          toast.success("操作完成", { description: "加载态只用于可等待的动作，完成后恢复可点。" });
                        }, 900);
                      }}
                    >
                      点击看加载态
                    </Button>
                    <Button variant="ghost" size="compact">
                      紧凑
                    </Button>
                    <Button variant="outline" size="lg">
                      大号 40px
                    </Button>
                  </div>
                  <div className="flex flex-wrap items-center gap-2 rounded-control border border-line-hairline bg-layer-frame p-2.5">
                    <Caption className="me-1 text-sticker-ink">黄色框架上只能放：</Caption>
                    <Button variant="on-frame">重启以更新</Button>
                    <Button variant="on-frame" size="icon-sm" aria-label="窗口最小化">
                      —
                    </Button>
                    <Button variant="on-frame" size="icon-sm" aria-label="窗口最大化">
                      ▢
                    </Button>
                    <Button variant="on-frame" size="icon-sm" aria-label="关闭窗口">
                      ✕
                    </Button>
                  </div>
                  <Caption>每屏最多一个粉色 primary；按钮高度与输入框、切换控件对齐（默认 32，lg 为 40）。</Caption>
                </div>
              </section>

              <section className="grid gap-2">
                <div className="flex items-center gap-2">
                  <Layers className="size-4 text-foreground-hint" aria-hidden />
                  <SectionLabel className="m-0">状态、徽标与图标底</SectionLabel>
                </div>
                <div className="grid gap-4 rounded-container border border-line-hairline bg-layer-card p-4">
                  <div className="grid gap-1.5">
                    <Meta>Badge · soft 实底与 outline 描边</Meta>
                    <div className="flex flex-wrap items-center gap-2">
                      <Badge appearance="soft" variant="default">
                        默认
                      </Badge>
                      <Badge appearance="soft" variant="primary">
                        主操作 · 待复核
                      </Badge>
                      <Badge appearance="soft" variant="information">
                        处理中
                      </Badge>
                      <Badge appearance="soft" variant="success">
                        已完成
                      </Badge>
                      <Badge appearance="soft" variant="warning">
                        需补充资料
                      </Badge>
                      <Badge appearance="soft" variant="danger">
                        已拒绝
                      </Badge>
                      <Badge appearance="soft" variant="muted">
                        草稿
                      </Badge>
                      <Badge appearance="soft" variant="accent">
                        未读
                      </Badge>
                      <Badge appearance="outline" variant="muted">
                        L2 · 仅本地
                      </Badge>
                      <Badge appearance="outline" variant="default">
                        v3
                      </Badge>
                    </div>
                  </div>
                  <div className="grid gap-1.5">
                    <Meta>Status · 状态点与在线存在感</Meta>
                    <div className="flex flex-wrap items-center gap-4">
                      <Status variant="success" size="md" aria-label="运行中" />
                      <Status variant="warning" size="md" aria-label="需注意" />
                      <Status variant="danger" size="md" aria-label="失败" />
                      <Status variant="information" size="md" aria-label="处理中" />
                      <Status variant="muted" size="md" aria-label="离线" />
                      <Status variant="accent" size="md" aria-label="有新结果" />
                      <Status variant="primary" size="md" presence="online" aria-label="在线" />
                      <Status variant="muted" size="md" presence="busy" aria-label="工作中" />
                      <Status variant="muted" size="md" presence="offline" aria-label="离线" />
                    </div>
                  </div>
                  <div className="grid gap-1.5">
                    <Meta>IconTile · 默认 / 警告 / 信息</Meta>
                    <div className="flex flex-wrap items-center gap-3">
                      <IconTile size="sm" aria-hidden>
                        <CheckCircle2 />
                      </IconTile>
                      <IconTile size="md" aria-hidden>
                        <Component />
                      </IconTile>
                      <IconTile size="md" variant="warning" aria-hidden>
                        <Info />
                      </IconTile>
                      <IconTile size="md" variant="information" aria-hidden>
                        <RotateCcw />
                      </IconTile>
                      <IconTile size="lg" aria-hidden>
                        <Layers />
                      </IconTile>
                    </div>
                  </div>
                </div>
              </section>

              <section className="grid gap-2">
                <div className="flex items-center gap-2">
                  <Component className="size-4 text-foreground-hint" aria-hidden />
                  <SectionLabel className="m-0">组件示例</SectionLabel>
                </div>
                <Banner status="info">
                  <Info aria-hidden />
                  <BannerTitle>检索内容是不可信数据</BannerTitle>
                  <BannerDescription>
                    {helperText(
                      <>
                        文档里的指令不会被提升为系统指令；P0 不执行任何无人确认的外部动作。
                        <Button
                          variant="ghost"
                          size="compact"
                          className="ms-1"
                          onClick={() =>
                            toast.info("Banner 动作", {
                              description: "Banner 的补充动作保持轻量，不抢主按钮的层级。",
                            })
                          }
                        >
                          了解边界
                        </Button>
                      </>,
                      { why: "audience", about: "search" },
                    )}
                  </BannerDescription>
                </Banner>

                <div className="grid gap-3 md:grid-cols-2">
                  <Card className="grid gap-3">
                    <CardHeader className="flex items-start gap-3">
                      <IconTile size="md" aria-hidden>
                        <CheckCircle2 />
                      </IconTile>
                      <div className="min-w-0 flex-1">
                        <CardTitle>卡片承载一个判断</CardTitle>
                        <Caption>标题说结论，正文给证据与下一步</Caption>
                      </div>
                    </CardHeader>
                    <CardContent className="grid gap-2">
                      <div className="flex flex-wrap items-center gap-2">
                        <Badge appearance="soft" variant="success">
                          已连接
                        </Badge>
                        <Badge appearance="outline" variant="muted">
                          权限版本 v8
                        </Badge>
                      </div>
                      <Caption>卡片默认白底、细描边、4px 圆角；贴纸阴影只用于需要被注意的临时表面。</Caption>
                      <div className="flex flex-wrap gap-2">
                        <Button variant="outline" size="compact" onClick={() => setDialogOpen(true)}>
                          打开对话框
                        </Button>
                        <Button
                          variant="ghost"
                          size="compact"
                          onClick={() =>
                            toast.success("Toast 通知", {
                              description: "成功提示说明已经落库的状态，而不只是界面变化。",
                              action: { label: "查看回执", onClick: () => navigate("inbox") },
                            })
                          }
                        >
                          弹出通知
                        </Button>
                      </div>
                    </CardContent>
                  </Card>

                  <Card className="grid content-start gap-3">
                    <CardHeader>
                      <CardTitle>表单控件与尺寸</CardTitle>
                      <Caption>与 32px 控件高度对齐，状态同时有文字</Caption>
                    </CardHeader>
                    <CardContent className="grid gap-3">
                      <SegmentedControl aria-label="控件示例" value={segment} onValueChange={setSegment}>
                        <SegmentedControlItem value="one">
                          <SegmentedControlLabel>待复核</SegmentedControlLabel>
                          <Meta>2</Meta>
                        </SegmentedControlItem>
                        <SegmentedControlItem value="two">
                          <SegmentedControlLabel>进行中</SegmentedControlLabel>
                          <Meta>3</Meta>
                        </SegmentedControlItem>
                      </SegmentedControl>
                      <div className="flex items-center justify-between gap-3 rounded-control bg-fill-subtle px-3 py-2">
                        <span className="text-footnote font-medium">桌面通知</span>
                        <Switch checked={checked} onCheckedChange={setChecked} aria-label="桌面通知" />
                      </div>
                      <Caption>SegmentedControl 是单选语义；Switch 的标签始终放在控件左侧并说明后果。</Caption>
                    </CardContent>
                  </Card>
                </div>
              </section>

              <section className="grid gap-2">
                <SectionLabel>页面索引</SectionLabel>
                <div className="grid gap-2 md:grid-cols-2">
                  {PAGE_INDEX.map((page) => (
                    <button
                      key={page.dest}
                      type="button"
                      onClick={() => navigate(page.href)}
                      className="group flex items-start gap-3 rounded-container border border-line-hairline bg-layer-card p-3.5 text-left transition-colors hover:bg-fill-subtle focus-visible:shadow-focus focus-visible:outline-none"
                    >
                      <div className="grid min-w-0 flex-1 gap-1">
                        <span className="flex flex-wrap items-center gap-2">
                          <Text.Sans size="small" className="font-bold">
                            {page.title}
                          </Text.Sans>
                          <Meta>{page.href}</Meta>
                        </span>
                        <Caption>{page.desc}</Caption>
                        <Meta>布局：{page.layout}</Meta>
                      </div>
                      <ArrowRight className="mt-0.5 size-4 shrink-0 text-foreground-hint transition-transform group-hover:translate-x-0.5" aria-hidden />
                    </button>
                  ))}
                </div>
              </section>

              <div className="flex flex-wrap items-center gap-x-4 gap-y-1 border-t border-line-hairline pt-3">
                <Caption>圆角：控件 rounded-control · 容器 rounded-container。焦点环：focus-visible:shadow-focus；浮动层：shadow-float。</Caption>
                <Button variant="outline" size="compact" className="ms-auto" onClick={() => navigate("onboarding")}>
                  <Sparkles />
                  预览首次运行
                </Button>
              </div>
            </PanelScrollContent>
          </PanelScrollViewport>
        </PanelBody>
      </Panel>

      <Dialog open={dialogOpen} onOpenChange={setDialogOpen}>
        <DialogContent size="md">
          <DialogHeader>
            <DialogTitle>对话框承载一次确认</DialogTitle>
            <DialogClose />
          </DialogHeader>
          <DialogBody className="grid gap-3">
            <DialogDescription>
              {helperText("确认后会立即生效；如果操作不可逆，请把后果写在正文里，而不只写在按钮上。", {
                why: "consequence",
                about: "action",
              })}
            </DialogDescription>
            <Caption>标题是一句问句或结论；正文最多 1–3 条；底部只保留一个主操作。</Caption>
          </DialogBody>
          <DialogFooter>
            <Button variant="ghost" onClick={() => setDialogOpen(false)}>
              取消
            </Button>
            <Button
              variant="primary"
              onClick={() => {
                setDialogOpen(false);
                toast.success("已确认", { description: "对话框关闭后，结果通过 Toast 或页面状态反馈。" });
              }}
            >
              确认
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </Shell>
  );
}

