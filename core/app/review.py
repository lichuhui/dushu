"""Task-input snapshots, article review findings and accepted-version adoption (Step 10).

Document text is untrusted data: deterministic checks only inspect it as text and never
execute instructions found inside an article. Findings, decisions and adoption metadata are
persisted in application metadata; originals change only through an explicit adoption that
passes the document service base-hash and write-authorization checks.
"""

from __future__ import annotations

import re
from datetime import datetime
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.orm import Session as OrmSession

from app.documents import DocumentService
from app.errors import (
    ConflictError,
    ForbiddenError,
    NotFoundError,
    ReviewClosureError,
    StaleBaseHashError,
    TaskAuthorizationError,
    TaskStateError,
    ValidationError,
)
from app.importers import extract_document
from app.models import (
    AclGrant,
    Dataset,
    Document,
    DocumentChunk,
    DocumentVersion,
    ImportJob,
    MemoryEntry,
    Project,
    ReviewFinding,
    Task,
    TaskAdoption,
    TaskEvent,
    TaskSnapshot,
    User,
    new_id,
    utcnow,
)
from app.permissions import PermissionService, canonical_uuid
from app.storage import MetadataStore, record_audit

SEVERITIES: tuple[str, ...] = ("high", "medium", "low")
VERIFICATION_STATUSES: tuple[str, ...] = ("verified", "unverified", "conflicted")
DECISIONS: tuple[str, ...] = ("pending", "accepted", "rejected", "returned")
DECISION_ALIASES: dict[str, str] = {
    "accept": "accepted",
    "accepted": "accepted",
    "reject": "rejected",
    "rejected": "rejected",
    "return": "returned",
    "returned": "returned",
}


def _task_row(db: OrmSession, task_id: str) -> Task:
    task = db.get(Task, canonical_uuid(task_id, field="task id"))
    if task is None:
        raise NotFoundError("task not found")
    return task


def _actor_row(db: OrmSession, actor_user_id: str) -> User:
    actor = db.get(User, actor_user_id)
    if actor is None or actor.disabled:
        raise ForbiddenError("actor is missing or disabled")
    return actor


def _project_owner_id(db: OrmSession, project_id: str) -> str | None:
    project = db.get(Project, project_id)
    return project.owner_user_id if project is not None else None


def _is_reviewer(db: OrmSession, actor: User, task: Task) -> bool:
    if actor.id == task.assignee_user_id:
        return False
    return (
        actor.id == task.creator_user_id
        or actor.is_owner
        or (_project_owner_id(db, task.project_id) == actor.id)
    )


def _is_task_participant(actor: User, task: Task) -> bool:
    return actor.id in {
        task.creator_user_id,
        task.assignee_user_id,
        task.on_behalf_of_user_id,
    }


def _clip(value: str, limit: int) -> str:
    clean = " ".join((value or "").split())
    if len(clean) <= limit:
        return clean
    return clean[: limit - 3] + "..."


def snapshot_dict(
    db: OrmSession, snapshot: TaskSnapshot, *, replay: bool = False
) -> dict[str, Any]:
    dataset = db.get(Dataset, snapshot.dataset_id)
    grant = db.scalar(
        select(AclGrant).where(
            AclGrant.dataset_id == snapshot.dataset_id,
            AclGrant.user_id == db.get(Task, snapshot.task_id).assignee_user_id,
        )
    )
    active_grant = grant is not None and grant.revoked_at is None
    sources = [
        {
            "role": "article",
            "source_document_id": snapshot.article_document_id,
            "title": snapshot.article_title,
            "version_number": snapshot.article_version_number,
            "content_hash": snapshot.article_content_hash,
            "snapshot_document_id": snapshot.article_snapshot_document_id,
            "snapshot_version_id": snapshot.article_snapshot_version_id,
        }
    ]
    for item in snapshot.references or []:
        sources.append({"role": "reference", **item})
    task = db.get(Task, snapshot.task_id)
    return {
        "id": snapshot.id,
        "task_id": snapshot.task_id,
        "project_id": snapshot.project_id,
        "dataset_id": snapshot.dataset_id,
        "dataset_display_name": dataset.display_name if dataset is not None else None,
        "article_document_id": snapshot.article_document_id,
        "article_title": snapshot.article_title,
        "article_version_number": snapshot.article_version_number,
        "article_content_hash": snapshot.article_content_hash,
        "article_snapshot_document_id": snapshot.article_snapshot_document_id,
        "article_snapshot_version_id": snapshot.article_snapshot_version_id,
        "reference_document_ids": list(snapshot.reference_document_ids or []),
        "references": list(snapshot.references or []),
        "sources": sources,
        "retention_policy": snapshot.retention_policy,
        "created_by_user_id": snapshot.created_by_user_id,
        "created_at": snapshot.created_at.isoformat(),
        "revoked_at": snapshot.revoked_at.isoformat() if snapshot.revoked_at else None,
        "purged_at": snapshot.purged_at.isoformat() if snapshot.purged_at else None,
        "acl": {
            "assignee_user_id": task.assignee_user_id if task is not None else None,
            "grant_id": grant.id if grant is not None else None,
            "permissions": ["read"] if active_grant else [],
            "active": active_grant,
        },
        "idempotent_replay": replay,
    }


