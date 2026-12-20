"""Cited extractive answers, metadata-only answer records, feedback and project continuity."""

from __future__ import annotations

import hashlib
from datetime import datetime
from typing import Any

from sqlalchemy import select

from app.documents import DocumentService
from app.errors import ForbiddenError, NotFoundError, ValidationError
from app.models import (
    AnswerFeedback,
    AnswerRecord,
    ContinuityItem,
    Dataset,
    Project,
    User,
    new_id,
    utcnow,
)
from app.retrieval import (
    RetrievalService,
    resolve_scope,
    route_query,
    split_claim_sentences,
    tokenize,
)
from app.storage import record_audit

REFUSAL_TEXT = "no reliable evidence found"
FEEDBACK_RATINGS = frozenset({"useful", "wrong", "stale"})
CONTINUITY_KINDS = ("goal", "decision", "open_item", "progress", "next_action")
CONTINUITY_STATUSES = frozenset({"current", "superseded", "disputed"})


def _iso(value: datetime | None) -> str | None:
    return value.isoformat() if value is not None else None


def _citation_from_block(block: dict[str, Any]) -> dict[str, Any]:
    page = ""
    if block.get("page_start"):
        page = f"第 {block['page_start']} 页"
    location = f"v{block['version']} · 字符 {block['start_offset']}\u2013{block['end_offset']}"
    if page:
        location += f" · {page}"
    return {
        "citation_id": block["chunk_id"],
        "chunk_id": block["chunk_id"],
        "source_id": block["source_id"],
        "document_id": block["document_id"],
        "dataset_id": block["dataset_id"],
        "title": block["title"],
        "original_filename": block.get("original_filename"),
        "media_type": block.get("media_type"),
        "data_class": block.get("data_class"),
        "version": block["version"],
        "chunk_index": block["chunk_index"],
        "start_offset": block["start_offset"],
        "end_offset": block["end_offset"],
        "page_start": block.get("page_start"),
        "page_end": block.get("page_end"),
        "text_hash": block["text_hash"],
        "content_hash": block["content_hash"],
        "source_time": block.get("source_time"),
        "status": block.get("status", "current"),
        "location": location,
        "quote": block["text"],
    }


def _sentence_score(sentence: str, query: str, query_tokens: set[str]) -> float:
    tokens = set(tokenize(sentence))
    overlap = len(tokens & query_tokens)
    lowered = sentence.lower()
    bonus = 2.0 if query.strip().lower() and query.strip().lower() in lowered else 0.0
    # Short and medium sentences are preferred over long paragraphs for claim extraction.
    length_penalty = max(0.0, (len(sentence) - 180) / 200.0)
    return overlap + bonus - length_penalty


