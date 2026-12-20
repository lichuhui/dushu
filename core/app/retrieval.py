"""Scoped retrieval routing, evidence mapping, ranking and bounded context assembly (Step 06)."""

from __future__ import annotations

import asyncio
import hashlib
import math
import re
import threading
import weakref
from collections import Counter
from dataclasses import dataclass
from datetime import datetime
from operator import itemgetter
from typing import Any

from sqlalchemy import func, select

from app.documents import DocumentService
from app.errors import ForbiddenError, NotFoundError, SourceIntegrityError, ValidationError
from app.importers import extract_document
from app.models import Dataset, Document, DocumentChunk, DocumentVersion, ImportJob, Project
from app.permissions import PermissionService

RETRIEVAL_ROUTES = ("lexical", "chunk", "hybrid", "graph", "temporal", "broad")
SESSION_MODES = ("fast", "standard", "deep", "temporal", "broad")
DEFAULT_CONTEXT_TOKENS = 1200
MAX_CONTEXT_TOKENS = 6000

TEMPORAL_WORDS = (
    "之前",
    "以前",
    "历史",
    "旧版",
    "原来",
    "上一版",
    "上一版",
    "后来",
    "日期",
    "时间",
    "什么时候",
    "何时",
    "当天",
    "之前",
    "then",
    "before",
    "history",
    "temporal",
    "date",
)
GRAPH_WORDS = ("关系", "关联", "影响", "依赖", "连接", "相关", "graph", "relation", "connect")
BROAD_WORDS = (
    "总结",
    "概括",
    "有哪些",
    "全部",
    "清单",
    "概览",
    "主要",
    "梳理",
    "summary",
    "overview",
    "list",
)
EXACT_MARKERS = ('"', "'", "`", "“", "”", "「", "」")

_ASCII_WORD = re.compile(r"[a-z0-9]+(?:[._/-][a-z0-9]+)*")
_CJK_SEQUENCE = re.compile(r"[\u4e00-\u9fff]+")
_DATE_PATTERN = re.compile(r"\b(?:19|20)\d{2}[-/年]\d{1,2}(?:[-/月]\d{1,2}日?)?\b")
_SENTENCE_SPLIT = re.compile("(?<=[\u3002\uff01\uff1f!?\uff1b;])|\\n+")
_STOP_CHARS = frozenset("的了是在和与及或及为对把而被将也从到中上下来去会可要就都而及其之")
_QUERY_STOP_BIGRAMS = frozenset(
    {
        "什么",
        "哪些",
        "怎么",
        "如何",
        "是否",
        "多少",
        "请问",
        "说明",
        "介绍",
        "一下",
        "这个",
        "那个",
        "项目",
        "内容",
        "资料",
    }
)


_CORPUS_CACHE: weakref.WeakKeyDictionary[Any, dict[Any, Any]] = weakref.WeakKeyDictionary()
_CORPUS_CACHE_LOCK = threading.Lock()
_CORPUS_CACHE_MAX_SCOPES = 2
_TEXT_GETTER = itemgetter("text")


@dataclass(frozen=True)
class RetrievalScope:
    actor_user_id: str
    project_id: str
    dataset_ids: tuple[str, ...]
    session_mode: str = "standard"

    def as_dict(self) -> dict[str, Any]:
        return {
            "project_id": self.project_id,
            "dataset_ids": list(self.dataset_ids),
            "session_mode": self.session_mode,
        }


