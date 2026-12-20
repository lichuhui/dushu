export type TaskStatus =
  | "pending_confirm"
  | "pending"
  | "working"
  | "needs_input"
  | "review"
  | "done"
  | "rejected"
  | "cancelled";

export type TaskItem = {
  id: string;
  title: string;
  project: string;
  kind: string;
  status: TaskStatus;
  statusLabel: string;
  creator: string;
  assignee: string;
  due: string;
  remaining: string;
  summary: string;
  scope: string;
  checklist: string[];
  resultNote?: string;
  unread?: boolean;
  permissionVersion: string;
};

export const TASKS: TaskItem[] = [
  {
    id: "T-2026-0142",
    title: "核对《青岚山居改造方案 V3》",
    project: "青岚山居改造",
    kind: "文章核对",
    status: "review",
    statusLabel: "待我复核",
    creator: "林知远",
    assignee: "周遥",
    due: "12月22日 18:00",
    remaining: "剩余 2 天 4 时",
    summary: "检查数据引用与逻辑一致性，不修改原文。核对已完成，报告等待所有者复核。",
    scope: "《青岚山居改造方案 V3》快照 + 2 份允许参考资料",
    checklist: ["数据引用可定位", "前后数字与口径一致", "不修改原文，建议另存新版本"],
    resultNote: "5 条问题：1 条确认存在错误、3 条待复核、1 条未核验。",
    unread: true,
    permissionVersion: "权限版本 v8",
  },
  {
    id: "T-2026-0141",
    title: "汇总 12 月客户访谈的共性诉求",
    project: "青岚山居改造",
    kind: "资料整理",
    status: "review",
    statusLabel: "待我复核",
    creator: "林知远",
    assignee: "周遥",
    due: "12月21日 12:00",
    remaining: "剩余 1 天 22 时",
    summary: "从 6 份访谈纪要中提取共性诉求，按主题归类并标注来源片段。",
    scope: "6 份访谈纪要快照",
    checklist: ["每条结论附来源片段", "区分原话与归纳", "不写入长期记忆"],
    resultNote: "4 个主题，18 条来源引用，等待复核。",
    permissionVersion: "权限版本 v8",
  },
  {
    id: "T-2026-0143",
    title: "核对客户回访问题清单",
    project: "青岚山居改造",
    kind: "文章核对",
    status: "working",
    statusLabel: "处理中",
    creator: "林知远",
    assignee: "周遥",
    due: "12月23日 18:00",
    remaining: "剩余 3 天 4 时",
    summary: "核对回访问题是否与已确认的访谈结论重复或矛盾。",
    scope: "《客户回访问题清单 v1》+ 访谈结论速览",
    checklist: ["问题不与既有结论重复", "引用数字与预算表一致", "保留原问题措辞"],
    permissionVersion: "权限版本 v8",
  },
  {
    id: "T-2026-0144",
    title: "整理供应商报价差异表",
    project: "季度复盘",
    kind: "资料整理",
    status: "pending",
    statusLabel: "待接收",
    creator: "林知远",
    assignee: "周遥",
    due: "12月24日 18:00",
    remaining: "等待周遥接收",
    summary: "将三份供应商报价按材料项对齐，输出差异表。",
    scope: "3 份报价单快照",
    checklist: ["只列可核对条目", "缺项明确标注", "不改动原始报价"],
    permissionVersion: "权限版本 v8",
  },
  {
    id: "T-2026-0145",
    title: "补充《消防指引》正式版全文",
    project: "青岚山居改造",
    kind: "文章核对",
    status: "needs_input",
    statusLabel: "需补充资料",
    creator: "林知远",
    assignee: "周遥",
    due: "12月22日 12:00",
    remaining: "等待你补充资料",
    summary: "周遥请求补充《2025 年山区民宿消防指引》正式版全文，用于核对第 3.1 节条款编号。",
    scope: "《青岚山居改造方案 V3》快照 + 1 份参考",
    checklist: ["定位条款编号", "核对引用表述", "仅比对授权资料"],
    resultNote: "已核验部分：3 处；受阻：1 处（第 3.1 节条款编号缺少正式版全文）。",
    permissionVersion: "权限版本 v8",
  },
  {
    id: "T-2026-0138",
    title: "校对《青岚山居改造方案 V2》目录编号",
    project: "青岚山居改造",
    kind: "文章核对",
    status: "done",
    statusLabel: "已完成",
    creator: "林知远",
    assignee: "周遥",
    due: "12月10日 18:00",
    remaining: "12月10日 完成",
    summary: "已复核并关闭，采纳项已另存为 V3。",
    scope: "《青岚山居改造方案 V2》快照",
    checklist: ["目录与正文章节号一致", "图表编号连续"],
    resultNote: "采纳 4 项，关闭任务；V2 原件保持不变。",
    permissionVersion: "权限版本 v7",
  },
  {
    id: "T-2026-0139",
    title: "整理现场勘察照片说明",
    project: "青岚山居改造",
    kind: "资料整理",
    status: "working",
    statusLabel: "处理中 · 已退回重做",
    creator: "林知远",
    assignee: "周遥",
    due: "12月23日 18:00",
    remaining: "剩余 3 天 4 时 · 已退回重做",
    summary: "复核时退回：照片说明混入未在资料中出现的推测；任务已回到处理中，周遥按退回理由重做。",
    scope: "12 张勘察照片说明",
    checklist: ["只写照片可见内容", "不补充未拍摄区域"],
    resultNote: "复核已退回，任务回到处理中；退回理由已写入任务线程，不新建任务。",
    permissionVersion: "权限版本 v8",
  },
  {
    id: "T-2026-0137",
    title: "整理《供应商联系人》字段映射",
    project: "青岚山居改造",
    kind: "资料整理",
    status: "cancelled",
    statusLabel: "已取消",
    creator: "林知远",
    assignee: "周遥",
    due: "12月06日 18:00",
    remaining: "12月06日 已取消",
    summary: "创建者取消了任务；历史记录保留，不会改变其他任务状态。",
    scope: "《供应商联系人》表格快照（L3）",
    checklist: ["只做字段映射", "不读取其他项目"],
    resultNote: "已取消；可复制为新任务重新发起，历史状态不会被改写。",
    permissionVersion: "权限版本 v7",
  },
];

