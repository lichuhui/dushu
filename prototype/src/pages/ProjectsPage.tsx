import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  CheckCircle2,
  ChevronRight,
  FileCode2,
  FilePlus2,
  FileSpreadsheet,
  FileText,
  FolderClosed,
  FolderLock,
  FolderSync,
  Loader2,
  Plus,
  RefreshCw,
  ShieldCheck,
  Trash2,
  Upload,
  X,
} from "lucide-react";
import {
  Badge,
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
  PanelSection,
  PanelTitle,
  ScrollArea,
  SegmentedControl,
  SegmentedControlCount,
  SegmentedControlItem,
  SegmentedControlLabel,
  Text,
  helperText,
  useToast,
} from "@botiverse/raft-ui";
import type {
  ChunkMapping,
  DataClass,
  DeletionReceipt,
  DocumentDetail,
  DocumentSummary,
  DocumentVersionSummary,
  ImportJob,
  ProjectSummary,
} from "@/lib/api";
import { errorText, formatDateTime, useResolvedClient } from "@/lib/live";
import { useNavigation } from "@/lib/router";
import { Shell } from "@/shell/Shell";
import { Caption, Meta } from "@/ui/Text";
import { FieldRow, SearchField, ToneBadge } from "@/ui/Page";

const ACTIVE_STAGES = new Set(["queued", "parsing", "graph_building", "vectorizing"]);

const STAGE_LABELS: Record<string, string> = {
  queued: "排队中",
  parsing: "解析中",
  graph_building: "建图中",
  vectorizing: "向量化中",
  ready: "就绪",
  failed: "失败",
  cancelled: "已取消",
};

const ERROR_LABELS: Record<string, string> = {
  secret_detected: "检测到敏感凭据",
  unsupported_format: "格式不支持",
  format_error: "格式不支持或文件损坏",
  permission_denied: "无权写入该数据集",
  source_integrity_failed: "原件校验失败",
  document_too_large: "文件超过 20 MB",
  budget_exceeded: "超出处理预算",
  backend_unavailable: "索引后端暂不可用",
  backend_error: "索引后端出错",
  transient_io: "临时读写错误",
  timeout: "处理超时",
};

type FilterId = "all" | "ready" | "processing" | "error";

function bucketForStatus(status: string): Exclude<FilterId, "all"> {
  if (status === "ready") return "ready";
  if (status === "failed") return "error";
  return "processing";
}

function mediaLabel(mediaType: string): string {
  if (mediaType.includes("pdf")) return "PDF";
  if (mediaType.includes("wordprocessingml")) return "DOCX";
  if (mediaType.includes("markdown")) return "Markdown";
  if (mediaType === "text/note") return "手动笔记";
  return "TXT";
}

function mediaIcon(mediaType: string) {
  if (mediaType.includes("wordprocessingml")) return <FileSpreadsheet />;
  if (mediaType.includes("pdf")) return <FileText />;
  return <FileCode2 />;
}

function docTone(status: string) {
  if (status === "ready") return "success" as const;
  if (status === "failed") return "danger" as const;
  if (status === "cancelled") return "muted" as const;
  return "information" as const;
}

function latestJobFor(jobs: ImportJob[], documentId: string): ImportJob | undefined {
  let latest: ImportJob | undefined;
  for (const job of jobs) {
    if (job.document_id !== documentId) continue;
    if (!latest || (job.updated_at ?? "") >= (latest.updated_at ?? "")) latest = job;
  }
  return latest;
}

function errorSummary(job: ImportJob | undefined): string {
  if (!job) return "";
  if (!job.error_category && !job.error_message) return "";
  const category = job.error_category ? (ERROR_LABELS[job.error_category] ?? job.error_category) : "未知错误";
  return job.error_message ? `${category}：${job.error_message}` : category;
}

function isActiveJob(job: ImportJob | undefined): job is ImportJob {
  return Boolean(job && ACTIVE_STAGES.has(job.stage));
}

function docStatusLabel(doc: DocumentSummary, job: ImportJob | undefined): string {
  const stage = job && ACTIVE_STAGES.has(job.stage) ? job.stage : doc.status;
  return STAGE_LABELS[stage] ?? stage;
}