def resolve_scope(
    store: Any,
    actor_user_id: str,
    project_id: str | None,
    dataset_ids: list[str] | tuple[str, ...] | None,
    *,
    session_mode: str = "standard",
) -> RetrievalScope:
    """Require an explicit project + dataset scope and authorize every dataset for read."""

    if not project_id or not str(project_id).strip():
        raise ValidationError("an explicit project scope is required")
    normalized = tuple(dict.fromkeys(str(item) for item in (dataset_ids or []) if str(item)))
    if not normalized:
        raise ValidationError("an explicit dataset scope is required; unscoped retrieval is denied")
    mode = (session_mode or "standard").strip().lower()
    if mode not in SESSION_MODES:
        raise ValidationError(f"unknown session mode: {session_mode}")
    permissions = PermissionService(store)
    with store.session() as db:
        project = db.get(Project, project_id)
        if project is None:
            raise NotFoundError("project not found")
        for dataset_id in normalized:
            dataset = db.get(Dataset, dataset_id)
            if dataset is None or dataset.project_id != project.id:
                raise ForbiddenError("dataset is outside the requested project scope")
    for dataset_id in normalized:
        permissions.authorize(actor_user_id, dataset_id, "read")
    return RetrievalScope(
        actor_user_id=actor_user_id,
        project_id=project_id,
        dataset_ids=normalized,
        session_mode=mode,
    )


def route_query(query: str, session_mode: str = "standard") -> str:
    """Deterministically choose one retrieval route for a scoped query."""

    text = (query or "").strip().lower()
    mode = (session_mode or "standard").strip().lower()
    if not text:
        raise ValidationError("query must not be empty")
    if (
        mode == "temporal"
        or any(word in text for word in TEMPORAL_WORDS)
        or _DATE_PATTERN.search(text)
    ):
        return "temporal"
    if mode == "deep":
        return "graph"
    if mode == "fast":
        return "lexical"
    if mode == "broad" or any(word in text for word in BROAD_WORDS):
        return "broad"
    if any(word in text for word in GRAPH_WORDS):
        return "graph"
    if any(marker in text for marker in EXACT_MARKERS):
        return "lexical"
    if len(text) <= 8 and not _DATE_PATTERN.search(text):
        return "chunk"
    return "hybrid"


def tokenize(text: str) -> list[str]:
    lowered = (text or "").lower()
    tokens: list[str] = []
    for word in _ASCII_WORD.findall(lowered):
        if len(word) >= 2:
            tokens.append(word)
    for sequence in _CJK_SEQUENCE.findall(lowered):
        for index in range(len(sequence) - 1):
            bigram = sequence[index : index + 2]
            if bigram in _QUERY_STOP_BIGRAMS:
                continue
            if bigram[0] in _STOP_CHARS and bigram[1] in _STOP_CHARS:
                continue
            tokens.append(bigram)
        if len(sequence) == 1:
            tokens.append(sequence)
    return tokens


def _iso(value: datetime | None) -> str | None:
    return value.isoformat() if value is not None else None


def _run_async(awaitable: Any) -> Any:
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return asyncio.run(awaitable)
    result: dict[str, Any] = {}

    def runner() -> None:
        try:
            result["value"] = asyncio.run(awaitable)
        except BaseException as exc:  # pragma: no cover - re-raised below
            result["error"] = exc

    thread = threading.Thread(target=runner)
    thread.start()
    thread.join()
    if "error" in result:
        raise result["error"]
    return result.get("value")