export type Finding = {
  id: string;
  level: "high" | "medium" | "low" | "unverified";
  levelLabel: string;
  title: string;
  detail: string;
  where: string;
  basis: string;
  suggestion: string;
  decision: "pending" | "accepted" | "rejected";
};

export const TASK_0142_FINDINGS: Finding[] = [
  {
    id: "f1",
    level: "high",
    levelLabel: "高 · 确认存在错误",
    title: "造价数字与《预算明细表 V2》合计不一致",
    detail: "方案 2.3 节写「工程总造价约 128 万元」，预算明细表合计行为 121.6 万元，差 6.4 万元。",
    where: "《青岚山居改造方案 V3》· 第 2.3 节 · 片段 #c-0412",
    basis: "《预算明细表 V2》· 表 3 合计行 · 片段 #c-0187",
    suggestion: "改为「约 121.6 万元（依据《预算明细表 V2》合计）」。",
    decision: "pending",
  },
  {
    id: "f2",
    level: "medium",
    levelLabel: "中 · 待复核",
    title: "消防指引条款编号可能写错",
    detail: "方案 3.1 节引用《2025 年山区民宿消防指引》第 4.2 条；现有资料只能定位到第 4.1 条，且缺少正式版全文。",
    where: "《青岚山居改造方案 V3》· 第 3.1 节 · 片段 #c-0455",
    basis: "《2025 年山区民宿消防指引》· 第 4.1 条 · 片段 #c-0309（节选）",
    suggestion: "先补充正式版全文；在确认前不要改动条款编号。",
    decision: "pending",
  },
  {
    id: "f3",
    level: "medium",
    levelLabel: "中 · 待复核",
    title: "「工期 90 天」与排期表口径不同",
    detail: "方案第 4 节写「工期 90 天」，施工排期表为 92 个日历天。两者一个按工作日、一个按日历天，文中没有注明。",
    where: "《青岚山居改造方案 V3》· 第 4 节 · 片段 #c-0478",
    basis: "《施工排期表》· 第 2 行 · 片段 #c-0231",
    suggestion: "统一口径或加注「92 个日历天（约 90 个工作日）」。",
    decision: "pending",
  },
  {
    id: "f4",
    level: "low",
    levelLabel: "低 · 未找到依据",
    title: "「位于青岚山南麓」在授权资料中没有出处",
    detail: "方案第 1 节的位置描述在本次授权的资料中都没有可定位的原文。",
    where: "《青岚山居改造方案 V3》· 第 1 节 · 片段 #c-0390",
    basis: "未在授权资料中找到依据",
    suggestion: "补充来源，或删除方位描述。",
    decision: "pending",
  },
  {
    id: "f5",
    level: "unverified",
    levelLabel: "未核验",
    title: "「预计年入住率 62%」不在授权资料范围",
    detail: "该数字来自外部市场报告，不属于任务快照或允许参考资料。按照边界，周遥没有检索该报告，也不联网。",
    where: "《青岚山居改造方案 V3》· 第 5 节 · 片段 #c-0501",
    basis: "无（超出授权资料范围）",
    suggestion: "如需核验，请把报告加入本项目资料后新建核对任务。",
    decision: "pending",
  },
];