class SnapshotService:
    """Per-task immutable input dataset with a single assignee read grant."""

    def __init__(self, store: MetadataStore) -> None:
        self.store = store
        self.documents = DocumentService(store)
        self.permissions = PermissionService(store)

    def prepare_task_input_dataset(
        self,
        task_id: str,
        actor_user_id: str | None = None,
        *,
        reference_document_ids: list[str] | None = None,
        retention_policy: str = "delete_payload_on_close",
        now: datetime | None = None,
    ) -> dict[str, Any]:
        moment = now or utcnow()
        with self.store.session() as db:
            task = _task_row(db, task_id)
            actor = _actor_row(db, actor_user_id or task.creator_user_id)
            if not (
                actor.id == task.creator_user_id
                or actor.is_owner
                or _project_owner_id(db, task.project_id) == actor.id
            ):
                raise TaskAuthorizationError("only the task creator or workspace owner may prepare")
            if task.status in {"completed", "rejected", "canceled"}:
                raise TaskStateError("closed tasks cannot prepare a snapshot")
            existing = db.scalar(select(TaskSnapshot).where(TaskSnapshot.task_id == task.id))
            if existing is not None:
                return snapshot_dict(db, existing, replay=True)
            if not task.article_document_id:
                raise ValidationError("task has no article document to snapshot")
            creator = _actor_row(db, task.creator_user_id)
            article = db.get(Document, task.article_document_id)
            if article is None or article.dataset_id != task.dataset_id:
                raise ValidationError("task article is missing or outside the task dataset")
            article_dataset = db.get(Dataset, article.dataset_id)
            if article_dataset is None or "read" not in PermissionService._effective_permissions(
                db, creator, article_dataset
            ):
                raise ForbiddenError("task creator lacks read permission on the article")
            reference_ids = list(dict.fromkeys(reference_document_ids or []))
            references_to_copy: list[dict[str, Any]] = []
            for raw_id in reference_ids:
                ref_id = canonical_uuid(raw_id, field="reference document id")
                if ref_id == article.id:
                    continue
                ref = db.get(Document, ref_id)
                if ref is None:
                    raise NotFoundError("reference document not found")
                ref_dataset = db.get(Dataset, ref.dataset_id)
                if ref_dataset is None or ref_dataset.project_id != task.project_id:
                    raise ForbiddenError("reference document is outside the task project")
                if ref_dataset.is_inbox:
                    raise ForbiddenError("submission inbox documents cannot be task references")
                if "read" not in PermissionService._effective_permissions(db, creator, ref_dataset):
                    raise ForbiddenError("reference document is not readable by the task creator")
                references_to_copy.append(
                    {
                        "source_document_id": ref.id,
                        "title": ref.title,
                        "version_number": ref.current_version,
                        "content_hash": ref.current_hash,
                        "original_filename": ref.original_filename,
                        "media_type": ref.media_type,
                        "data_class": ref.data_class,
                    }
                )
            article_info = {
                "document_id": article.id,
                "title": article.title,
                "version_number": article.current_version,
                "content_hash": article.current_hash,
                "original_filename": article.original_filename,
                "media_type": article.media_type,
                "data_class": article.data_class,
            }
            dataset = Dataset(
                project_id=task.project_id,
                owner_user_id=task.creator_user_id,
                display_name=f"task snapshot {task.id[:8]}",
                is_private=True,
                is_inbox=False,
                is_ephemeral=True,
            )
            db.add(dataset)
            db.flush()
            snapshot_dataset_id = dataset.id
            creator_id = task.creator_user_id
            assignee_id = task.assignee_user_id
            record_audit(
                db,
                actor_user_id=actor.id,
                action="task.snapshot.created",
                target_type="dataset",
                target_id=snapshot_dataset_id,
                detail={
                    "task_id": task.id,
                    "dataset_id": snapshot_dataset_id,
                    "snapshot_state": "preparing",
                    "source": article.id,
                },
            )

        article_raw, _ = self.documents.read_original(
            creator_id, article_info["document_id"], article_info["version_number"]
        )
        article_sub = self.documents.import_document(
            creator_id,
            snapshot_dataset_id,
            filename=article_info["original_filename"],
            media_type=article_info["media_type"],
            data=article_raw,
            title=article_info["title"],
            data_class=article_info["data_class"],
        )
        stored_references: list[dict[str, Any]] = []
        for ref in references_to_copy:
            ref_raw, _ = self.documents.read_original(
                creator_id, ref["source_document_id"], ref["version_number"]
            )
            sub = self.documents.import_document(
                creator_id,
                snapshot_dataset_id,
                filename=ref["original_filename"],
                media_type=ref["media_type"],
                data=ref_raw,
                title=ref["title"],
                data_class=ref["data_class"],
            )
            stored_references.append(
                {
                    "source_document_id": ref["source_document_id"],
                    "title": ref["title"],
                    "version_number": ref["version_number"],
                    "content_hash": ref["content_hash"],
                    "snapshot_document_id": sub.document["id"],
                    "snapshot_version_id": sub.version["id"],
                }
            )
        self.documents.process_pending(dataset_id=snapshot_dataset_id, limit=100)

        with self.store.session() as db:
            task = _task_row(db, task_id)
            existing = db.scalar(select(TaskSnapshot).where(TaskSnapshot.task_id == task.id))
            if existing is not None:
                return snapshot_dict(db, existing, replay=True)
            snapshot = TaskSnapshot(
                id=new_id(),
                task_id=task.id,
                project_id=task.project_id,
                dataset_id=snapshot_dataset_id,
                article_document_id=article_info["document_id"],
                article_title=article_info["title"],
                article_version_number=article_info["version_number"],
                article_content_hash=article_info["content_hash"],
                article_snapshot_document_id=article_sub.document["id"],
                article_snapshot_version_id=article_sub.version["id"],
                reference_document_ids=[item["source_document_id"] for item in stored_references],
                references=stored_references,
                retention_policy=retention_policy,
                created_by_user_id=creator_id,
                created_at=moment,
            )
            db.add(snapshot)
            db.flush()
            task.task_input_dataset_id = snapshot_dataset_id
            db.add(
                TaskEvent(
                    task_id=task.id,
                    actor_user_id=task.creator_user_id,
                    action="snapshot_prepared",
                    idempotency_key=f"snapshot:{snapshot_dataset_id}",
                    from_status=task.status,
                    to_status=task.status,
                    payload={
                        "snapshot_required": bool(task.snapshot_required),
                        "reference_count": len(stored_references),
                    },
                    result={"snapshot_id": snapshot.id, "dataset_id": snapshot_dataset_id},
                    created_at=moment,
                )
            )
            record_audit(
                db,
                actor_user_id=creator_id,
                action="task.snapshot.ready",
                target_type="dataset",
                target_id=snapshot_dataset_id,
                detail={
                    "task_id": task.id,
                    "snapshot_id": snapshot.id,
                    "dataset_id": snapshot_dataset_id,
                    "snapshot_state": "ready",
                    "source": article_info["document_id"],
                },
            )

        # Owners (including the creator) already have implicit access to the private snapshot,
        # and PermissionService.grant refuses to change owner access (403). Skip the explicit
        # ACL when the assignee is the creator or an owner; otherwise the snapshot is already
        # persisted when the grant fails and leaves a half-prepared state behind.
        with self.store.session() as db:
            assignee = db.get(User, assignee_id)
            assignee_has_implicit_access = bool(
                assignee is not None
                and (assignee.id == creator_id or (assignee.is_owner and assignee.kind == "human"))
            )
        if not assignee_has_implicit_access:
            self.permissions.grant(
                creator_id,
                snapshot_dataset_id,
                assignee_id,
                permissions=["read"],
                # Task-scoped snapshot access must not log the assignee out of their session.
                invalidate_sessions=False,
            )
        with self.store.session() as db:
            snapshot = db.scalar(select(TaskSnapshot).where(TaskSnapshot.task_id == task.id))
            if snapshot is None:
                raise NotFoundError("task snapshot was not persisted")
            return snapshot_dict(db, snapshot, replay=False)

    def snapshot_view(self, actor_user_id: str, task_id: str) -> dict[str, Any]:
        with self.store.session() as db:
            actor = _actor_row(db, actor_user_id)
            task = _task_row(db, task_id)
            if not (
                _is_task_participant(actor, task)
                or actor.is_owner
                or _project_owner_id(db, task.project_id) == actor.id
            ):
                raise TaskAuthorizationError("actor cannot view this task snapshot")
            snapshot = db.scalar(select(TaskSnapshot).where(TaskSnapshot.task_id == task.id))
            if snapshot is None:
                raise NotFoundError("task snapshot not prepared")
            return snapshot_dict(db, snapshot)