function bytesLabel(bytes: number): string {
  if (bytes >= 1024 ** 2) return `${(bytes / 1024 ** 2).toFixed(1)} MB`;
  if (bytes >= 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${bytes} B`;
}

function DocRow({
  doc,
  projectName,
  datasetName,
  job,
  selected,
  busy,
  onOpen,
}: {
  doc: DocumentSummary;
  projectName?: string;
  datasetName?: string;
  job?: ImportJob;
  selected: boolean;
  busy: boolean;
  onOpen: () => void;
}) {
  return (
    <button
      type="button"
      onClick={onOpen}
      aria-pressed={selected}
      className={`flex w-full items-start gap-3 rounded-container border p-3 text-left transition-colors focus-visible:shadow-focus focus-visible:outline-none ${
        selected
          ? "border-sticker-ink bg-fill-medium"
          : "border-line-hairline bg-layer-card hover:bg-fill-subtle"
      }`}
    >
      <IconTile size="sm" aria-hidden>
        {mediaIcon(doc.media_type)}
      </IconTile>
      <span className="min-w-0 flex-1">
        <span className="flex flex-wrap items-center gap-2">
          <Text.Sans size="small" className="font-bold">
            {doc.title}
          </Text.Sans>
          <Meta>v{doc.current_version}</Meta>
          <ToneBadge tone={job?.stage === "failed" ? "danger" : docTone(doc.status)}>
            {docStatusLabel(doc, job)}
          </ToneBadge>
          <Badge appearance="outline" variant="muted">
            {doc.data_class}
          </Badge>
        </span>
        <span className="mt-1 flex flex-wrap items-center gap-x-2 gap-y-1">
          <Caption>
            {projectName ? `${projectName} · ` : ""}
            {datasetName ? `${datasetName} · ` : ""}
            {mediaLabel(doc.media_type)} · 更新 {formatDateTime(doc.updated_at)}
          </Caption>
          <Meta className="ms-auto shrink-0 font-mono">sha {doc.current_hash.slice(0, 8)}</Meta>
        </span>
        {job && (job.stage === "failed" || job.error_message) ? (
          <span className="mt-1 block">
            <Caption>{errorSummary(job)}</Caption>
          </span>
        ) : null}
        {isActiveJob(job) && busy ? (
          <span className="mt-1 block">
            <Caption>
              {job.stage} · 第 {job.attempts}/{job.max_attempts} 次 · 完成前不参与问答检索
            </Caption>
          </span>
        ) : null}
      </span>
    </button>
  );
}

function DocDetailPanel({
  detail,
  loading,
  project,
  datasetName,
  jobs,
  onClose,
  onReload,
  onError,
}: {
  detail: DocumentDetail | null;
  loading: boolean;
  project: ProjectSummary | null;
  datasetName: string;
  jobs: ImportJob[];
  onClose: () => void;
  onReload: () => Promise<void>;
  onError: (message: string | null) => void;
}) {
  const { api } = useResolvedClient();
  const toast = useToast();
  const { navigate } = useNavigation();
  const versionInputRef = useRef<HTMLInputElement>(null);
  const [version, setVersion] = useState<number | null>(null);
  const [chunkId, setChunkId] = useState("");
  const [chunkText, setChunkText] = useState("");
  const [chunkLoading, setChunkLoading] = useState(false);
  const [busy, setBusy] = useState(false);
  const [deleteOpen, setDeleteOpen] = useState(false);
  const [receipt, setReceipt] = useState<DeletionReceipt | null>(null);

  useEffect(() => {
    if (!detail) {
      setVersion(null);
      setChunkId("");
      setChunkText("");
      return;
    }
    const latest = detail.versions[detail.versions.length - 1];
    setVersion(latest?.version ?? detail.current_version);
    setChunkId("");
    setChunkText("");
  }, [detail?.id, detail?.current_version]);

  const activeVersion: DocumentVersionSummary | null = detail
    ? detail.versions.find((item) => item.version === version) ??
      detail.versions[detail.versions.length - 1] ??
      null
    : null;

  const loadChunk = async (chunk: ChunkMapping) => {
    if (!api) return;
    setChunkId(chunk.id);
    setChunkLoading(true);
    onError(null);
    try {
      const source = await api.getChunkSource(chunk.id);
      setChunkText(source.text);
    } catch (err) {
      setChunkText("");
      onError(errorText(err));
    } finally {
      setChunkLoading(false);
    }
  };

  const uploadVersion = async (file: File) => {
    if (!api || !detail) return;
    setBusy(true);
    onError(null);
    try {
      const submission = await api.uploadDocumentVersion(detail.id, file, detail.current_hash, {
        dataClass: detail.data_class,
      });
      if (submission.duplicate) {
        toast.info("内容与已有版本相同，未创建新版本");
      } else {
        toast.success(`已提交新版本 v${submission.version.version}`, {
          description: "原件不可变：旧版本保留，新版本进入解析队列。",
        });
      }
      await onReload();
    } catch (err) {
      onError(errorText(err));
      await onReload();
    } finally {
      setBusy(false);
    }
  };

  const deleteDoc = async () => {
    if (!api || !detail) return;
    setBusy(true);
    onError(null);
    try {
      const result = await api.deleteDocument(detail.id);
      setReceipt(result);
      setDeleteOpen(false);
      toast.success(`已删除 ${detail.title}`, {
        description: "逻辑删除已完成；物理擦除按删除回执在后台继续。",
      });
      await onReload();
    } catch (err) {
      onError(errorText(err));
    } finally {
      setBusy(false);
    }
  };

  return (
    <Panel edge="attached" className="flex size-full min-h-0 flex-col bg-layer-canvas">
      <PanelHeader>
        <PanelHeaderContent>
          <PanelHeading>
            <PanelTitle className="max-w-[210px] truncate">{detail?.title ?? "资料详情"}</PanelTitle>
          </PanelHeading>
          <PanelMeta>
            <Meta>
              {detail ? `v${detail.current_version} · ${datasetName || project?.name || ""}` : "正在读取资料…"}
            </Meta>
          </PanelMeta>
        </PanelHeaderContent>
        <PanelActions>
          <PanelAction
            aria-label="在对话中引用"
            onClick={() => navigate("chat")}
          >
            <ChevronRight />
          </PanelAction>
          <PanelAction aria-label="关闭资料详情" onClick={onClose}>
            <X />
          </PanelAction>
        </PanelActions>
      </PanelHeader>
      <PanelBody>
        <PanelScrollViewport>
          <PanelScrollContent>
            {loading && !detail ? (
              <PanelSection className="flex items-center gap-2">
                <Loader2 className="size-4 animate-spin" aria-hidden />
                <Caption>正在读取资料详情…</Caption>
              </PanelSection>
            ) : !detail ? (
              <PanelSection>
                <Caption>尚未读取到资料详情。资料可能已被删除或当前账号无权访问。</Caption>
              </PanelSection>
            ) : (
              <>
                <PanelSection className="grid gap-2">
                  <div className="flex flex-wrap items-center gap-2">
                    <ToneBadge tone={docTone(detail.status)}>{STAGE_LABELS[detail.status] ?? detail.status}</ToneBadge>
                    <Badge appearance="outline" variant="muted">
                      敏感级 {detail.data_class}
                    </Badge>
                    <Badge appearance="outline" variant="muted">
                      {mediaLabel(detail.media_type)}
                    </Badge>
                  </div>
                  <Caption>
                    {detail.original_filename} · {mediaLabel(detail.media_type)}
                    {activeVersion ? ` · ${bytesLabel(activeVersion.byte_size)}` : ""}
                  </Caption>
                  {(["queued", "parsing", "graph_building", "vectorizing"].includes(detail.status) ||
                    isActiveJob(latestJobFor(jobs, detail.id))) && (
                    <Caption>完成前不参与问答检索；可取消导入任务，且不会留下半成品版本。</Caption>
                  )}
                </PanelSection>

                {receipt ? (
                  <PanelSection className="grid gap-2 rounded-container border border-line-hairline bg-fill-subtle p-3">
                    <div className="flex items-center gap-2">
                      <CheckCircle2 className="size-4 text-foreground-hint" aria-hidden />
                      <Text.Sans size="small" className="font-bold">
                        删除回执 {receipt.receipt_id}
                      </Text.Sans>
                    </div>
                    <Meta>
                      删除时间 {formatDateTime(receipt.deleted_at)} · 状态 {receipt.status}
                    </Meta>
                    <Caption>
                      逻辑删除{receipt.logical_deletion_complete ? "已完成" : "未完成"} · 物理擦除
                      {receipt.physical_erasure_complete ? "已完成" : "待完成（逻辑删除不等于物理擦除）"}
                    </Caption>
                  </PanelSection>
                ) : null}

                <PanelSection className="grid gap-3">
                  <Text.Sans render={<h3 />} size="group">
                    原文片段（只读）
                  </Text.Sans>
                  {!activeVersion || activeVersion.chunks.length === 0 ? (
                    <Caption>该版本尚无已解析的原文切片；解析完成前不会显示正文。</Caption>
                  ) : (
                    <>
                      <div className="flex flex-wrap gap-1.5">
                        {activeVersion.chunks.map((chunk) => (
                          <Button
                            key={chunk.id}
                            variant={chunk.id === chunkId ? "primary" : "outline"}
                            size="compact"
                            disabled={chunkLoading && chunk.id === chunkId}
                            onClick={() => void loadChunk(chunk)}
                          >
                            {`片段 ${chunk.chunk_index + 1}${chunk.page_start ? ` · p${chunk.page_start}` : ""}`}
                          </Button>
                        ))}
                      </div>
                      {chunkLoading ? (
                        <div className="flex items-center gap-2">
                          <Loader2 className="size-4 animate-spin" aria-hidden />
                          <Caption>正在读取原文片段…</Caption>
                        </div>
                      ) : chunkText ? (
                        <blockquote className="m-0">
                          <ScrollArea
                            orientation="both"
                            className="max-h-[280px] rounded-container border border-line-hairline bg-layer-card"
                            contentClassName="whitespace-pre-wrap p-3 text-subhead"
                          >
                            {chunkText}
                          </ScrollArea>
                        </blockquote>
                      ) : (
                        <Caption>选择上方片段查看原文；只读取当前账号有权访问的切片。</Caption>
                      )}
                    </>
                  )}
                  <Caption>原件不可变：任何修改都会产生新版本，并保留稳定来源 ID 与内容哈希。</Caption>
                </PanelSection>

                <PanelSection className="grid gap-3">
                  <Text.Sans render={<h3 />} size="group">
                    来源与版本
                  </Text.Sans>
                  <dl className="m-0 grid gap-2">
                    <FieldRow label="项目">{project?.name ?? "—"}</FieldRow>
                    <FieldRow label="数据集" mono>
                      {datasetName || detail.dataset_id}
                    </FieldRow>
                    <FieldRow label="来源 ID" mono>
                      {detail.source_id}
                    </FieldRow>
                    <FieldRow label="版本">v{detail.current_version}</FieldRow>
                    <FieldRow label="内容哈希" mono>
                      {detail.current_hash.slice(0, 24)}
                    </FieldRow>
                    <FieldRow label="更新时间">{formatDateTime(detail.updated_at)}</FieldRow>
                  </dl>
                </PanelSection>

                <PanelSection className="grid gap-2">
                  <div className="flex items-center justify-between gap-2">
                    <Text.Sans render={<h3 />} size="group">
                      版本历史
                    </Text.Sans>
                    <Button
                      variant="outline"
                      size="compact"
                      disabled={!api || busy}
                      onClick={() => versionInputRef.current?.click()}
                    >
                      {busy ? <Loader2 className="animate-spin" /> : <Upload />}
                      上传新版本
                    </Button>
                    <input
                      ref={versionInputRef}
                      type="file"
                      className="hidden"
                      aria-label="上传新版本文件"
                      onChange={(event) => {
                        const file = event.target.files?.[0];
                        event.target.value = "";
                        if (file) void uploadVersion(file);
                      }}
                    />
                  </div>
                  <div className="grid gap-1.5">
                    {[...detail.versions].reverse().map((item) => (
                      <button
                        key={item.id}
                        type="button"
                        onClick={() => {
                          setVersion(item.version);
                          setChunkId("");
                          setChunkText("");
                        }}
                        aria-pressed={version === item.version}
                        className={`flex items-center justify-between gap-2 rounded-control px-2.5 py-2 text-left text-footnote transition-colors ${
                          version === item.version ? "bg-fill-medium" : "hover:bg-fill-subtle"
                        }`}
                      >
                        <span className="font-medium">
                          v{item.version}
                          {item.version === detail.current_version ? "（当前）" : " · 历史版本（默认不参与检索）"}
                        </span>
                        <Meta>{formatDateTime(item.created_at)}</Meta>
                      </button>
                    ))}
                  </div>
                  <Caption>上传新版本时必须携带当前基础哈希，过期基础哈希的提交会被服务端拒绝。</Caption>
                </PanelSection>

                <PanelSection className="grid gap-2">
                  <div className="flex items-start gap-2">
                    <ShieldCheck className="mt-0.5 size-4 shrink-0 text-foreground-hint" aria-hidden />
                    <Caption>
                      {detail.data_class === "L3"
                        ? "L3 高敏资料：永不出本地，不参与任何云端路由或联网核验。"
                        : detail.data_class === "L2"
                          ? "L2 私人资料：默认仅本地模型处理；如需云端处理必须按次授权，且只发送最小必要证据。"
                          : "L1 一般资料：授权后可使用云端模型；本机处理始终可用。"}
                    </Caption>
                  </div>
                </PanelSection>

                <PanelSection className="grid gap-2">
                  <Text.Sans render={<h3 />} size="group">
                    危险操作
                  </Text.Sans>
                  <Button variant="danger-outline" size="md" disabled={!api || busy} onClick={() => setDeleteOpen(true)}>
                    <Trash2 />
                    删除这份资料
                  </Button>
                  <Caption>删除首先完成逻辑删除并生成回执；物理擦除按回执后续推进，不会立即消失于历史备份。</Caption>
                </PanelSection>
              </>
            )}
          </PanelScrollContent>
        </PanelScrollViewport>
      </PanelBody>

      <Dialog open={deleteOpen} onOpenChange={setDeleteOpen}>
        <DialogContent size="md">
          <DialogHeader>
            <DialogTitle>删除「{detail?.title}」？</DialogTitle>
            <DialogClose />
          </DialogHeader>
          <DialogBody className="grid gap-3">
            <DialogDescription>
              {helperText("删除后这份资料不再参与问答与检索；删除是逻辑删除加物理擦除两步，完成后会在删除台账留下回执。", {
                why: "consequence",
                about: "delete",
              })}
            </DialogDescription>
            <Caption>删除回执会同步出现在记忆页的删除台账中，可由所有者重试未完成的物理擦除。</Caption>
          </DialogBody>
          <DialogFooter>
            <Button variant="ghost" onClick={() => setDeleteOpen(false)}>
              取消
            </Button>
            <Button variant="danger" disabled={busy} onClick={() => void deleteDoc()}>
              确认删除
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </Panel>
  );
}

export function ProjectsWorkspace({ projectId, docId }: { projectId?: string; docId?: string }) {
  const { api, connecting, reconnect } = useResolvedClient();
  const { navigate } = useNavigation();
  const toast = useToast();
  const fileInputRef = useRef<HTMLInputElement>(null);
  const versionRef = useRef<HTMLInputElement>(null);

  const [projects, setProjects] = useState<ProjectSummary[]>([]);
  const [loaded, setLoaded] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [mode, setMode] = useState<"projects" | "docs">("projects");
  const [query, setQuery] = useState("");
  const [filter, setFilter] = useState<FilterId>("all");
  const [selectedDatasetId, setSelectedDatasetId] = useState("");
  const [documents, setDocuments] = useState<DocumentSummary[]>([]);
  const [jobs, setJobs] = useState<ImportJob[]>([]);
  const [allDocs, setAllDocs] = useState<{ doc: DocumentSummary; project: ProjectSummary; datasetName: string; job?: ImportJob }[]>([]);
  const [docsLoading, setDocsLoading] = useState(false);

  const [detail, setDetail] = useState<DocumentDetail | null>(null);
  const [detailLoading, setDetailLoading] = useState(false);

  const [newProjectOpen, setNewProjectOpen] = useState(false);
  const [newProjectName, setNewProjectName] = useState("");
  const [newDatasetOpen, setNewDatasetOpen] = useState(false);
  const [newDatasetName, setNewDatasetName] = useState("");
  const [newDatasetPrivate, setNewDatasetPrivate] = useState(true);
  const [importOpen, setImportOpen] = useState(false);
  const [importDatasetId, setImportDatasetId] = useState("");
  const [importLevel, setImportLevel] = useState<DataClass>("L2");
  const [noteOpen, setNoteOpen] = useState(false);
  const [noteTitle, setNoteTitle] = useState("");
  const [noteText, setNoteText] = useState("");
  const [noteClass, setNoteClass] = useState<DataClass>("L2");

  const activeProject = projects.find((project) => project.id === projectId) ?? null;
  const activeDataset = activeProject?.datasets.find((dataset) => dataset.id === selectedDatasetId) ?? null;

  const datasetOptions = useMemo(
    () =>
      projects.flatMap((project) =>
        project.datasets.map((dataset) => ({
          id: dataset.id,
          label: `${project.name} / ${dataset.display_name}${dataset.is_inbox ? "（提交箱）" : ""}`,
        })),
      ),
    [projects],
  );

  const loadProjects = useCallback(async () => {
    if (!api) return;
    setError(null);
    try {
      const response = await api.listProjects();
      setProjects(response.projects);
    } catch (err) {
      setError(errorText(err));
    } finally {
      setLoaded(true);
    }
  }, [api]);

  useEffect(() => {
    setLoaded(false);
    setProjects([]);
    setDocuments([]);
    setJobs([]);
    setDetail(null);
    if (!api) return;
    void loadProjects();
  }, [api, loadProjects]);

  useEffect(() => {
    if (!activeProject) return;
    const first = activeProject.datasets[0]?.id ?? "";
    setSelectedDatasetId((current) =>
      activeProject.datasets.some((dataset) => dataset.id === current) ? current : first,
    );
  }, [activeProject]);

  const loadDataset = useCallback(async () => {
    if (!api || !selectedDatasetId) return;
    setDocsLoading(true);
    try {
      const [docs, jobsResponse] = await Promise.all([
        api.listDocuments(selectedDatasetId),
        api.listJobs(selectedDatasetId),
      ]);
      setDocuments(docs.documents);
      setJobs(jobsResponse.jobs);
      setError(null);
    } catch (err) {
      setError(errorText(err));
    } finally {
      setDocsLoading(false);
    }
  }, [api, selectedDatasetId]);

  useEffect(() => {
    if (!api || !selectedDatasetId || !projectId || !activeDataset) return;
    void loadDataset();
  }, [api, selectedDatasetId, projectId, activeDataset, loadDataset]);

  const hasActiveJobs = jobs.some((job) => ACTIVE_STAGES.has(job.stage));
  useEffect(() => {
    if (!api || !selectedDatasetId || !projectId || !activeDataset || !hasActiveJobs) return;
    const timer = window.setInterval(() => void loadDataset(), 1500);
    return () => window.clearInterval(timer);
  }, [api, selectedDatasetId, projectId, activeDataset, hasActiveJobs, loadDataset]);

  const loadAllDocs = useCallback(async () => {
    if (!api || mode !== "docs") return;
    setDocsLoading(true);
    setError(null);
    try {
      const results: { doc: DocumentSummary; project: ProjectSummary; datasetName: string; job?: ImportJob }[] = [];
      for (const project of projects) {
        for (const dataset of project.datasets) {
          const [docs, jobsResponse] = await Promise.all([
            api.listDocuments(dataset.id),
            api.listJobs(dataset.id),
          ]);
          for (const doc of docs.documents) {
            results.push({
              doc,
              project,
              datasetName: dataset.display_name,
              job: latestJobFor(jobsResponse.jobs, doc.id),
            });
          }
        }
      }
      setAllDocs(results);
    } catch (err) {
      setError(errorText(err));
    } finally {
      setDocsLoading(false);
    }
  }, [api, mode, projects]);

  useEffect(() => {
    if (mode === "docs" && loaded) void loadAllDocs();
  }, [mode, loaded, loadAllDocs]);

  const openDocument = useCallback(
    async (id: string) => {
      if (!api) return;
      setDetailLoading(true);
      setError(null);
      try {
        setDetail(await api.getDocument(id));
      } catch (err) {
        setDetail(null);
        setError(errorText(err));
      } finally {
        setDetailLoading(false);
      }
    },
    [api],
  );

  useEffect(() => {
    if (!docId || !api) {
      setDetail(null);
      return;
    }
    void openDocument(docId);
  }, [docId, api, openDocument]);

  const reloadDetail = async () => {
    if (docId) await openDocument(docId);
    if (projectId && selectedDatasetId) await loadDataset();
    else if (mode === "docs") await loadAllDocs();
    await loadProjects();
  };

  const createProject = async () => {
    const name = newProjectName.trim();
    if (!api || !name) return;
    setBusy(true);
    try {
      const created = await api.createProject(name);
      setNewProjectName("");
      setNewProjectOpen(false);
      toast.success(`已创建项目：${name}`);
      await loadProjects();
      navigate(`projects?project=${created.id}`);
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  };

  const createDataset = async () => {
    const name = newDatasetName.trim();
    if (!api || !name || !activeProject) return;
    setBusy(true);
    try {
      const created = await api.createDataset(activeProject.id, name, newDatasetPrivate);
      setNewDatasetName("");
      setNewDatasetOpen(false);
      toast.success(`已创建数据集：${name}`);
      await loadProjects();
      setSelectedDatasetId(created.id);
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  };

  const uploadFile = async (file: File, targetDatasetId = importDatasetId, level = importLevel) => {
    if (!api || !targetDatasetId) return;
    setBusy(true);
    setError(null);
    try {
      const submission = await api.uploadDocument(targetDatasetId, file, { dataClass: level });
      if (submission.duplicate) {
        toast.info("资料未重复保存", { description: "相同内容已存在于此数据集，已返回已有资料。" });
      } else {
        toast.success(`已加入导入队列：${submission.document.title}`, {
          description: `标注为 ${level}；解析完成前不参与问答检索。`,
        });
      }
      setImportOpen(false);
      await loadProjects();
      if (targetDatasetId === selectedDatasetId) await loadDataset();
      const targetProject = projects.find((item) =>
        item.datasets.some((dataset) => dataset.id === submission.document.dataset_id),
      );
      if (targetProject) {
        setSelectedDatasetId(submission.document.dataset_id);
        setMode("projects");
        navigate(`projects?project=${targetProject.id}&doc=${submission.document.id}`);
      } else {
        navigate(`projects?doc=${submission.document.id}`);
      }
      if (targetDatasetId === selectedDatasetId) await openDocument(submission.document.id);
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  };

  const createNote = async () => {
    const title = noteTitle.trim();
    const text = noteText.trim();
    if (!api || !title || !text || !activeDataset) return;
    setBusy(true);
    setError(null);
    try {
      const submission = await api.createNote(activeDataset.id, title, text, noteClass);
      setNoteTitle("");
      setNoteText("");
      setNoteOpen(false);
      if (submission.duplicate) {
        toast.info("笔记未重复保存", { description: "相同内容已存在于当前数据集。" });
      } else {
        toast.success(`已保存笔记：${title}`);
      }
      await loadDataset();
      await openDocument(submission.document.id);
      navigate(`projects?project=${activeProject?.id ?? ""}&doc=${submission.document.id}`);
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  };

  const retryJob = async (job: ImportJob) => {
    if (!api) return;
    setBusy(true);
    try {
      await api.retryJob(job.id);
      toast.success("已重新加入导入队列", { description: "后台会从失败阶段继续处理。" });
      await loadDataset();
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  };

  const cancelJob = async (job: ImportJob) => {
    if (!api) return;
    setBusy(true);
    try {
      await api.cancelJob(job.id);
      toast.info("已取消导入任务");
      await loadDataset();
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  };

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase();
    return documents.filter((doc) => {
      const job = latestJobFor(jobs, doc.id);
      const stage = job && ACTIVE_STAGES.has(job.stage) ? job.stage : doc.status;
      if (filter !== "all" && bucketForStatus(stage) !== filter) return false;
      if (!q) return true;
      return [doc.title, doc.original_filename, mediaLabel(doc.media_type), doc.data_class, stage, errorSummary(job)]
        .join(" ")
        .toLowerCase()
        .includes(q);
    });
  }, [documents, jobs, filter, query]);

  const docCounts = useMemo(
    () => ({
      all: documents.length,
      ready: documents.filter((doc) => bucketForStatus(latestJobFor(jobs, doc.id)?.stage ?? doc.status) === "ready").length,
      processing: documents.filter((doc) => bucketForStatus(latestJobFor(jobs, doc.id)?.stage ?? doc.status) === "processing")
        .length,
      error: documents.filter((doc) => bucketForStatus(latestJobFor(jobs, doc.id)?.stage ?? doc.status) === "error").length,
    }),
    [documents, jobs],
  );

  const filteredProjectDocs = useMemo(() => {
    const q = query.trim().toLowerCase();
    return allDocs.filter(
      ({ doc, project, datasetName }) =>
        !q || `${doc.title} ${project.name} ${datasetName} ${doc.original_filename}`.toLowerCase().includes(q),
    );
  }, [allDocs, query]);

  const filteredProjects = projects.filter(
    (project) =>
      !query.trim() ||
      `${project.name} ${project.datasets.map((dataset) => dataset.display_name).join(" ")}`
        .toLowerCase()
        .includes(query.trim().toLowerCase()),
  );

  const openImportDialog = () => {
    const preferred =
      activeDataset?.id ??
      (projectId && activeProject?.datasets[0]?.id) ??
      datasetOptions[0]?.id ??
      "";
    setImportDatasetId(preferred);
    setImportLevel("L2");
    setImportOpen(true);
  };

  return (
    <Shell
      panel={
        docId ? (
          <DocDetailPanel
            detail={detail}
            loading={detailLoading}
            project={activeProject}
            datasetName={
              activeDataset?.display_name ??
              datasetOptions.find((item) => item.id === detail?.dataset_id)?.label ??
              ""
            }
            jobs={jobs}
            onClose={() => navigate(activeProject ? `projects?project=${activeProject.id}` : "projects")}
            onReload={reloadDetail}
            onError={setError}
          />
        ) : undefined
      }
      panelClassName="w-[380px]"
    >
      <Panel edge="inset" className="flex size-full min-h-0 flex-1 flex-col bg-layer-canvas">
        <header className="shrink-0 border-b border-line-hairline bg-layer-canvas">
          <div className="mx-auto flex w-full max-w-[1480px] flex-wrap items-center gap-2.5 px-6 pt-4 pb-3">
            <PanelHeaderIcon>
              <FolderClosed />
            </PanelHeaderIcon>
            <div className="flex min-w-0 flex-wrap items-baseline gap-x-3 gap-y-0.5">
              <h1 className="m-0 font-sans text-headline text-foreground">项目与资料</h1>
              <Meta>
                {projects.length} 个项目 · {datasetOptions.length} 个数据集 · 权限按数据集强制执行
              </Meta>
            </div>
            <div className="ms-auto flex items-center gap-2">
              <Button variant="ghost" size="compact" disabled={!api || busy} onClick={() => void loadProjects()}>
                <RefreshCw />
                刷新
              </Button>
            </div>
          </div>
        </header>

        <div className="shrink-0 border-b border-line-hairline bg-layer-canvas">
          <div className="mx-auto flex w-full max-w-[1480px] flex-wrap items-center gap-2 px-6 py-1.5">
            {projectId ? (
              <SegmentedControl
                aria-label="查看方式"
                value="project"
                onValueChange={(value: string) => {
                  if (value === "all") navigate("projects");
                }}
                className="shrink-0"
              >
                <SegmentedControlItem value="project">
                  <SegmentedControlLabel>本项目资料</SegmentedControlLabel>
                </SegmentedControlItem>
                <SegmentedControlItem value="all">
                  <SegmentedControlLabel>全部项目</SegmentedControlLabel>
                </SegmentedControlItem>
              </SegmentedControl>
            ) : (
              <SegmentedControl
                aria-label="查看方式"
                className="shrink-0"
                value={mode}
                onValueChange={(value) => setMode(value as typeof mode)}
              >
                <SegmentedControlItem value="projects">
                  <SegmentedControlLabel>项目</SegmentedControlLabel>
                  <SegmentedControlCount>{projects.length}</SegmentedControlCount>
                </SegmentedControlItem>
                <SegmentedControlItem value="docs">
                  <SegmentedControlLabel>全部资料</SegmentedControlLabel>
                </SegmentedControlItem>
              </SegmentedControl>
            )}
            <SearchField
              value={query}
              onChange={setQuery}
              placeholder="搜索项目、数据集或资料"
              className="min-w-[200px] flex-1"
            />
            <Button variant="default" className="shrink-0" disabled={!api || datasetOptions.length === 0} onClick={openImportDialog}>
              <Upload />
              导入资料
            </Button>
            <Button
              variant="primary"
              className="shrink-0"
              disabled={!api || busy}
              onClick={() => {
                setNewProjectName("");
                setNewProjectOpen(true);
              }}
            >
              <Plus />
              新建项目
            </Button>
          </div>
        </div>

        <PanelBody>
          <PanelScrollViewport>
            <PanelScrollContent className="mx-auto grid w-full max-w-[1480px] content-start gap-5 px-6 py-5">
              {error ? (
                <div role="alert" className="flex flex-wrap items-center gap-2 rounded-container border border-danger-400 bg-layer-card p-3 text-footnote">
                  <span className="min-w-0 flex-1">{error}</span>
                  {!api ? (
                    <Button variant="outline" size="compact" onClick={() => void reconnect()}>
                      重试连接
                    </Button>
                  ) : null}
                  <Button variant="ghost" size="compact" onClick={() => setError(null)}>
                    关闭
                  </Button>
                </div>
              ) : null}

              {connecting && !loaded ? (
                <div className="flex items-center justify-center gap-2 rounded-container border border-line-hairline bg-layer-card px-6 py-14">
                  <Loader2 className="size-4 animate-spin" aria-hidden />
                  <Caption>正在读取项目与资料…</Caption>
                </div>
              ) : !api ? (
                <div className="grid place-items-center gap-2 rounded-container border border-dashed border-line-seam px-6 py-14 text-center">
                  <Text.Sans size="small" className="font-bold">
                    核心服务未连接
                  </Text.Sans>
                  <Caption>无法读取真实项目、资料或导入任务，不展示静态演示数据。</Caption>
                  <Button variant="outline" size="compact" onClick={() => void reconnect()}>
                    重试连接
                  </Button>
                </div>
              ) : activeProject ? (
                <>
                  <Card className="grid gap-3">
                    <div className="flex flex-wrap items-start gap-3">
                      <IconTile size="md" aria-hidden>
                        <FolderSync />
                      </IconTile>
                      <div className="min-w-0 flex-1">
                        <div className="flex flex-wrap items-center gap-2">
                          <Text.Sans size="large" className="font-bold">
                            {activeProject.name}
                          </Text.Sans>
                          <ToneBadge tone="information">{activeProject.datasets.length} 个数据集</ToneBadge>
                        </div>
                        <Caption>项目对应一个或多个数据集；每个数据集独立标注敏感级与成员授权。</Caption>
                      </div>
                      <div className="flex flex-wrap gap-2">
                        <Button
                          variant="outline"
                          size="compact"
                          disabled={busy}
                          onClick={() => {
                            setNewDatasetName("");
                            setNewDatasetPrivate(true);
                            setNewDatasetOpen(true);
                          }}
                        >
                          <Plus />
                          新建数据集
                        </Button>
                        <Button
                          variant="outline"
                          size="compact"
                          disabled={busy || !activeDataset}
                          onClick={() => {
                            setNoteTitle("");
                            setNoteText("");
                            setNoteClass(activeDataset?.data_class ?? "L2");
                            setNoteOpen(true);
                          }}
                        >
                          <FilePlus2 />
                          新建笔记
                        </Button>
                      </div>
                    </div>
                    {activeProject.datasets.length > 0 ? (
                      <div className="flex flex-wrap gap-1.5 border-t border-line-hairline pt-3">
                        {activeProject.datasets.map((dataset) => (
                          <Button
                            key={dataset.id}
                            variant={dataset.id === selectedDatasetId ? "primary" : "outline"}
                            size="compact"
                            onClick={() => {
                              setSelectedDatasetId(dataset.id);
                              navigate(`projects?project=${activeProject.id}`);
                            }}
                          >
                            {dataset.display_name}
                            <Badge appearance="outline" variant="muted">
                              {dataset.data_class}
                            </Badge>
                            {dataset.is_inbox ? <Badge appearance="outline" variant="muted">提交箱</Badge> : null}
                            {dataset.is_private ? <FolderLock className="size-3" aria-hidden /> : null}
                          </Button>
                        ))}
                      </div>
                    ) : (
                      <Caption>该项目尚未建立数据集。新建数据集后才能导入资料或写入笔记。</Caption>
                    )}
                  </Card>

                  <section className="grid gap-2">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <Text.Sans render={<h3 />} size="group">
                        {activeDataset ? `资料 · ${activeDataset.display_name}` : "资料"}
                      </Text.Sans>
                      <div className="flex flex-wrap items-center gap-2">
                        <SegmentedControl
                          aria-label="资料状态筛选"
                          value={filter}
                          onValueChange={(value) => setFilter(value as FilterId)}
                        >
                          <SegmentedControlItem value="all">
                            <SegmentedControlLabel>全部</SegmentedControlLabel>
                            <SegmentedControlCount>{docCounts.all}</SegmentedControlCount>
                          </SegmentedControlItem>
                          <SegmentedControlItem value="ready">
                            <SegmentedControlLabel>就绪</SegmentedControlLabel>
                            <SegmentedControlCount>{docCounts.ready}</SegmentedControlCount>
                          </SegmentedControlItem>
                          <SegmentedControlItem value="processing">
                            <SegmentedControlLabel>处理中</SegmentedControlLabel>
                            <SegmentedControlCount>{docCounts.processing}</SegmentedControlCount>
                          </SegmentedControlItem>
                          <SegmentedControlItem value="error">
                            <SegmentedControlLabel>异常</SegmentedControlLabel>
                            <SegmentedControlCount>{docCounts.error}</SegmentedControlCount>
                          </SegmentedControlItem>
                        </SegmentedControl>
                        <Button
                          variant="ghost"
                          size="compact"
                          disabled={!api || busy || !activeDataset}
                          onClick={() => fileInputRef.current?.click()}
                        >
                          <Upload />
                          上传文件
                        </Button>
                        <input
                          ref={fileInputRef}
                          type="file"
                          className="hidden"
                          aria-label="上传文件到当前数据集"
                          onChange={(event) => {
                            const file = event.target.files?.[0];
                            event.target.value = "";
                            if (file && activeDataset) {
                              setImportDatasetId(activeDataset.id);
                              setImportLevel(activeDataset.data_class);
                              // 直接把当前数据集与级别传给上传逻辑：此刻的 state 还没重渲染，读闭包会拿到旧值。
                              void uploadFile(file, activeDataset.id, activeDataset.data_class);
                            }
                          }}
                        />
                        <Button
                          variant="ghost"
                          size="compact"
                          disabled={!api || !activeDataset}
                          onClick={() => void loadDataset()}
                        >
                          <RefreshCw />
                          刷新资料
                        </Button>
                      </div>
                    </div>
                    {!activeDataset ? (
                      <div className="grid place-items-center gap-2 rounded-container border border-dashed border-line-seam px-6 py-10 text-center">
                        <Caption>请先选择一个数据集。</Caption>
                      </div>
                    ) : docsLoading && documents.length === 0 ? (
                      <div className="flex items-center gap-2 rounded-container border border-line-hairline bg-layer-card px-4 py-8">
                        <Loader2 className="size-4 animate-spin" aria-hidden />
                        <Caption>正在读取数据集资料…</Caption>
                      </div>
                    ) : filtered.length === 0 ? (
                      <div className="grid place-items-center gap-2 rounded-container border border-dashed border-line-seam px-6 py-12 text-center">
                        <Text.Sans size="small" className="font-bold">
                          {documents.length === 0 ? "这个数据集还没有资料" : "没有符合条件的资料"}
                        </Text.Sans>
                        <Caption>
                          {documents.length === 0
                            ? "点击「导入资料」上传文件，或新建手动笔记；导入前会自动拒绝含密码、私钥、令牌或恢复码的文件。"
                            : "换个筛选条件或关键词。"}
                        </Caption>
                      </div>
                    ) : (
                      <div className="grid gap-2">
                        {filtered.map((doc) => {
                          const job = latestJobFor(jobs, doc.id);
                          return (
                            <div key={doc.id} className="grid gap-1.5">
                              <DocRow
                                doc={doc}
                                datasetName={activeDataset.display_name}
                                job={job}
                                selected={docId === doc.id}
                                busy={busy}
                                onOpen={() => navigate(`projects?project=${activeProject.id}&doc=${doc.id}`)}
                              />
                              {job && (ACTIVE_STAGES.has(job.stage) || job.stage === "failed") ? (
                                <div className="flex flex-wrap items-center gap-2 ps-3">
                                  <Meta>
                                    导入任务 {job.id.slice(0, 8)} · {STAGE_LABELS[job.stage] ?? job.stage} · 尝试{" "}
                                    {job.attempts}/{job.max_attempts}
                                  </Meta>
                                  {ACTIVE_STAGES.has(job.stage) ? (
                                    <Button variant="ghost" size="compact" disabled={busy} onClick={() => void cancelJob(job)}>
                                      取消导入
                                    </Button>
                                  ) : null}
                                  {job.stage === "failed" && job.retryable ? (
                                    <Button variant="outline" size="compact" disabled={busy} onClick={() => void retryJob(job)}>
                                      重试
                                    </Button>
                                  ) : null}
                                </div>
                              ) : null}
                            </div>
                          );
                        })}
                      </div>
                    )}
                  </section>
                </>
              ) : mode === "projects" ? (
                <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
                  {filteredProjects.map((project) => {
                    const privateCount = project.datasets.filter((dataset) => dataset.is_private).length;
                    return (
                      <Card key={project.id} className="grid gap-3">
                        <CardHeader className="flex items-start gap-3">
                          <IconTile size="md" aria-hidden>
                            {privateCount === project.datasets.length && project.datasets.length > 0 ? (
                              <FolderLock />
                            ) : (
                              <FolderSync />
                            )}
                          </IconTile>
                          <div className="min-w-0 flex-1">
                            <CardTitle className="flex flex-wrap items-center gap-2">
                              <span>{project.name}</span>
                              <ToneBadge tone={privateCount > 0 ? "muted" : "information"}>
                                {project.datasets.length} 个数据集
                              </ToneBadge>
                            </CardTitle>
                            <Caption>
                              {project.datasets.length === 0
                                ? "尚未建立数据集"
                                : project.datasets.map((dataset) => dataset.display_name).join("、")}
                            </Caption>
                          </div>
                        </CardHeader>
                        <CardContent className="grid gap-2">
                          <div className="flex flex-wrap gap-1.5">
                            {project.datasets.map((dataset) => (
                              <Badge key={dataset.id} appearance="outline" variant="muted">
                                {dataset.display_name} · {dataset.data_class}
                                {dataset.is_inbox ? " · 提交箱" : ""}
                              </Badge>
                            ))}
                            {project.datasets.length === 0 ? <Meta>暂无数据集</Meta> : null}
                          </div>
                        </CardContent>
                        <div className="flex items-center justify-between gap-2 border-t border-line-hairline px-4 py-3">
                          <Caption className="min-w-0 truncate font-mono">{project.id.slice(0, 16)}</Caption>
                          <Button
                            variant="outline"
                            size="compact"
                            className="shrink-0"
                            onClick={() => navigate(`projects?project=${project.id}`)}
                          >
                            打开项目
                            <ChevronRight />
                          </Button>
                        </div>
                      </Card>
                    );
                  })}
                  {filteredProjects.length === 0 ? (
                    <div className="grid place-items-center gap-2 rounded-container border border-dashed border-line-seam px-6 py-14 text-center md:col-span-2 xl:col-span-3">
                      <Text.Sans size="small" className="font-bold">
                        {projects.length === 0 ? "还没有项目" : "没有符合条件的项目"}
                      </Text.Sans>
                      <Caption>
                        {projects.length === 0
                          ? "点击「新建项目」创建第一个项目，再为它建立数据集并导入资料。"
                          : "换个关键词再试。"}
                      </Caption>
                    </div>
                  ) : null}
                </div>
              ) : docsLoading && allDocs.length === 0 ? (
                <div className="flex items-center gap-2 rounded-container border border-line-hairline bg-layer-card px-4 py-8">
                  <Loader2 className="size-4 animate-spin" aria-hidden />
                  <Caption>正在读取全部数据集资料…</Caption>
                </div>
              ) : (
                <div className="grid gap-2 md:grid-cols-2">
                  {filteredProjectDocs.map(({ doc, project, datasetName, job }) => (
                    <DocRow
                      key={`${project.id}-${doc.id}`}
                      doc={doc}
                      projectName={project.name}
                      datasetName={datasetName}
                      job={job}
                      selected={docId === doc.id}
                      busy={busy}
                      onOpen={() => navigate(`projects?project=${project.id}&doc=${doc.id}`)}
                    />
                  ))}
                  {filteredProjectDocs.length === 0 ? (
                    <div className="grid place-items-center gap-2 rounded-container border border-dashed border-line-seam px-6 py-14 text-center md:col-span-2">
                      <Text.Sans size="small" className="font-bold">
                        {allDocs.length === 0 ? "还没有资料" : "没有符合条件的资料"}
                      </Text.Sans>
                      <Caption>
                        {allDocs.length === 0 ? "打开一个项目，在其数据集中导入资料或新建笔记。" : "换个关键词再试。"}
                      </Caption>
                    </div>
                  ) : null}
                </div>
              )}

              <div className="flex flex-wrap items-center gap-x-4 gap-y-1 border-t border-line-hairline pt-3">
                <Caption>原件不可变：所有修改另存为新版本并保留内容哈希；过期基础哈希的提交会被拒绝。</Caption>
                <span className="inline-flex items-center gap-1.5">
                  <ShieldCheck className="size-3.5 text-foreground-hint" aria-hidden />
                  <Caption>导入前自动拒绝密码、私钥、令牌与恢复码。</Caption>
                </span>
              </div>
            </PanelScrollContent>
          </PanelScrollViewport>
        </PanelBody>
      </Panel>

      <Dialog open={newProjectOpen} onOpenChange={setNewProjectOpen}>
        <DialogContent size="md">
          <DialogHeader>
            <DialogTitle>新建项目</DialogTitle>
            <DialogClose />
          </DialogHeader>
          <DialogBody className="grid gap-3">
            <DialogDescription>
              {helperText("项目用来组织资料与数据集；创建后可继续新建数据集并导入文件。", {
                why: "consequence",
                about: "project",
              })}
            </DialogDescription>
            <label className="grid gap-1.5">
              <span className="text-footnote font-medium">项目名称</span>
              <input
                aria-label="项目名称"
                value={newProjectName}
                onChange={(event) => setNewProjectName(event.target.value)}
                placeholder="例如：季度复盘"
                className="h-control rounded-control border-[1.5px] border-line-field bg-layer-card px-3 text-body outline-none placeholder:text-foreground-hint focus:shadow-focus"
              />
            </label>
          </DialogBody>
          <DialogFooter>
            <Button variant="ghost" onClick={() => setNewProjectOpen(false)}>
              取消
            </Button>
            <Button variant="primary" disabled={busy || !newProjectName.trim()} onClick={() => void createProject()}>
              {busy ? <Loader2 className="animate-spin" /> : <Plus />}
              创建项目
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>

      <Dialog open={newDatasetOpen} onOpenChange={setNewDatasetOpen}>
        <DialogContent size="md">
          <DialogHeader>
            <DialogTitle>新建数据集</DialogTitle>
            <DialogClose />
          </DialogHeader>
          <DialogBody className="grid gap-3">
            <DialogDescription>
              {helperText("数据集是权限与检索的边界；私有数据集只有被显式授权的成员可以读取。", {
                why: "consequence",
                about: "dataset",
              })}
            </DialogDescription>
            <label className="grid gap-1.5">
              <span className="text-footnote font-medium">数据集名称</span>
              <input
                aria-label="数据集名称"
                value={newDatasetName}
                onChange={(event) => setNewDatasetName(event.target.value)}
                placeholder="例如：合同与报价"
                className="h-control rounded-control border-[1.5px] border-line-field bg-layer-card px-3 text-body outline-none placeholder:text-foreground-hint focus:shadow-focus"
              />
            </label>
            <label className="flex items-center justify-between gap-3 rounded-control border border-line-hairline bg-fill-subtle px-3 py-2">
              <span className="grid gap-0.5">
                <span className="text-footnote font-medium">私有数据集</span>
                <Caption>默认私有：仅所有者与显式授权成员可读。</Caption>
              </span>
              <input
                type="checkbox"
                aria-label="私有数据集"
                checked={newDatasetPrivate}
                onChange={(event) => setNewDatasetPrivate(event.target.checked)}
              />
            </label>
          </DialogBody>
          <DialogFooter>
            <Button variant="ghost" onClick={() => setNewDatasetOpen(false)}>
              取消
            </Button>
            <Button variant="primary" disabled={busy || !newDatasetName.trim()} onClick={() => void createDataset()}>
              {busy ? <Loader2 className="animate-spin" /> : <Plus />}
              创建数据集
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>

      <Dialog open={importOpen} onOpenChange={setImportOpen}>
        <DialogContent size="md">
          <DialogHeader>
            <DialogTitle>导入资料</DialogTitle>
            <DialogClose />
          </DialogHeader>
          <DialogBody className="grid gap-3">
            <DialogDescription>
              {helperText("导入前会先扫描并拒绝含密码、私钥、令牌或恢复码的文件；原件不可变，后续修改另存为新版本。", {
                why: "consequence",
                about: "import",
              })}
            </DialogDescription>
            <div className="grid gap-3">
              <label className="grid gap-1.5">
                <span className="text-footnote font-medium">导入到数据集</span>
                <select
                  aria-label="导入数据集"
                  value={importDatasetId}
                  onChange={(event) => setImportDatasetId(event.target.value)}
                  className="h-control rounded-control border-[1.5px] border-line-field bg-layer-card px-3 text-body outline-none focus:shadow-focus"
                >
                  {datasetOptions.map((option) => (
                    <option key={option.id} value={option.id}>
                      {option.label}
                    </option>
                  ))}
                </select>
              </label>
              <label className="grid gap-1.5">
                <span className="text-footnote font-medium">数据级别</span>
                <select
                  aria-label="导入数据级别"
                  value={importLevel}
                  onChange={(event) => setImportLevel(event.target.value as DataClass)}
                  className="h-control rounded-control border-[1.5px] border-line-field bg-layer-card px-3 text-body outline-none focus:shadow-focus"
                >
                  <option value="L1">L1 一般资料</option>
                  <option value="L2">L2 私人资料</option>
                  <option value="L3">L3 高敏资料（身份材料 / 财务明细 / 健康信息）</option>
                </select>
              </label>
              <label className="grid gap-1.5">
                <span className="text-footnote font-medium">选择文件（单次一个，最大 20 MB）</span>
                <input
                  ref={versionRef}
                  type="file"
                  aria-label="选择要导入的文件"
                  onChange={(event) => {
                    const file = event.target.files?.[0];
                    event.target.value = "";
                    if (file) void uploadFile(file);
                  }}
                  className="text-footnote"
                />
              </label>
            </div>
            <Caption>
              {importLevel === "L3"
                ? "L3 高敏资料永不出本地，不可用于云端模型或联网核验。"
                : importLevel === "L2"
                  ? "L2 私人资料默认仅本机处理，云端处理需按次授权并最小化证据。"
                  : "L1 一般资料可在授权后使用云端模型。"}
              {" 导入后进入解析队列，完成前不参与问答检索。"}
            </Caption>
          </DialogBody>
          <DialogFooter>
            <Button variant="ghost" onClick={() => setImportOpen(false)}>
              取消
            </Button>
            <Button
              variant="primary"
              disabled={busy || !importDatasetId}
              loading={busy}
              loadingLabel="正在上传…"
              onClick={() => versionRef.current?.click()}
            >
              <Upload />
              选择文件并导入
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>

      <Dialog open={noteOpen} onOpenChange={setNoteOpen}>
        <DialogContent size="md">
          <DialogHeader>
            <DialogTitle>新建笔记</DialogTitle>
            <DialogClose />
          </DialogHeader>
          <DialogBody className="grid gap-3">
            <DialogDescription>
              {helperText("手动笔记会保存为一个独立资料原件，并进入当前数据集的导入队列。", {
                why: "consequence",
                about: "note",
              })}
            </DialogDescription>
            <label className="grid gap-1.5">
              <span className="text-footnote font-medium">标题</span>
              <input
                aria-label="笔记标题"
                value={noteTitle}
                onChange={(event) => setNoteTitle(event.target.value)}
                placeholder="例如：供应商沟通要点"
                className="h-control rounded-control border-[1.5px] border-line-field bg-layer-card px-3 text-body outline-none placeholder:text-foreground-hint focus:shadow-focus"
              />
            </label>
            <label className="grid gap-1.5">
              <span className="text-footnote font-medium">正文</span>
              <textarea
                aria-label="笔记正文"
                rows={5}
                value={noteText}
                onChange={(event) => setNoteText(event.target.value)}
                placeholder="写下要保存的内容…"
                className="rounded-control border-[1.5px] border-line-field bg-layer-card px-3 py-2 text-body outline-none placeholder:text-foreground-hint focus:shadow-focus"
              />
            </label>
            <label className="grid gap-1.5">
              <span className="text-footnote font-medium">数据级别</span>
              <select
                aria-label="笔记数据级别"
                value={noteClass}
                onChange={(event) => setNoteClass(event.target.value as DataClass)}
                className="h-control rounded-control border-[1.5px] border-line-field bg-layer-card px-3 text-body outline-none focus:shadow-focus"
              >
                <option value="L1">L1 一般资料</option>
                <option value="L2">L2 私人资料</option>
                <option value="L3">L3 高敏资料</option>
              </select>
            </label>
          </DialogBody>
          <DialogFooter>
            <Button variant="ghost" onClick={() => setNoteOpen(false)}>
              取消
            </Button>
            <Button
              variant="primary"
              disabled={busy || !noteTitle.trim() || !noteText.trim()}
              onClick={() => void createNote()}
            >
              {busy ? <Loader2 className="animate-spin" /> : <FilePlus2 />}
              保存笔记
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </Shell>
  );
}