export type Citation = {
  index: number;
  title: string;
  locator: string;
  chunk: string;
  updated: string;
  snippet: string;
  docId: string;
};

export const CITATIONS: Citation[] = [
  {
    index: 1,
    title: "青岚山居改造方案 V3",
    locator: "第 2.3 节",
    chunk: "c-0412",
    updated: "12-16",
    snippet: "工程总造价约 128 万元，其中主体改造 74 万元、庭院与景观 38 万元…",
    docId: "doc-plan-v3",
  },
  {
    index: 2,
    title: "预算明细表 V2",
    locator: "表 3 合计行",
    chunk: "c-0187",
    updated: "12-15",
    snippet: "合计 121.60 万元（主体改造 71.20、庭院与景观 36.40、预备费 14.00）。",
    docId: "doc-budget-v2",
  },
  {
    index: 3,
    title: "施工排期表",
    locator: "第 2 行",
    chunk: "c-0231",
    updated: "12-14",
    snippet: "总工期 92 个日历天，计划开工 2027-03-01，计划完工 2027-05-31。",
    docId: "doc-schedule",
  },
  {
    index: 4,
    title: "2025 年山区民宿消防指引（节选）",
    locator: "第 4.1 条",
    chunk: "c-0309",
    updated: "12-12",
    snippet: "4.1 疏散楼梯净宽度不应小于 1.10m；4.2 条内容未包含在本次导入节选中。",
    docId: "doc-fire",
  },
];

export type ProjectDoc = {
  id: string;
  title: string;
  version: string;
  kind: string;
  size: string;
  updated: string;
  sha: string;
  status: "queued" | "parsing" | "graphing" | "vectorizing" | "ready" | "failed";
  statusLabel: string;
  progress?: string;
  level: "L1" | "L2" | "L3";
  note: string;
  excerpt: string;
};

export type Project = {
  id: string;
  name: string;
  visibility: "private" | "shared";
  visibilityLabel: string;
  dataset: string;
  summary: string;
  updated: string;
  members: string[];
  docs: ProjectDoc[];
};