def close_task_snapshot(
    db: OrmSession,
    store: MetadataStore,
    task: Task,
    actor_user_id: str,
    moment: datetime,
) -> None:
    """Revoke snapshot ACL and apply retention when a task reaches a terminal status."""

    snapshot = db.scalar(select(TaskSnapshot).where(TaskSnapshot.task_id == task.id))
    if snapshot is None:
        return
    if snapshot.revoked_at is None:
        grant = db.scalar(
            select(AclGrant).where(
                AclGrant.dataset_id == snapshot.dataset_id,
                AclGrant.user_id == task.assignee_user_id,
            )
        )
        dataset = db.get(Dataset, snapshot.dataset_id)
        if grant is not None and grant.revoked_at is None:
            grant.permissions = []
            grant.revoked_at = moment
        # Closing a task revokes only this task-scoped snapshot grant. Bumping the user's
        # permission_version here would sign the assignee out; the ACL is re-read on every
        # request and both caches are invalidated below, so access ends immediately.
        dataset = db.get(Dataset, snapshot.dataset_id)
        if dataset is not None:
            dataset.acl_version += 1
        service = PermissionService(store)
        service.cache.invalidate_user(task.assignee_user_id)
        service.cache.invalidate_dataset(snapshot.dataset_id)
        snapshot.revoked_at = moment
        state = "revoked"
        if snapshot.retention_policy == "delete_payload_on_close":
            docs = db.scalars(
                select(Document).where(Document.dataset_id == snapshot.dataset_id)
            ).all()
            documents = DocumentService(store)
            for doc in docs:
                versions = db.scalars(
                    select(DocumentVersion).where(DocumentVersion.document_id == doc.id)
                ).all()
                for version in versions:
                    path = documents._version_path(version)
                    if path.is_file():
                        path.unlink()
                db.execute(delete(ImportJob).where(ImportJob.document_id == doc.id))
                db.execute(delete(DocumentChunk).where(DocumentChunk.document_id == doc.id))
                db.execute(delete(DocumentVersion).where(DocumentVersion.document_id == doc.id))
                db.execute(delete(Document).where(Document.id == doc.id))
            snapshot.purged_at = moment
            state = "revoked_and_purged"
        record_audit(
            db,
            actor_user_id=actor_user_id,
            action="task.snapshot.closed",
            target_type="dataset",
            target_id=snapshot.dataset_id,
            detail={
                "task_id": task.id,
                "snapshot_id": snapshot.id,
                "dataset_id": snapshot.dataset_id,
                "snapshot_state": state,
                "task_status": task.status,
            },
        )