class RetrievalService:
    """Scoped, permission-enforced local retrieval over ready document versions."""

    def __init__(self, store: Any, adapter: Any = None, data_dir: Any = None) -> None:
        self.store = store
        self.adapter = adapter
        self.permissions = PermissionService(store)
        self.documents = DocumentService(
            store, adapter=adapter, data_dir=data_dir or store.data_dir
        )

    # ---------------------------------------------------------- ready corpus
    def _active_jobs(self, scope: RetrievalScope) -> list[str]:
        with self.store.session() as db:
            rows = db.scalars(
                select(ImportJob.id).where(
                    ImportJob.dataset_id.in_(list(scope.dataset_ids)),
                    ImportJob.stage.in_(["queued", "parsing", "graph_building", "vectorizing"]),
                )
            )
            return list(rows)

    def _corpus_fingerprint(
        self, scope: RetrievalScope, *, include_superseded: bool
    ) -> tuple[Any, ...]:
        dataset_ids = list(scope.dataset_ids)
        with self.store.session() as db:
            document_stats = db.execute(
                select(
                    func.count(Document.id),
                    func.max(Document.updated_at),
                    func.max(Document.current_version),
                ).where(Document.dataset_id.in_(dataset_ids), Document.status == "ready")
            ).one()
            chunk_stats = db.execute(
                select(func.count(DocumentChunk.id), func.max(DocumentChunk.created_at))
                .join(Document, Document.id == DocumentChunk.document_id)
                .where(Document.dataset_id.in_(dataset_ids), Document.status == "ready")
            ).one()
            version_query = (
                select(DocumentVersion.relative_path)
                .join(Document, Document.id == DocumentVersion.document_id)
                .where(Document.dataset_id.in_(dataset_ids), Document.status == "ready")
            )
            if not include_superseded:
                version_query = version_query.where(
                    DocumentVersion.version == Document.current_version
                )
            version_paths = list(db.scalars(version_query))
        data_dir = getattr(self.documents, "data_dir", self.store.data_dir)
        file_state: list[tuple[str, int, int]] = []
        for relative_path in version_paths:
            try:
                stat = (data_dir / relative_path).stat()
                file_state.append((relative_path, stat.st_mtime_ns, stat.st_size))
            except OSError:
                file_state.append((relative_path, -1, -1))
        db_path = getattr(self.store, "db_path", None)
        db_stat = (0, 0)
        if db_path is not None:
            try:
                stat = db_path.stat()
                db_stat = (stat.st_mtime_ns, stat.st_size)
            except OSError:
                db_stat = (0, 0)
        return (
            include_superseded,
            tuple(dataset_ids),
            document_stats[0],
            str(document_stats[1]),
            document_stats[2],
            chunk_stats[0],
            str(chunk_stats[1]),
            tuple(file_state),
            *db_stat,
        )

    def _load_corpus(
        self, scope: RetrievalScope, *, include_superseded: bool
    ) -> tuple[list[dict[str, Any]], int]:
        cache_key = (tuple(scope.dataset_ids), include_superseded)
        fingerprint = self._corpus_fingerprint(scope, include_superseded=include_superseded)
        try:
            with _CORPUS_CACHE_LOCK:
                cached = _CORPUS_CACHE.get(self.store, {}).get(cache_key)
            if cached is not None and cached[0] == fingerprint:
                return list(cached[1]), cached[2]
        except TypeError:
            pass
        entries, skipped_incomplete = self._load_corpus_uncached(
            scope, include_superseded=include_superseded
        )
        try:
            with _CORPUS_CACHE_LOCK:
                scopes = _CORPUS_CACHE.setdefault(self.store, {})
                if len(scopes) >= _CORPUS_CACHE_MAX_SCOPES and cache_key not in scopes:
                    scopes.pop(next(iter(scopes)))
                scopes[cache_key] = (fingerprint, entries, skipped_incomplete)
        except TypeError:
            pass
        return entries, skipped_incomplete

    def _load_corpus_uncached(
        self, scope: RetrievalScope, *, include_superseded: bool
    ) -> tuple[list[dict[str, Any]], int]:
        with self.store.session() as db:
            documents = list(
                db.scalars(
                    select(Document)
                    .where(
                        Document.dataset_id.in_(list(scope.dataset_ids)),
                        Document.status == "ready",
                    )
                    .order_by(Document.created_at.asc())
                )
            )
        entries: list[dict[str, Any]] = []
        skipped_incomplete = 0
        version_cache: dict[str, Any] = {}
        for document in documents:
            versions: list[int]
            if include_superseded:
                with self.store.session() as db:
                    versions = list(
                        db.scalars(
                            select(DocumentVersion.version)
                            .where(DocumentVersion.document_id == document.id)
                            .order_by(DocumentVersion.version.asc())
                        )
                    )
            else:
                versions = [document.current_version]
            with self.store.session() as db:
                chunks = list(
                    db.scalars(
                        select(DocumentChunk)
                        .where(
                            DocumentChunk.document_id == document.id,
                            DocumentChunk.version.in_(versions),
                        )
                        .order_by(DocumentChunk.version.asc(), DocumentChunk.chunk_index.asc())
                    )
                )
                version_rows = list(
                    db.scalars(
                        select(DocumentVersion).where(
                            DocumentVersion.document_id == document.id,
                            DocumentVersion.version.in_(versions),
                        )
                    )
                )
                version_map = {row.version: row for row in version_rows}
            if not chunks:
                skipped_incomplete += 1
                continue
            for version_number in versions:
                version_row = version_map.get(version_number)
                if version_row is None:
                    continue
                try:
                    raw, version_dict = self.documents.read_original(
                        scope.actor_user_id, document.id, version_number
                    )
                    parsed = extract_document(
                        version_dict["original_filename"], version_dict["media_type"], raw
                    )
                except SourceIntegrityError:
                    raise
                except Exception as exc:
                    raise SourceIntegrityError(
                        f"unable to read verified original for document {document.id}"
                    ) from exc
                version_cache[version_row.id] = parsed.text
                for chunk in chunks:
                    if chunk.version_id != version_row.id:
                        continue
                    slice_text = parsed.text[chunk.start_offset : chunk.end_offset]
                    digest = hashlib.sha256(slice_text.encode("utf-8")).hexdigest()
                    if digest != chunk.text_hash:
                        raise SourceIntegrityError(
                            "chunk source slice does not match its text hash"
                        )
                    entries.append(
                        {
                            "evidence_id": chunk.id,
                            "chunk_id": chunk.id,
                            "document_id": document.id,
                            "source_id": document.id,
                            "dataset_id": document.dataset_id,
                            "title": document.title,
                            "original_filename": version_row.original_filename,
                            "media_type": version_row.media_type,
                            "data_class": version_row.data_class,
                            "version": chunk.version,
                            "version_id": chunk.version_id,
                            "chunk_index": chunk.chunk_index,
                            "start_offset": chunk.start_offset,
                            "end_offset": chunk.end_offset,
                            "page_start": chunk.page_start,
                            "page_end": chunk.page_end,
                            "text_hash": chunk.text_hash,
                            "content_hash": version_row.content_hash,
                            "cognee_data_id": chunk.cognee_data_id,
                            "status": (
                                "current"
                                if chunk.version == document.current_version
                                else "superseded"
                            ),
                            "source_time": _iso(document.updated_at),
                            "text": slice_text,
                        }
                    )
        return entries, skipped_incomplete

    # ------------------------------------------------------------ lexical
    def _rank(
        self,
        entries: list[dict[str, Any]],
        query: str,
        *,
        route: str,
        limit: int,
    ) -> list[dict[str, Any]]:
        query_tokens = list(dict.fromkeys(tokenize(query)))
        query_lower = query.strip().lower()
        if not entries:
            return []
        ascii_patterns = {
            token: re.compile(rf"(?<![a-z0-9]){re.escape(token)}(?![a-z0-9])")
            for token in query_tokens
            if token.isascii()
        }
        df: Counter[str] = Counter()
        total = len(entries)
        avg_len = sum(map(len, map(_TEXT_GETTER, entries))) / total or 1.0
        cjk_query = "".join(_CJK_SEQUENCE.findall(query_lower))
        phrase_windows = (
            [cjk_query[i : i + 4] for i in range(0, len(cjk_query) - 3, 2)]
            if len(cjk_query) >= 4
            else []
        )
        scored: list[tuple[float, dict[str, Any], int]] = []
        for entry in entries:
            text_lower = entry["text"].lower()
            length = len(entry["text"]) or 1
            score = 0.0
            matched = 0
            if ascii_patterns:
                for token in query_tokens:
                    pattern = ascii_patterns.get(token)
                    if pattern is not None:
                        if token not in text_lower:
                            continue
                        tf = len(pattern.findall(text_lower))
                    else:
                        tf = text_lower.count(token)
                    if tf <= 0:
                        continue
                    matched += 1
                    df[token] += 1
                    idf = math.log((total + 1) / (df[token] + 1)) + 1.0
                    score += idf * (tf / (tf + 0.6 + 0.4 * length / avg_len))
            else:
                for token in query_tokens:
                    tf = text_lower.count(token)
                    if tf <= 0:
                        continue
                    matched += 1
                    df[token] += 1
                    idf = math.log((total + 1) / (df[token] + 1)) + 1.0
                    score += idf * (tf / (tf + 0.6 + 0.4 * length / avg_len))
            if query_lower and query_lower in text_lower:
                score += 5.0 + len(query_lower) / 20.0
            # Phrase overlap on contiguous 4-character CJK windows boosts close matches.
            if phrase_windows:
                hits = 0
                for window in phrase_windows:
                    if window in text_lower:
                        hits += 1
                score += hits * 0.6
            if score <= 0:
                continue
            scored.append((round(score, 6), entry, matched))
        scored.sort(
            key=lambda item: (
                -item[0],
                0 if item[1]["status"] == "current" else 1,
                item[1]["document_id"],
                item[1]["chunk_index"],
            )
        )
        cap = min(max(limit, 1), 12) if route in {"broad", "temporal"} else max(limit, 1)
        ranked: list[dict[str, Any]] = []
        for score, entry, matched in scored[:cap]:
            enriched = dict(entry)
            enriched["score"] = score
            enriched["matched_terms"] = matched
            enriched["route"] = route
            ranked.append(enriched)
        return ranked

    # -------------------------------------------------------- adapter recall
    def _adapter_items(self, result: Any) -> list[Any]:
        if result is None:
            return []
        if isinstance(result, str):
            return [{"text": result}]
        if isinstance(result, list):
            return result
        if isinstance(result, dict):
            for key in ("evidence", "results", "items", "context", "chunks"):
                value = result.get(key)
                if isinstance(value, list):
                    return value
                if isinstance(value, str):
                    return [{"text": value}]
            return [result]
        return []

    def _resolve_adapter_item(
        self, scope: RetrievalScope, item: Any, *, route: str
    ) -> dict[str, Any] | None:
        identifier: str | None = None
        document_hint: str | None = None
        text_hint: str | None = None
        if isinstance(item, str):
            identifier = item
        elif isinstance(item, dict):
            for key in ("chunk_id", "evidence_id", "id"):
                value = item.get(key)
                if isinstance(value, str) and value:
                    identifier = value
                    break
            for key in ("document_id", "source_id", "doc_id"):
                value = item.get(key)
                if isinstance(value, str) and value:
                    document_hint = value
                    break
            for key in ("text", "content", "snippet"):
                value = item.get(key)
                if isinstance(value, str) and value:
                    text_hint = value
                    break
        entries, _ = self._load_corpus(scope, include_superseded=route == "temporal")
        by_chunk = {entry["chunk_id"]: entry for entry in entries}
        if identifier and identifier in by_chunk:
            block = dict(by_chunk[identifier])
            block["score"] = 10.0
            block["route"] = route
            return block
        if identifier:
            for entry in entries:
                if entry.get("cognee_data_id") == identifier:
                    block = dict(entry)
                    block["score"] = 9.0
                    block["route"] = route
                    return block
        if document_hint:
            candidates = [entry for entry in entries if entry["document_id"] == document_hint]
            if text_hint:
                lowered = text_hint.lower()
                ranked = [
                    entry
                    for entry in candidates
                    if lowered in entry["text"].lower() or entry["text"].lower() in lowered
                ]
                if ranked:
                    block = dict(ranked[0])
                    block["score"] = 9.0
                    block["route"] = route
                    return block
            if candidates:
                block = dict(candidates[0])
                block["score"] = 6.0
                block["route"] = route
                return block
        if text_hint:
            lowered = text_hint[:120].lower().strip()
            for entry in entries:
                if lowered and (
                    lowered in entry["text"].lower() or entry["text"].lower() in lowered
                ):
                    block = dict(entry)
                    block["score"] = 8.0
                    block["route"] = route
                    return block
        return None

    def search(
        self,
        scope: RetrievalScope,
        query: str,
        *,
        route: str | None = None,
        limit: int = 10,
        context_tokens: int = DEFAULT_CONTEXT_TOKENS,
    ) -> dict[str, Any]:
        """Return ranked evidence, assembled context and explicit degradation labels."""

        selected_route = route or route_query(query, scope.session_mode)
        if selected_route not in RETRIEVAL_ROUTES:
            raise ValidationError(f"unknown retrieval route: {selected_route}")
        include_superseded = selected_route == "temporal" or any(
            word in query.lower() for word in TEMPORAL_WORDS
        )
        entries, skipped_incomplete = self._load_corpus(
            scope, include_superseded=include_superseded
        )
        lexical = self._rank(entries, query, route=selected_route, limit=max(limit, 10))
        degraded = False
        degraded_reason: str | None = None
        active_jobs = self._active_jobs(scope)
        if active_jobs or skipped_incomplete:
            degraded = True
            degraded_reason = "index_incomplete"
        evidence = list(lexical)
        if selected_route in {"hybrid", "graph", "chunk", "broad", "temporal"}:
            if self.adapter is None:
                if selected_route in {"hybrid", "graph"}:
                    degraded = True
                    degraded_reason = degraded_reason or "graph_incomplete"
            else:
                recalled: list[dict[str, Any]] = []
                recall_error = False
                for dataset_id in scope.dataset_ids:
                    try:
                        result = _run_async(
                            self.adapter.recall(scope.actor_user_id, dataset_id, query)
                        )
                    except Exception:
                        recall_error = True
                        continue
                    for item in self._adapter_items(result):
                        block = self._resolve_adapter_item(scope, item, route=selected_route)
                        if block is not None:
                            recalled.append(block)
                if recall_error:
                    degraded = True
                    degraded_reason = degraded_reason or "index_backend_unavailable"
                # Adapter evidence participates in ranking/backfill with lexical candidates.
                seen = {block["chunk_id"] for block in recalled}
                evidence = recalled + [block for block in lexical if block["chunk_id"] not in seen]
                if not evidence:
                    evidence = lexical
        # Query isolation: only current-version chunks support answers unless temporal route.
        if not include_superseded:
            evidence = [block for block in evidence if block["status"] == "current"]
        if selected_route == "graph" and self.adapter is not None and not evidence:
            degraded = True
            degraded_reason = degraded_reason or "graph_incomplete"
        deduped = dedupe_evidence(evidence)
        ranked = sorted(
            deduped,
            key=lambda item: (
                -item.get("score", 0.0),
                0 if item["status"] == "current" else 1,
                item["document_id"],
                item["chunk_index"],
            ),
        )
        top = ranked[: max(limit, 1)]
        # Backfill: every evidence block must map to a persisted chunk id and exact source.
        for block in top:
            if not block.get("chunk_id") or not block.get("source_id"):
                raise SourceIntegrityError("evidence is missing a chunk source mapping")
        context = assemble_context(top, max_tokens=context_tokens)
        return {
            "scope": scope.as_dict(),
            "route": selected_route,
            "degraded": degraded,
            "degraded_reason": degraded_reason,
            "degraded_label": (
                "图索引未完成或不可用, 已降级为原文检索(未使用完整图谱结果)" if degraded else None
            ),
            "evidence": top,
            "context": context,
            "active_import_jobs": active_jobs,
            "ready_document_count": len({entry["document_id"] for entry in entries}),
            "skipped_incomplete_documents": skipped_incomplete,
        }