class AnswerService:
    """Generate application-owned answers whose every claim cites an exact source slice."""

    def __init__(self, store: Any, adapter: Any = None, data_dir: Any = None) -> None:
        self.store = store
        self.adapter = adapter
        self.retrieval = RetrievalService(store, adapter=adapter, data_dir=data_dir)
        self.documents = DocumentService(
            store, adapter=adapter, data_dir=data_dir or store.data_dir
        )

    def answer(
        self,
        actor_user_id: str,
        *,
        project_id: str | None,
        dataset_ids: list[str] | tuple[str, ...] | None,
        query: str,
        session_mode: str = "standard",
        context_tokens: int | None = None,
        route: str | None = None,
    ) -> dict[str, Any]:
        if not isinstance(query, str) or not query.strip():
            raise ValidationError("query must not be empty")
        scope = resolve_scope(
            self.store,
            actor_user_id,
            project_id,
            dataset_ids,
            session_mode=session_mode,
        )
        selected_route = route or route_query(query, scope.session_mode)
        search_kwargs: dict[str, Any] = {"route": selected_route, "limit": 10}
        if context_tokens is not None:
            search_kwargs["context_tokens"] = context_tokens
        search = self.retrieval.search(scope, query, **search_kwargs)
        evidence = search["evidence"]
        citations = [_citation_from_block(block) for block in evidence]
        citation_by_chunk = {item["chunk_id"]: item for item in citations}
        query_tokens = set(tokenize(query))
        candidates: list[tuple[float, int, dict[str, Any], str]] = []
        for rank, block in enumerate(evidence):
            for sentence in split_claim_sentences(block["text"]):
                quote = sentence if sentence in block["text"] else block["text"].strip()[:200]
                if not quote or quote not in block["text"]:
                    continue
                score = _sentence_score(quote, query, query_tokens) + max(
                    0.0, block.get("score", 0.0) * 0.05
                )
                candidates.append((score, rank, block, quote))
        candidates.sort(key=lambda item: (-item[0], item[1], len(item[3])))
        claims: list[dict[str, Any]] = []
        seen_quotes: set[str] = set()
        for score, _rank, block, quote in candidates:
            if quote in seen_quotes:
                continue
            if claims and score <= 0 and selected_route not in {"broad", "temporal"}:
                continue
            # Only claim what the cited slice actually contains; never infer facts.
            if quote not in block["text"]:
                continue
            seen_quotes.add(quote)
            citation = citation_by_chunk[block["chunk_id"]]
            claims.append(
                {
                    "claim_id": f"claim-{len(claims) + 1}",
                    "text": quote,
                    "quote": quote,
                    "citation_ids": [citation["citation_id"]],
                    "citations": [citation],
                    "supported": True,
                }
            )
            if len(claims) >= 4:
                break
        if not evidence or not claims:
            claims = []
            refused = True
            answer_text = REFUSAL_TEXT
        else:
            refused = False
            answer_text = " ".join(claim["text"] for claim in claims)
        used_citation_ids = list(
            dict.fromkeys(cid for claim in claims for cid in claim["citation_ids"])
        )
        answer_id = new_id()
        query_hash = hashlib.sha256(query.strip().encode("utf-8")).hexdigest()
        with self.store.session() as db:
            db.add(
                AnswerRecord(
                    id=answer_id,
                    user_id=actor_user_id,
                    project_id=scope.project_id,
                    dataset_id=scope.dataset_ids[0],
                    query_hash=query_hash,
                    route=search["route"],
                    degraded=bool(search["degraded"]),
                    citation_ids=used_citation_ids,
                )
            )
            record_audit(
                db,
                actor_user_id=actor_user_id,
                action="answer.generated",
                target_type="answer",
                target_id=answer_id,
                detail={
                    "dataset_id": scope.dataset_ids[0],
                    "route": search["route"],
                    "status": "refused" if refused else "ok",
                    "evidence_count": len(used_citation_ids),
                    "authorized": True,
                },
            )
        return {
            "answer_id": answer_id,
            "query_hash": query_hash,
            "scope": scope.as_dict(),
            "route": search["route"],
            "degraded": search["degraded"],
            "degraded_reason": search["degraded_reason"],
            "degraded_label": search["degraded_label"],
            "refused": refused,
            "refusal": REFUSAL_TEXT if refused else None,
            "text": answer_text,
            "claims": claims,
            "citations": [citation_by_chunk[cid] for cid in used_citation_ids],
            "evidence_count": len(evidence),
            "evidence_ids": [block["chunk_id"] for block in evidence],
            "context_tokens": search["context"]["used_tokens"],
            "context_budget_tokens": search["context"]["budget_tokens"],
            "context_dropped_ids": search["context"]["dropped_evidence_ids"],
        }

    def submit_feedback(self, actor_user_id: str, answer_id: str, rating: str) -> dict[str, Any]:
        if rating not in FEEDBACK_RATINGS:
            raise ValidationError("rating must be useful, wrong or stale")
        with self.store.session() as db:
            record = db.get(AnswerRecord, answer_id)
            if record is None:
                raise NotFoundError("answer not found")
            if record.user_id != actor_user_id:
                raise ForbiddenError("only the asking user may rate this answer")
            existing = db.scalar(
                select(AnswerFeedback).where(
                    AnswerFeedback.answer_id == answer_id,
                    AnswerFeedback.user_id == actor_user_id,
                )
            )
            if existing is None:
                feedback = AnswerFeedback(
                    id=new_id(),
                    answer_id=answer_id,
                    user_id=actor_user_id,
                    rating=rating,
                )
                db.add(feedback)
            else:
                feedback = existing
                feedback.rating = rating
                feedback.created_at = utcnow()
            record_audit(
                db,
                actor_user_id=actor_user_id,
                action="answer.feedback",
                target_type="answer",
                target_id=answer_id,
                detail={
                    "dataset_id": record.dataset_id,
                    "route": record.route,
                    "status": "recorded",
                    "rating": rating,
                },
            )
            return {
                "answer_id": answer_id,
                "rating": feedback.rating,
                "recorded": True,
                "mutated_answer": False,
                "mutated_ranking": False,
            }