export const PROJECTS: Project[] = [
  {
    id: "qinglan",
    name: "青岚山居改造",
    visibility: "private",
    visibilityLabel: "私有项目",
    dataset: "ds_qinglan",
    summary: "民宿改造方案、预算与施工排期的核对资料。所有者 林知远；周遥 仅在任务期间获得单篇快照授权。",
    updated: "12-19 10:52",
    members: ["林知远"],
    docs: [
      {
        id: "doc-plan-v3",
        title: "青岚山居改造方案 V3",
        version: "v3",
        kind: "文稿",
        size: "186 KB",
        updated: "12-16 21:40",
        sha: "9f2a41c7…e08b",
        status: "ready",
        statusLabel: "已就绪",
        level: "L2",
        note: "当前有效版本。V1、V2 保留为历史版本，可追溯但默认不参与检索。",
        excerpt: "2.3 工程总造价约 128 万元，其中主体改造 74 万元、庭院与景观 38 万元…",
      },
      {
        id: "doc-budget-v2",
        title: "预算明细表 V2",
        version: "v2",
        kind: "表格",
        size: "42 KB",
        updated: "12-15 16:05",
        sha: "3c7e90aa…41d2",
        status: "ready",
        statusLabel: "已就绪",
        level: "L2",
        note: "项目内预算口径以此版本为准。",
        excerpt: "表 3 合计：121.60 万元（主体改造 71.20、庭院与景观 36.40、预备费 14.00）。",
      },
      {
        id: "doc-schedule",
        title: "施工排期表",
        version: "v1",
        kind: "表格",
        size: "18 KB",
        updated: "12-14 09:22",
        sha: "b18c5d33…7a90",
        status: "ready",
        statusLabel: "已就绪",
        level: "L2",
        note: "含开工、完工与各阶段里程碑。",
        excerpt: "总工期 92 个日历天，计划开工 2027-03-01，计划完工 2027-05-31。",
      },
      {
        id: "doc-fire",
        title: "2025 年山区民宿消防指引（节选）",
        version: "v1",
        kind: "PDF",
        size: "1.2 MB",
        updated: "12-12 14:30",
        sha: "77e1b248…c5f6",
        status: "ready",
        statusLabel: "已就绪",
        level: "L2",
        note: "仅导入了第 1–3 章与第 4.1 条节选，缺少第 4.2 条。",
        excerpt: "4.1 疏散楼梯净宽度不应小于 1.10m。",
      },
      {
        id: "doc-quote-03",
        title: "供应商报价单-03",
        version: "v1",
        kind: "PDF",
        size: "860 KB",
        updated: "12-19 10:44",
        sha: "5da6f011…9be3",
        status: "vectorizing",
        statusLabel: "向量化中",
        progress: "68%",
        level: "L2",
        note: "建图已完成，正在建立向量与关键词索引；完成前不参与问答检索。",
        excerpt: "（索引完成后可查看原文片段）",
      },
      {
        id: "doc-site-notes",
        title: "现场勘察照片说明",
        version: "v1",
        kind: "文稿",
        size: "64 KB",
        updated: "12-19 10:46",
        sha: "a204c8de…61ff",
        status: "parsing",
        statusLabel: "解析中",
        progress: "24%",
        level: "L2",
        note: "正在解析文本与图片说明；可取消，不会留下半成品版本。",
        excerpt: "（解析完成后可查看原文片段）",
      },
    ],
  },
  {
    id: "review",
    name: "季度复盘",
    visibility: "shared",
    visibilityLabel: "共享给 1 人",
    dataset: "ds_review",
    summary: "季度经营与项目复盘资料，已共享给成员 许安（可更新，不可删除与再次分享）。",
    updated: "12-18 17:10",
    members: ["林知远", "许安"],
    docs: [
      {
        id: "doc-review-q4",
        title: "Q4 复盘提纲",
        version: "v2",
        kind: "文稿",
        size: "88 KB",
        updated: "12-18 17:10",
        sha: "e60a3b97…2d41",
        status: "ready",
        statusLabel: "已就绪",
        level: "L2",
        note: "许安 可更新，不可删除或再次分享。",
        excerpt: "本季度共完成 14 项交付，其中 3 项延期，主要原因集中在资料补充环节。",
      },
      {
        id: "doc-review-quotes",
        title: "供应商报价汇总",
        version: "v1",
        kind: "表格",
        size: "36 KB",
        updated: "12-17 11:26",
        sha: "1f5c9a02…7c8d",
        status: "ready",
        statusLabel: "已就绪",
        level: "L2",
        note: "用于「整理供应商报价差异表」任务。",
        excerpt: "共 3 家供应商报价，材料项 18 项，其中 4 项存在缺项。",
      },
    ],
  },
  {
    id: "writing",
    name: "写作模板",
    visibility: "private",
    visibilityLabel: "私有项目",
    dataset: "ds_writing",
    summary: "个人常用的说明文、邮件与提纲模板。",
    updated: "12-11 08:30",
    members: ["林知远"],
    docs: [
      {
        id: "doc-template-1",
        title: "项目说明模板",
        version: "v1",
        kind: "文稿",
        size: "22 KB",
        updated: "12-11 08:30",
        sha: "c3d4e5f6…8899",
        status: "ready",
        statusLabel: "已就绪",
        level: "L1",
        note: "L1 资料：经授权后可用于云端模型。",
        excerpt: "一、背景；二、目标；三、范围；四、里程碑；五、风险与应对。",
      },
    ],
  },
];

export type Member = {
  id: string;
  name: string;
  role: string;
  kind: "owner" | "member" | "agent" | "service";
  subtitle: string;
  handle: string;
  joined: string;
  presence: string;
  access: { project: string; level: string; detail: string; canDelete?: boolean; canShare?: boolean }[];
  note: string;
};