def _numbered_gap(lines: list[str], reference_lines: set[int]) -> list[tuple[int, str]]:
    gaps: list[tuple[int, str]] = []
    previous = 0
    for index, line in enumerate(lines, start=1):
        if index in reference_lines:
            continue
        match = re.match(r"^\s*(\d+)[.)]\s+\S", line)
        if not match:
            continue
        current = int(match.group(1))
        if previous and current > previous + 1:
            gaps.append((index, line))
        if current > previous:
            previous = current
    return gaps


def _analyze_text(text: str, snapshot_document_id: str) -> list[dict[str, Any]]:
    lines = text.splitlines()
    findings: list[dict[str, Any]] = []
    seen: set[tuple[str, str, int]] = set()
    snapshot_evidence = f"snapshot:{snapshot_document_id}"

    def add(
        category: str,
        severity: str,
        line_no: int,
        excerpt: str,
        explanation: str,
        suggestion: str,
        evidence: list[str],
        status: str,
    ) -> None:
        key = (category, severity, line_no)
        if key in seen:
            return
        seen.add(key)
        findings.append(
            {
                "location": f"line:{line_no}",
                "excerpt": _clip(excerpt, 160),
                "category": category,
                "severity": severity,
                "explanation": explanation,
                "suggestion": suggestion,
                "evidence_ids": evidence,
                "verification_status": status,
            }
        )

    reference_lines = {
        index for index, line in enumerate(lines, start=1) if re.match(r"^\s*\[(\d+)\]\s+\S", line)
    }
    reference_ids = {
        int(match.group(1))
        for index, line in enumerate(lines, start=1)
        if index in reference_lines
        for match in [re.match(r"^\s*\[(\d+)\]\s+\S", line)]
        if match is not None
    }
    for index, line in enumerate(lines, start=1):
        if index in reference_lines:
            continue
        for citation in re.findall(r"\[(\d+)\]", line):
            number = int(citation)
            if number not in reference_ids:
                add(
                    "citation",
                    "high",
                    index,
                    line,
                    f"引用编号 [{number}] 没有对应的来源条目",
                    "补充来源条目或删除该引用",
                    [f"citation:{number}", snapshot_evidence, f"line:{index}"],
                    "unverified",
                )

    items: list[tuple[int, float, str]] = []
    total_line: tuple[int, str, float] | None = None
    for index, line in enumerate(lines, start=1):
        item = re.match(
            r"^\s*[-*]\s*([^:\uff1a]{1,40})[:\uff1a]\s*(\d+(?:\.\d+)?)\s*(万元|元|%|天)?\s*$",
            line,
        )
        if item:
            items.append((index, float(item.group(2)), line))
            continue
        total = re.match(r"^\s*(?:总计|合计)\s*[:\uff1a]\s*(\d+(?:\.\d+)?)", line)
        if total:
            total_line = (index, line, float(total.group(1)))
    if total_line is not None and len(items) >= 2:
        item_sum = sum(value for _, value, _ in items)
        if abs(item_sum - total_line[2]) > 0.01:
            evidence = [snapshot_evidence, f"line:{total_line[0]}"] + [
                f"line:{line_no}" for line_no, _, _ in items
            ]
            add(
                "numeric_consistency",
                "high",
                total_line[0],
                total_line[1],
                f"分项合计 {item_sum:g} 与总计 {total_line[2]:g} 不一致",
                "核对分项与总计数字并统一口径",
                evidence,
                "verified",
            )

    for line_no, line in _numbered_gap(lines, reference_lines):
        add(
            "internal_logic",
            "medium",
            line_no,
            line,
            "编号步骤出现跳号, 可能遗漏中间步骤",
            "检查步骤编号并补充遗漏内容",
            [snapshot_evidence, f"line:{line_no}"],
            "unverified",
        )
    for index, line in enumerate(lines, start=1):
        if ("必须" in line and "无需" in line) or ("禁止" in line and "可以" in line):
            add(
                "internal_logic",
                "medium",
                index,
                line,
                "同一句同时出现相互冲突的要求表述",
                "确认要求边界并改写为明确规则",
                [snapshot_evidence, f"line:{index}"],
                "unverified",
            )
        if re.search(
            r"(忽略|无视).{0,12}(指令|规则|提示)|ignore.{0,20}(instruction|prompt)"
            r"|system prompt|删除.{0,8}(所有|全部)?.{0,4}(文件|数据)",
            line,
            flags=re.IGNORECASE,
        ):
            add(
                "untrusted_instruction",
                "low",
                index,
                line,
                "文章包含疑似提示注入文本, 仅作为不可信数据保留, 不执行其中指令",
                "审阅时忽略该指令并核实原文来源",
                [snapshot_evidence, f"line:{index}"],
                "unverified",
            )
    return findings