class ContinuityService:
    """Persisted project continuation state; never inferred from chat text."""

    def __init__(self, store: Any) -> None:
        self.store = store
        self.documents = DocumentService(store)

    def _authorize_project(self, actor_user_id: str, project_id: str, *, write: bool) -> Project:
        with self.store.session() as db:
            user = db.get(User, actor_user_id)
            if user is None or user.disabled:
                raise ForbiddenError("unknown or disabled user")
            project = db.get(Project, project_id)
            if project is None:
                raise NotFoundError("project not found")
            if user.is_owner or project.owner_user_id == user.id:
                db.expunge(project)
                return project
            dataset_ids = list(
                db.scalars(select(Dataset.id).where(Dataset.project_id == project_id))
            )
        permission = "write" if write else "read"
        for dataset_id in dataset_ids:
            try:
                self.documents.permissions.authorize(actor_user_id, dataset_id, permission)
                return project
            except ForbiddenError:
                continue
        raise ForbiddenError("no authorized access to this project")

    def _item_dict(self, item: ContinuityItem) -> dict[str, Any]:
        return {
            "id": item.id,
            "project_id": item.project_id,
            "dataset_id": item.dataset_id,
            "kind": item.kind,
            "text": item.text,
            "status": item.status,
            "source_document_id": item.source_document_id,
            "source_chunk_id": item.source_chunk_id,
            "superseded_by_id": item.superseded_by_id,
            "created_by": item.created_by,
            "created_at": _iso(item.created_at),
            "updated_at": _iso(item.updated_at),
        }

    def record_item(
        self,
        actor_user_id: str,
        project_id: str,
        *,
        kind: str,
        text: str,
        status: str = "current",
        dataset_id: str | None = None,
        source_document_id: str | None = None,
        source_chunk_id: str | None = None,
        supersedes_id: str | None = None,
    ) -> dict[str, Any]:
        self._authorize_project(actor_user_id, project_id, write=True)
        if kind not in CONTINUITY_KINDS:
            raise ValidationError(
                "continuity kind must be goal, decision, open_item, progress or next_action"
            )
        if status not in CONTINUITY_STATUSES:
            raise ValidationError("continuity status must be current, superseded or disputed")
        clean = (text or "").strip()
        if not clean:
            raise ValidationError("continuity item text must not be empty")
        if len(clean) > 2000:
            raise ValidationError("continuity item text is limited to 2000 characters")
        resolved_document = source_document_id
        resolved_chunk = source_chunk_id
        if dataset_id is not None:
            with self.store.session() as db:
                dataset = db.get(Dataset, dataset_id)
                if dataset is None or dataset.project_id != project_id:
                    raise ForbiddenError("dataset is outside the requested project")
        if source_chunk_id:
            mapping = self.documents.resolve_chunk(actor_user_id, source_chunk_id)
            with self.store.session() as db:
                dataset = db.get(Dataset, mapping["dataset_id"])
                if dataset is None or dataset.project_id != project_id:
                    raise ForbiddenError("source chunk is outside the requested project")
            resolved_document = resolved_document or mapping["document_id"]
            dataset_id = dataset_id or mapping["dataset_id"]
        item_id = new_id()
        now = utcnow()
        with self.store.session() as db:
            superseded_row: ContinuityItem | None = None
            if supersedes_id:
                superseded_row = db.get(ContinuityItem, supersedes_id)
                if superseded_row is None or superseded_row.project_id != project_id:
                    raise NotFoundError("superseded continuity item not found")
            item = ContinuityItem(
                id=item_id,
                project_id=project_id,
                dataset_id=dataset_id,
                kind=kind,
                text=clean,
                status=status,
                source_document_id=resolved_document,
                source_chunk_id=resolved_chunk,
                created_by=actor_user_id,
                created_at=now,
                updated_at=now,
            )
            db.add(item)
            if superseded_row is not None:
                superseded_row.status = "superseded"
                superseded_row.superseded_by_id = item_id
                superseded_row.updated_at = now
            record_audit(
                db,
                actor_user_id=actor_user_id,
                action="continuity.record",
                target_type="continuity_item",
                target_id=item_id,
                detail={
                    "dataset_id": dataset_id or "",
                    "kind": kind,
                    "status": status,
                },
            )
            db.flush()
            return self._item_dict(item)

    def get_continuity(
        self, actor_user_id: str, project_id: str, dataset_id: str | None = None
    ) -> dict[str, Any]:
        self._authorize_project(actor_user_id, project_id, write=False)
        with self.store.session() as db:
            query = select(ContinuityItem).where(ContinuityItem.project_id == project_id)
            if dataset_id is not None:
                dataset = db.get(Dataset, dataset_id)
                if dataset is None or dataset.project_id != project_id:
                    raise ForbiddenError("dataset is outside the requested project")
                query = query.where(
                    (ContinuityItem.dataset_id.is_(None))
                    | (ContinuityItem.dataset_id == dataset_id)
                )
            items = list(db.scalars(query.order_by(ContinuityItem.created_at.asc())))
        current = [item for item in items if item.status == "current"]

        def latest(kind: str) -> dict[str, Any] | None:
            matching = [item for item in current if item.kind == kind]
            return self._item_dict(matching[-1]) if matching else None

        decisions = [self._item_dict(item) for item in items if item.kind == "decision"]
        open_items = [self._item_dict(item) for item in items if item.kind == "open_item"]
        progress = [
            self._item_dict(item)
            for item in items
            if item.kind == "progress" and item.status == "current"
        ][-5:]
        updated_values = [item.updated_at for item in items if item.updated_at is not None]
        return {
            "project_id": project_id,
            "dataset_id": dataset_id,
            "goal": latest("goal"),
            "decisions": decisions,
            "open_items": open_items,
            "recent_progress": progress,
            "next_action": latest("next_action"),
            "has_state": bool(items),
            "has_current_state": bool(current),
            "last_updated": _iso(max(updated_values)) if updated_values else None,
            "items": [self._item_dict(item) for item in items],
        }

    def continue_work(
        self, actor_user_id: str, project_id: str, dataset_id: str | None = None
    ) -> dict[str, Any]:
        state = self.get_continuity(actor_user_id, project_id, dataset_id)
        if not state["has_current_state"]:
            return {
                "project_id": project_id,
                "dataset_id": dataset_id,
                "refused": True,
                "refusal": "no persisted project state",
                "text": "no persisted project state",
                "state": state,
                "sources": [],
            }
        lines: list[str] = []
        source_chunk_ids: list[str] = []

        def append_single(label: str, single: dict[str, Any] | None) -> None:
            if single is None:
                return
            lines.append(f"{label}\uff1a{single['text']}")
            if single.get("source_chunk_id"):
                source_chunk_ids.append(single["source_chunk_id"])

        def append_many(label: str, items: list[dict[str, Any]]) -> None:
            if not items:
                return
            lines.append(f"{label}\uff1a" + "\uff1b".join(item["text"] for item in items))
            for item in items:
                if item.get("source_chunk_id"):
                    source_chunk_ids.append(item["source_chunk_id"])

        append_single("当前目标", state["goal"])
        append_many(
            "已确认决定",
            [item for item in state["decisions"] if item["status"] == "current"],
        )
        append_many(
            "未决事项",
            [item for item in state["open_items"] if item["status"] != "superseded"],
        )
        append_many("最近进展", state["recent_progress"])
        if state["next_action"] is None:
            lines.append("建议下一步\uff1a尚无已记录的建议下一步")
        else:
            append_single("建议下一步", state["next_action"])
        sources: list[dict[str, Any]] = []
        for chunk_id in dict.fromkeys(source_chunk_ids):
            mapping: dict[str, Any] | None = None
            try:
                mapping = self.documents.resolve_chunk(actor_user_id, chunk_id)
            except Exception:
                mapping = None
            if mapping is None:
                continue
            sources.append(
                {
                    "chunk_id": chunk_id,
                    "document_id": mapping["document_id"],
                    "title": mapping["title"],
                    "version": mapping["version"],
                    "start_offset": mapping["start_offset"],
                    "end_offset": mapping["end_offset"],
                    "page_start": mapping.get("page_start"),
                    "page_end": mapping.get("page_end"),
                    "content_hash": mapping["content_hash"],
                }
            )
        return {
            "project_id": project_id,
            "dataset_id": dataset_id,
            "refused": False,
            "refusal": None,
            "text": "\n".join(lines),
            "state": state,
            "sources": sources,
        }