export const MEMBERS: Member[] = [
  {
    id: "lin",
    name: "林知远",
    role: "所有者",
    kind: "owner",
    subtitle: "本机账号 · 创建于 2026-11-02",
    handle: "lin@dushu.local",
    joined: "2026-11-02",
    presence: "在线",
    access: [
      { project: "全部项目（3）", level: "所有者", detail: "可查看、更新、删除、分享、管理成员与恢复备份", canDelete: true, canShare: true },
    ],
    note: "所有者至少保留 1 位；转让所有权需要本机解锁确认。",
  },
  {
    id: "xu",
    name: "许安",
    role: "协作助理",
    kind: "member",
    subtitle: "协作助理 · 加入于 2026-12-01",
    handle: "xu@dushu.local",
    joined: "2026-12-01",
    presence: "离线",
    access: [
      { project: "季度复盘", level: "可更新", detail: "共享项目 read + write：可查看与更新资料；默认禁止删除与再次分享", canShare: false },
      { project: "青岚山居改造", level: "无访问", detail: "未授权；不显示在对方的项目列表中" },
    ],
    note: "角色只是模板：实际授权按项目数据集逐项生效，并在服务端与检索 ACL 双重校验。",
  },
  {
    id: "zhouyao",
    name: "周遥",
    role: "提交助理",
    kind: "agent",
    subtitle: "提交助理 · 内置模型 Qwen3-14B（本地）",
    handle: "agent-zhouyao",
    joined: "2026-11-05",
    presence: "工作中",
    access: [
      { project: "按任务授权单篇快照", level: "任务 read + 提交箱 write", detail: "仅在任务期间读取 task_input 单篇快照，并把结果写入本人提交箱；任务关闭后自动撤权", canShare: false },
    ],
    note: "周遥 不是「青岚山居改造」的常驻成员；作为提交助理，仅通过 task_input 快照提交结果；当前 T-2026-0142 的权限版本为 v8。",
  },
  {
    id: "checker",
    name: "核对助手",
    role: "服务身份",
    kind: "service",
    subtitle: "AC-1217-01 · 仅供任务 worker 调用",
    handle: "svc-checker-01",
    joined: "2026-11-20",
    presence: "运行中",
    access: [
      { project: "不适用", level: "无界面登录", detail: "不能直接访问 UI；只接受核心服务的任务调用，权限随任务边界" },
    ],
    note: "服务身份不可被交互式登录；撤销后未完成任务会立即暂停。",
  },
];

export type InboxItem = {
  id: string;
  kind: "任务" | "权限与安全" | "系统";
  title: string;
  body: string;
  time: string;
  group: "今天" | "昨天";
  unread: boolean;
  actionable?: string;
  href?: string;
};

export const INBOX: InboxItem[] = [
  {
    id: "in-1",
    kind: "任务",
    title: "周遥提交了核对报告：5 条问题待你复核",
    body: "《青岚山居改造方案 V3》核对完成：1 条确认存在错误、3 条待复核、1 条未核验。原文未修改。",
    time: "10:52",
    group: "今天",
    unread: true,
    actionable: "去复核",
    href: "tasks?task=T-2026-0142",
  },
  {
    id: "in-2",
    kind: "任务",
    title: "周遥请求补充资料",
    body: "需要《2025 年山区民宿消防指引》正式版全文，用于核对方案第 3.1 节的条款编号。已核验部分不受影响。",
    time: "10:41",
    group: "今天",
    unread: true,
    actionable: "补充资料",
    href: "tasks?task=T-2026-0145&view=supplement",
  },
  {
    id: "in-3",
    kind: "权限与安全",
    title: "已撤回 周遥 的任务快照访问",
    body: "task_input 快照权限已撤销；1 个活动任务已暂停并保留检查点；历史检索缓存已清理。权限版本 v7 → v8。",
    time: "昨天 18:20",
    group: "昨天",
    unread: true,
    actionable: "查看回执",
    href: "members?member=zhouyao",
  },
  {
    id: "in-4",
    kind: "系统",
    title: "本地备份完成",
    body: "bk-20261218-0300 · 128 MB · 校验通过。备份只写入本机磁盘，未上传到任何云端位置。",
    time: "昨天 03:00",
    group: "昨天",
    unread: false,
    actionable: "查看备份",
    href: "settings?section=backup",
  },
  {
    id: "in-5",
    kind: "系统",
    title: "记忆条目已完成物理擦除",
    body: "「周末不提醒」删除回执：逻辑删除 → 缓存清理 → 原始副本删除 → 物理压缩 → 备份轮换完成，已于 12-18 03:00 确认不可恢复。",
    time: "昨天 03:00",
    group: "昨天",
    unread: false,
    actionable: "查看回执",
    href: "memory?view=deletion",
  },
];