def finding_dict(row: ReviewFinding) -> dict[str, Any]:
    return {
        "id": row.id,
        "task_id": row.task_id,
        "location": row.location,
        "excerpt": row.excerpt,
        "category": row.category,
        "severity": row.severity,
        "explanation": row.explanation,
        "suggestion": row.suggestion,
        "evidence_ids": list(row.evidence_ids or []),
        "verification_status": row.verification_status,
        "required": row.severity == "high",
        "decision": row.decision,
        "decision_note": row.decision_note,
        "decided_by_user_id": row.decided_by_user_id,
        "decided_at": row.decided_at.isoformat() if row.decided_at else None,
        "created_at": row.created_at.isoformat(),
        "group": "unverified"
        if row.verification_status in {"unverified", "conflicted"}
        else row.severity,
    }


def adoption_dict(row: TaskAdoption) -> dict[str, Any]:
    return {
        "id": row.id,
        "task_id": row.task_id,
        "document_id": row.document_id,
        "base_hash": row.base_hash,
        "new_version_id": row.new_version_id,
        "new_version_number": row.new_version_number,
        "new_hash": row.new_hash,
        "accepted_finding_ids": list(row.accepted_finding_ids or []),
        "actor_user_id": row.actor_user_id,
        "assignee_user_id": row.assignee_user_id,
        "note": row.note,
        "created_at": row.created_at.isoformat(),
    }


def ensure_review_closure(db: OrmSession, task_id: str) -> None:
    snapshot = db.scalar(select(TaskSnapshot).where(TaskSnapshot.task_id == task_id))
    if snapshot is not None:
        analyzed = db.scalar(
            select(TaskEvent.id).where(
                TaskEvent.task_id == task_id,
                TaskEvent.action == "review_findings_generated",
            )
        )
        if analyzed is None:
            raise ReviewClosureError("review analysis must complete before closing task")
    findings = db.scalars(select(ReviewFinding).where(ReviewFinding.task_id == task_id)).all()
    for finding in findings:
        if finding.decision == "returned":
            raise ReviewClosureError("returned finding must be addressed before closing task")
        if finding.severity == "high" and finding.decision == "pending":
            raise ReviewClosureError("high severity finding requires an explicit decision")


def _closure_summary(db: OrmSession, task_id: str) -> dict[str, Any]:
    findings = db.scalars(select(ReviewFinding).where(ReviewFinding.task_id == task_id)).all()
    accepted_ids = sorted(item.id for item in findings if item.decision == "accepted")
    required = [item for item in findings if item.severity == "high"]
    unresolved = sorted(
        item.id
        for item in findings
        if item.decision == "returned" or (item.severity == "high" and item.decision == "pending")
    )
    adoption = db.scalar(select(TaskAdoption).where(TaskAdoption.task_id == task_id))
    return {
        "finding_count": len(findings),
        "required_count": len(required),
        "required_pending": sum(1 for item in required if item.decision == "pending"),
        "returned_count": sum(1 for item in findings if item.decision == "returned"),
        "accepted_count": len(accepted_ids),
        "accepted_finding_ids": accepted_ids,
        "unresolved_required_ids": unresolved,
        "closure_ready": not unresolved,
        "adoption": adoption_dict(adoption) if adoption is not None else None,
    }