def dedupe_evidence(evidence: list[dict[str, Any]]) -> list[dict[str, Any]]:
    best: dict[str, dict[str, Any]] = {}
    for block in evidence:
        key = str(block["chunk_id"])
        current = best.get(key)
        if current is None or block.get("score", 0.0) > current.get("score", 0.0):
            best[key] = dict(block)
    return list(best.values())


def estimate_tokens(text: str) -> int:
    if not text:
        return 0
    return max(1, (len(text) + 1) // 2)


def merge_adjacent(evidence: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Merge consecutive chunks from the same immutable version, preserving evidence IDs."""

    ordered = sorted(
        evidence,
        key=lambda item: (
            item["document_id"],
            item["version"],
            item["chunk_index"],
        ),
    )
    merged: list[dict[str, Any]] = []
    for block in ordered:
        if merged:
            previous = merged[-1]
            if (
                previous["document_id"] == block["document_id"]
                and previous["version"] == block["version"]
                and previous["chunk_index"] + 1 == block["chunk_index"]
                and previous.get("status") == block.get("status")
            ):
                previous["chunk_index_end"] = block["chunk_index"]
                previous["end_offset"] = block["end_offset"]
                previous["page_end"] = block.get("page_end", previous.get("page_end"))
                previous["text"] = previous["text"].rstrip() + "\n" + block["text"].lstrip()
                previous["evidence_ids"] = [*previous["evidence_ids"], block["chunk_id"]]
                previous["chunk_ids"] = [*previous["chunk_ids"], block["chunk_id"]]
                previous["merged_chunks"] = previous.get("merged_chunks", 1) + 1
                continue
        copy = dict(block)
        copy["evidence_ids"] = [block["chunk_id"]]
        copy["chunk_ids"] = [block["chunk_id"]]
        copy["merged_chunks"] = 1
        merged.append(copy)
    return merged


def assemble_context(
    evidence: list[dict[str, Any]], *, max_tokens: int = DEFAULT_CONTEXT_TOKENS
) -> dict[str, Any]:
    """Rank, merge adjacent same-version chunks and enforce a hard token budget."""

    budget = min(max(int(max_tokens), 1), MAX_CONTEXT_TOKENS)
    ranked = sorted(
        dedupe_evidence(evidence),
        key=lambda item: (
            -item.get("score", 0.0),
            0 if item.get("status") == "current" else 1,
            item["document_id"],
            item["chunk_index"],
        ),
    )
    selected: list[dict[str, Any]] = []
    dropped: list[str] = []
    used = 0
    for block in ranked:
        cost = estimate_tokens(block.get("text", "")) + 12
        if used + cost > budget:
            dropped.append(str(block["chunk_id"]))
            continue
        selected.append(block)
        used += cost
    merged = merge_adjacent(selected)
    # Merging adds separators; trim from the lowest-priority block if overhead exceeds budget.
    while merged and sum(estimate_tokens(block["text"]) + 12 for block in merged) > budget:
        removed = merged.pop()
        dropped.extend(removed.get("chunk_ids", [removed["chunk_id"]]))
    evidence_ids = [item for block in merged for item in block["chunk_ids"]]
    return {
        "blocks": merged,
        "used_tokens": sum(estimate_tokens(block["text"]) + 12 for block in merged),
        "budget_tokens": budget,
        "dropped_evidence_ids": list(dict.fromkeys(dropped)),
        "evidence_ids": evidence_ids,
        "merged_chunk_count": len(selected),
    }


def split_claim_sentences(text: str) -> list[str]:
    pieces = [piece.strip(" \t-*#0123456789.") for piece in _SENTENCE_SPLIT.split(text or "")]
    return [piece for piece in pieces if len(piece) >= 4]