export type MemoryEntry = {
  id: string;
  title: string;
  body: string;
  kind: "偏好" | "事实" | "冲突" | "历史";
  status: string;
  tone: "success" | "warning" | "danger" | "muted" | "information";
  source: string;
  scope: string;
  updated: string;
};

export const MEMORY_LONG_TERM: MemoryEntry[] = [
  {
    id: "m-1",
    title: "回答先给结论，再给依据",
    body: "周遥 的所有回答先给出一句结论，再列出依据片段；涉及数字时标注来源文档与版本。",
    kind: "偏好",
    status: "生效中",
    tone: "success",
    source: "2026-12-10 · 林知远 在对话中显式保存",
    scope: "仅本机 · 所有项目通用",
    updated: "12-10 09:12",
  },
  {
    id: "m-2",
    title: "青岚山居改造的预算口径以《预算明细表 V2》为准",
    body: "当方案正文与预算明细表不一致时，以《预算明细表 V2》的合计行为准，并在核对结果中说明差异。",
    kind: "事实",
    status: "生效中",
    tone: "success",
    source: "2026-12-15 · 由对话「预算按哪版」保存",
    scope: "项目 青岚山居改造 · 私有",
    updated: "12-15 17:02",
  },
  {
    id: "m-3",
    title: "周遥 称呼为「周遥」，不使用敬语",
    body: "在任务摘要与复核报告中直接称呼执行者姓名，不添加「您」。",
    kind: "偏好",
    status: "生效中",
    tone: "success",
    source: "2026-12-09 · 林知远 显式保存",
    scope: "仅本机 · 所有项目通用",
    updated: "12-09 20:41",
  },
  {
    id: "m-4",
    title: "预算口径的旧记录（已被替换）",
    body: "2026-11 曾记录「预算以《预算明细表 V1》为准」，已被 12-15 的新记录替换。",
    kind: "历史",
    status: "历史版本",
    tone: "muted",
    source: "2026-11-28 · 由对话保存；2026-12-15 被替换",
    scope: "项目 青岚山居改造 · 私有",
    updated: "11-28 15:20",
  },
];

export const MEMORY_CONFLICTS: MemoryEntry[] = [
  {
    id: "c-1",
    title: "施工周期：90 天还是 92 天？",
    body: "会话记忆记录你说过「工期 90 天」；项目资料《施工排期表》为 92 个日历天。两条来源都保留，等待你裁决是否记为冲突事实。",
    kind: "冲突",
    status: "待裁决",
    tone: "warning",
    source: "会话记忆 12-18 · 资料《施工排期表》第 2 行",
    scope: "项目 青岚山居改造 · 私有",
    updated: "12-18 10:07",
  },
  {
    id: "c-2",
    title: "「周末不提醒」待确认是否长期生效",
    body: "你在 12-13 的对话中提到「周末尽量别提醒我」。这是单次偏好还是长期偏好？确认后才会写入长期记忆。",
    kind: "冲突",
    status: "待确认",
    tone: "warning",
    source: "会话记忆 12-13 · 未显式保存",
    scope: "仅本机 · 所有项目通用",
    updated: "12-13 21:18",
  },
];

export type DeletionReceipt = {
  id: string;
  title: string;
  reason: string;
  requested: string;
  steps: { label: string; detail: string; time: string; state: "done" | "active" | "pending" }[];
};