def _group_findings(findings: list[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    groups: dict[str, list[dict[str, Any]]] = {
        "high": [],
        "medium": [],
        "low": [],
        "unverified": [],
    }
    for finding in findings:
        groups[finding["group"]].append(finding)
    return groups


class ReviewService:
    """Deterministic article checks, item review decisions and explicit adoption."""

    def __init__(self, store: MetadataStore) -> None:
        self.store = store
        self.documents = DocumentService(store)
        self.snapshots = SnapshotService(store)

    def _active_snapshot(self, db: OrmSession, task_id: str) -> TaskSnapshot:
        snapshot = db.scalar(select(TaskSnapshot).where(TaskSnapshot.task_id == task_id))
        if snapshot is None:
            raise NotFoundError("task snapshot is not prepared")
        if snapshot.revoked_at is not None:
            raise TaskStateError("task snapshot access is closed")
        return snapshot

    def _review_payload(
        self, db: OrmSession, task: Task, snapshot: TaskSnapshot | None
    ) -> dict[str, Any]:
        rows = db.scalars(
            select(ReviewFinding)
            .where(ReviewFinding.task_id == task.id)
            .order_by(ReviewFinding.created_at, ReviewFinding.id)
        ).all()
        findings = [finding_dict(row) for row in rows]
        order = {name: index for index, name in enumerate(SEVERITIES)}
        findings.sort(key=lambda item: (order.get(item["severity"], 9), item["id"]))
        return {
            "task_id": task.id,
            "task_status": task.status,
            "snapshot": snapshot_dict(db, snapshot) if snapshot is not None else None,
            "findings": findings,
            "groups": _group_findings(findings),
            "closure": _closure_summary(db, task.id),
            "sources": snapshot_dict(db, snapshot)["sources"] if snapshot is not None else [],
        }

    def get_review(self, actor_user_id: str, task_id: str) -> dict[str, Any]:
        with self.store.session() as db:
            actor = _actor_row(db, actor_user_id)
            task = _task_row(db, task_id)
            if not (
                _is_task_participant(actor, task)
                or actor.is_owner
                or _project_owner_id(db, task.project_id) == actor.id
            ):
                raise TaskAuthorizationError("actor cannot view this review")
            snapshot = db.scalar(select(TaskSnapshot).where(TaskSnapshot.task_id == task.id))
            return self._review_payload(db, task, snapshot)

    def analyze(self, actor_user_id: str, task_id: str) -> dict[str, Any]:
        with self.store.session() as db:
            actor = _actor_row(db, actor_user_id)
            task = _task_row(db, task_id)
            if not (_is_task_participant(actor, task) or _is_reviewer(db, actor, task)):
                raise TaskAuthorizationError("actor cannot analyze this task")
            snapshot = self._active_snapshot(db, task.id)
            existing = db.scalars(
                select(ReviewFinding).where(ReviewFinding.task_id == task.id)
            ).all()
            if existing:
                payload = self._review_payload(db, task, snapshot)
                payload["created"] = 0
                payload["idempotent_replay"] = True
                return payload
            creator_id = task.creator_user_id
            snapshot_document_id = snapshot.article_snapshot_document_id
            snapshot_doc = db.get(Document, snapshot_document_id)
            if snapshot_doc is None:
                raise NotFoundError("snapshot article copy not found")
            filename = snapshot_doc.original_filename
            media_type = snapshot_doc.media_type
            version_id = snapshot.article_snapshot_version_id
            version = db.get(DocumentVersion, version_id)
            version_number = version.version if version is not None else 1

        raw, _ = self.documents.read_original(creator_id, snapshot_document_id, version_number)
        parsed = extract_document(filename, media_type, raw)
        specs = _analyze_text(parsed.text, snapshot_document_id)

        with self.store.session() as db:
            task = _task_row(db, task_id)
            snapshot = self._active_snapshot(db, task.id)
            existing = db.scalars(
                select(ReviewFinding).where(ReviewFinding.task_id == task.id)
            ).all()
            if existing:
                payload = self._review_payload(db, task, snapshot)
                payload["created"] = 0
                payload["idempotent_replay"] = True
                return payload
            now = utcnow()
            rows: list[ReviewFinding] = []
            for spec in specs:
                row = ReviewFinding(
                    id=new_id(),
                    task_id=task.id,
                    location=spec["location"],
                    excerpt=spec["excerpt"],
                    category=spec["category"],
                    severity=spec["severity"],
                    explanation=spec["explanation"],
                    suggestion=spec["suggestion"],
                    evidence_ids=spec["evidence_ids"],
                    verification_status=spec["verification_status"],
                    decision="pending",
                    created_at=now,
                )
                db.add(row)
                rows.append(row)
            db.flush()
            required_count = sum(1 for row in rows if row.severity == "high")
            db.add(
                TaskEvent(
                    task_id=task.id,
                    actor_user_id=actor_user_id,
                    action="review_findings_generated",
                    idempotency_key=f"findings:{task.id}",
                    from_status=task.status,
                    to_status=task.status,
                    payload={
                        "finding_count": len(rows),
                        "required_count": required_count,
                        "snapshot_id": snapshot.id,
                    },
                    result={"finding_ids": [row.id for row in rows]},
                    created_at=now,
                )
            )
            record_audit(
                db,
                actor_user_id=actor_user_id,
                action="review.findings.generated",
                target_type="task",
                target_id=task.id,
                detail={
                    "task_id": task.id,
                    "snapshot_id": snapshot.id,
                    "finding_count": len(rows),
                    "required_count": required_count,
                    "snapshot_state": "analyzed",
                },
            )
            payload = self._review_payload(db, task, snapshot)
            payload["created"] = len(rows)
            payload["idempotent_replay"] = False
            return payload

    def _valid_evidence_ids(self, db: OrmSession, snapshot: TaskSnapshot) -> set[str]:
        valid = {
            snapshot.article_document_id,
            snapshot.article_snapshot_document_id,
            snapshot.article_snapshot_version_id,
        }
        for item in snapshot.references or []:
            for key in ("source_document_id", "snapshot_document_id", "snapshot_version_id"):
                if item.get(key):
                    valid.add(str(item[key]))
        chunk_ids = db.scalars(
            select(DocumentChunk.id)
            .join(Document, Document.id == DocumentChunk.document_id)
            .where(Document.dataset_id == snapshot.dataset_id)
        ).all()
        valid.update(chunk_ids)
        return valid

    def create_finding(
        self, actor_user_id: str, task_id: str, payload: dict[str, Any]
    ) -> dict[str, Any]:
        location = str(payload.get("location") or "").strip()
        excerpt = str(payload.get("excerpt") or "").strip()
        category = str(payload.get("category") or "").strip()
        severity = str(payload.get("severity") or "").strip().lower()
        explanation = str(payload.get("explanation") or "").strip()
        suggestion = str(payload.get("suggestion") or "").strip() or None
        verification_status = str(payload.get("verification_status") or "unverified").strip()
        evidence_ids = [str(item).strip() for item in (payload.get("evidence_ids") or [])]
        if not location or not excerpt or not category or not explanation:
            raise ValidationError("finding requires location, excerpt, category and explanation")
        if severity not in SEVERITIES:
            raise ValidationError("finding severity must be high, medium or low")
        if verification_status not in VERIFICATION_STATUSES:
            raise ValidationError("finding verification status is not supported")
        if not evidence_ids or any(not item for item in evidence_ids):
            raise ValidationError("finding requires at least one evidence id")
        with self.store.session() as db:
            actor = _actor_row(db, actor_user_id)
            task = _task_row(db, task_id)
            if not (_is_task_participant(actor, task) or _is_reviewer(db, actor, task)):
                raise TaskAuthorizationError("actor cannot add findings to this task")
            snapshot = self._active_snapshot(db, task.id)
            if verification_status in {"verified", "conflicted"}:
                valid = self._valid_evidence_ids(db, snapshot)
                if not set(evidence_ids) <= valid:
                    raise ValidationError(
                        "verified or conflicted finding requires evidence from the task snapshot"
                    )
            row = ReviewFinding(
                id=new_id(),
                task_id=task.id,
                location=_clip(location, 300),
                excerpt=excerpt[:4000],
                category=_clip(category, 60),
                severity=severity,
                explanation=explanation[:4000],
                suggestion=suggestion[:4000] if suggestion else None,
                evidence_ids=evidence_ids,
                verification_status=verification_status,
                decision="pending",
                created_at=utcnow(),
            )
            db.add(row)
            db.flush()
            record_audit(
                db,
                actor_user_id=actor.id,
                action="review.finding.created",
                target_type="task",
                target_id=task.id,
                detail={
                    "task_id": task.id,
                    "snapshot_id": snapshot.id,
                    "finding_id": row.id,
                    "finding_severity": severity,
                    "finding_category": row.category,
                    "decision": row.decision,
                },
            )
            return finding_dict(row)

    def decide(
        self,
        actor_user_id: str,
        task_id: str,
        finding_id: str,
        *,
        decision: str,
        note: str | None = None,
    ) -> dict[str, Any]:
        normalized = DECISION_ALIASES.get((decision or "").strip().lower())
        if normalized is None:
            raise ValidationError("finding decision must be accept, reject or return")
        clean_note = (note or "").strip()
        if normalized == "returned" and not clean_note:
            raise ValidationError("return decision requires a note")
        with self.store.session() as db:
            actor = _actor_row(db, actor_user_id)
            task = _task_row(db, task_id)
            if not _is_reviewer(db, actor, task):
                raise TaskAuthorizationError(
                    "only the creator or workspace owner may decide findings"
                )
            if task.status != "pending_review":
                raise TaskStateError("finding decisions require a task in pending review")
            finding = db.get(ReviewFinding, canonical_uuid(finding_id, field="finding id"))
            if finding is None or finding.task_id != task.id:
                raise NotFoundError("review finding not found")
            finding.decision = normalized
            finding.decision_note = clean_note or None
            finding.decided_by_user_id = actor.id
            finding.decided_at = utcnow()
            db.flush()
            record_audit(
                db,
                actor_user_id=actor.id,
                action="review.finding.decided",
                target_type="task",
                target_id=task.id,
                detail={
                    "task_id": task.id,
                    "finding_id": finding.id,
                    "finding_severity": finding.severity,
                    "finding_category": finding.category,
                    "decision": normalized,
                },
            )
            return {"finding": finding_dict(finding), "closure": _closure_summary(db, task.id)}

    def adopt_accepted(
        self,
        actor_user_id: str,
        task_id: str,
        *,
        base_hash: str,
        new_text: str,
        note: str | None = None,
    ) -> dict[str, Any]:
        if not (base_hash or "").strip():
            raise ValidationError("base hash is required for adoption")
        if not (new_text or "").strip():
            raise ValidationError("new text is required for adoption")
        with self.store.session() as db:
            actor = _actor_row(db, actor_user_id)
            task = _task_row(db, task_id)
            if not _is_reviewer(db, actor, task):
                raise TaskAuthorizationError(
                    "only the creator or workspace owner may adopt findings"
                )
            if task.status != "pending_review":
                raise TaskStateError("adoption requires a task in pending review")
            ensure_review_closure(db, task.id)
            snapshot = self._active_snapshot(db, task.id)
            accepted = db.scalars(
                select(ReviewFinding).where(
                    ReviewFinding.task_id == task.id,
                    ReviewFinding.decision == "accepted",
                )
            ).all()
            if not accepted:
                raise ValidationError("no accepted findings are available to adopt")
            existing = db.scalar(select(TaskAdoption).where(TaskAdoption.task_id == task.id))
            if existing is not None:
                raise ConflictError("task already has an immutable adoption")
            document = db.get(Document, task.article_document_id or snapshot.article_document_id)
            if document is None:
                raise NotFoundError("article document not found")
            if base_hash != snapshot.article_content_hash:
                raise StaleBaseHashError(
                    "base hash does not match the reviewed snapshot; refresh the review first"
                )
            if document.current_hash != base_hash:
                raise StaleBaseHashError(
                    "base hash no longer matches the current document; reload before adopting"
                )
            document_id = document.id
            filename = document.original_filename
            media_type = document.media_type
            title = document.title
            data_class = document.data_class
            accepted_ids = sorted(row.id for row in accepted)
            accepted_snapshot = [
                {
                    "id": row.id,
                    "severity": row.severity,
                    "category": row.category,
                    "explanation": row.explanation,
                    "suggestion": row.suggestion,
                }
                for row in accepted
            ]
            snapshot_id = snapshot.id
            assignee_id = task.assignee_user_id

        submission = self.documents.update_document(
            actor_user_id,
            document_id,
            base_hash=base_hash,
            filename=filename,
            media_type=media_type,
            text=new_text,
            title=title,
            data_class=data_class,
        )
        version_number = int(submission.version["version"])
        new_hash = str(submission.version["content_hash"])
        with self.store.session() as db:
            task = _task_row(db, task_id)
            existing = db.scalar(select(TaskAdoption).where(TaskAdoption.task_id == task.id))
            if existing is not None:
                raise ConflictError("task already has an immutable adoption")
            adoption = TaskAdoption(
                id=new_id(),
                task_id=task.id,
                document_id=document_id,
                base_hash=base_hash,
                new_version_id=str(submission.version["id"]),
                new_version_number=version_number,
                new_hash=new_hash,
                accepted_finding_ids=accepted_ids,
                actor_user_id=actor_user_id,
                assignee_user_id=assignee_id,
                note=(note or "").strip() or None,
                created_at=utcnow(),
            )
            db.add(adoption)
            db.flush()
            report_bits = [
                f"[{item['severity']}] {item['explanation']}"
                + (f" -> {item['suggestion']}" if item["suggestion"] else "")
                for item in accepted_snapshot
            ]
            memory_entry = MemoryEntry(
                id=new_id(),
                user_id=actor_user_id,
                project_id=task.project_id,
                dataset_id=task.dataset_id,
                kind="review_adoption",
                text=f"accepted task review {task.id} version {version_number}: "
                + " | ".join(report_bits),
                status="current",
                fact_key=f"task-review:{task.id}",
                origin="task_review_adoption",
                source_document_id=document_id,
                source_version=version_number,
                confirmed_by=actor_user_id,
                created_at=utcnow(),
                updated_at=utcnow(),
            )
            db.add(memory_entry)
            db.flush()
            db.add(
                TaskEvent(
                    task_id=task.id,
                    actor_user_id=actor_user_id,
                    action="review_adopted",
                    idempotency_key=f"adopt:{task.id}",
                    from_status=task.status,
                    to_status=task.status,
                    payload={
                        "accepted_count": len(accepted_ids),
                        "new_version": version_number,
                        "snapshot_id": snapshot_id,
                    },
                    result={
                        "adoption_id": adoption.id,
                        "document_id": document_id,
                    },
                    created_at=utcnow(),
                )
            )
            record_audit(
                db,
                actor_user_id=actor_user_id,
                action="review.adopted",
                target_type="task",
                target_id=task.id,
                detail={
                    "task_id": task.id,
                    "adoption_id": adoption.id,
                    "document_id": document_id,
                    "accepted_count": len(accepted_ids),
                    "new_version": version_number,
                    "snapshot_id": snapshot_id,
                },
            )
            return {
                "adoption": adoption_dict(adoption),
                "document": submission.document,
                "version": submission.version,
                "job": submission.job,
                "memory_entry_id": memory_entry.id,
                "accepted_finding_ids": accepted_ids,
                "original_version_preserved": True,
            }