export const DELETION_RECEIPTS: DeletionReceipt[] = [
  {
    id: "d-1",
    title: "记忆条目「周末不提醒」",
    reason: "林知远 手动删除",
    requested: "2026-11-18 22:10",
    steps: [
      { label: "逻辑删除", detail: "条目立刻从检索与回答中移除", time: "11-18 22:10", state: "done" },
      { label: "缓存清理", detail: "3 个会话的检索缓存已失效", time: "11-18 22:10", state: "done" },
      { label: "原始副本删除", detail: "源事实文档与原始数据副本已删除", time: "11-18 22:11", state: "done" },
      { label: "物理压缩", detail: "存储空间完成物理压缩，当前数据库不再留存记录", time: "11-18 22:12", state: "done" },
      { label: "备份轮换", detail: "旧快照按 7 日 + 4 周保留策略全部轮换完，确认不可恢复", time: "12-18 03:00", state: "done" },
      { label: "成员访问复核", detail: "恢复任何备份前都会先重放本删除台账", time: "持续生效", state: "done" },
    ],
  },
  {
    id: "d-2",
    title: "资料《供应商联系人-个人》",
    reason: "林知远 删除；包含 L3 个人联系信息",
    requested: "2026-12-18 09:30",
    steps: [
      { label: "逻辑删除", detail: "已从项目检索范围移除", time: "12-18 09:30", state: "done" },
      { label: "活动任务检查", detail: "无活动任务引用该资料", time: "12-18 09:30", state: "done" },
      { label: "缓存清理", detail: "向量与关键词索引已失效", time: "12-18 09:31", state: "done" },
      { label: "原始副本删除", detail: "原始文件副本已从项目目录删除", time: "12-18 09:31", state: "done" },
      { label: "物理压缩", detail: "当前数据库已完成物理压缩", time: "12-18 09:32", state: "done" },
      { label: "备份轮换", detail: "12-20 03:00 的下一次备份已不含该资料；旧周备份按 4 周保留策略轮换后才完成物理擦除", time: "预计 2027-01-17 03:00", state: "active" },
      { label: "物理擦除确认", detail: "备份轮换完成后确认所有旧快照均不可恢复", time: "未完成", state: "pending" },
    ],
  },
];

export type NotificationItem = {
  id: string;
  title: string;
  body: string;
  time: string;
  unread: boolean;
  icon: "task" | "lock" | "backup";
  href: string;
};

export const NOTIFICATIONS: NotificationItem[] = [
  {
    id: "n-1",
    title: "核对报告待复核",
    body: "周遥 提交了《青岚山居改造方案 V3》的核对结果：5 条问题。",
    time: "10:52",
    unread: true,
    icon: "task",
    href: "tasks?task=T-2026-0142",
  },
  {
    id: "n-2",
    title: "任务需要补充资料",
    body: "T-2026-0145 等待你补充《消防指引》正式版全文。",
    time: "10:41",
    unread: true,
    icon: "task",
    href: "tasks?task=T-2026-0145&view=supplement",
  },
  {
    id: "n-3",
    title: "任务快照权限已撤销",
    body: "周遥 的任务快照访问已撤销，活动任务已暂停并保留检查点。",
    time: "昨天",
    unread: true,
    icon: "lock",
    href: "members?member=zhouyao",
  },
  {
    id: "n-4",
    title: "本地备份完成",
    body: "bk-20261218-0300 · 128 MB · 校验通过。",
    time: "昨天",
    unread: false,
    icon: "backup",
    href: "settings?section=backup",
  },
];

export const BACKUPS = [
  { id: "bk-20261218-0300", created: "12-18 03:00", kind: "自动 · 增量", size: "128 MB", note: "校验通过 · 含权限版本 v8", current: true },
  { id: "bk-20261217-0300", created: "12-17 03:00", kind: "自动 · 增量", size: "126 MB", note: "校验通过 · 权限版本 v7", current: false },
  { id: "bk-20261214-0300", created: "12-14 03:00", kind: "自动 · 增量", size: "121 MB", note: "校验通过 · 权限版本 v7", current: false },
  { id: "bk-20261207-0200", created: "12-07 02:00", kind: "手动 · 完整", size: "1.1 GB", note: "校验通过 · 首次完整备份", current: false },
];

export const MEMORY_MODES = [
  { value: "temporary", label: "临时", description: "不写会话记忆，不做长期沉淀。" },
  { value: "standard", label: "标准", description: "保存短期问答，默认 72 小时后自动过期并清理消息，不自动桥接永久图。" },
  { value: "learning", label: "学习", description: "你事先同意后，会话结束执行 improve，并提示 QA 与轨迹可能进入长期记忆。" },
] as const;