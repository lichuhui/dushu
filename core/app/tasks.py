"""Durable delegation, task state, messages, notifications, outbox and AI queue (Step 09).

Tasks, messages and notifications live in application metadata only. Every mutation is
authorized against the authenticated actor and current dataset ACL, versioned, idempotent
by actor-scoped key, and recorded as a metadata-only audit event.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session as OrmSession

from app.backup_maintenance import ensure_not_in_backup_maintenance
from app.delegation import parse_delegation
from app.errors import (
    DraftAmbiguousError,
    DuplicateTaskEventError,
    ForbiddenError,
    NotFoundError,
    StaleTaskVersionError,
    TaskAuthorizationError,
    TaskStateError,
    TaskTerminalError,
    ValidationError,
)
from app.models import (
    AiTaskQueue,
    Dataset,
    Document,
    NotificationOutbox,
    Project,
    Task,
    TaskDraft,
    TaskEvent,
    TaskMessage,
    TaskNotification,
    User,
    utcnow,
)
from app.permissions import PermissionService, canonical_uuid
from app.storage import MetadataStore, record_audit

TASK_STATUSES: tuple[str, ...] = (
    "queued",
    "in_progress",
    "waiting_material",
    "pending_review",
    "returned",
    "paused",
    "completed",
    "rejected",
    "canceled",
)
TERMINAL_STATUSES: frozenset[str] = frozenset({"completed", "rejected", "canceled"})
ACTIVE_WORKER_STATUSES: frozenset[str] = frozenset({"queued", "in_progress", "waiting_material"})
WORKER_ACTIONS: frozenset[str] = frozenset(
    {"start", "progress", "request_material", "supplement", "resume", "submit", "unpause"}
)
REVIEW_ACTIONS: frozenset[str] = frozenset({"review_accept", "review_return", "review_reject"})

# action -> (allowed source statuses, target status). Terminal states never appear as a
# source. `remind` is handled separately as a non-status mutation.
STATE_TRANSITIONS: dict[str, tuple[frozenset[str], str]] = {
    "start": (frozenset({"queued"}), "in_progress"),
    "request_material": (frozenset({"queued", "in_progress"}), "waiting_material"),
    "supplement": (frozenset({"waiting_material"}), "in_progress"),
    "resume": (frozenset({"returned"}), "in_progress"),
    "submit": (frozenset({"in_progress"}), "pending_review"),
    "review_accept": (frozenset({"pending_review"}), "completed"),
    "review_return": (frozenset({"pending_review"}), "returned"),
    "review_reject": (frozenset({"pending_review"}), "rejected"),
    "cancel": (
        frozenset(
            {"queued", "in_progress", "waiting_material", "pending_review", "returned", "paused"}
        ),
        "canceled",
    ),
    "pause": (frozenset({"queued", "in_progress", "waiting_material"}), "paused"),
    "unpause": (frozenset({"paused"}), "queued"),
    "progress": (frozenset({"in_progress"}), "in_progress"),
}


def can_transition(status: str, action: str) -> bool:
    """Pure state-machine predicate used by services and unit tests."""

    if status in TERMINAL_STATUSES:
        return False
    if action == "remind":
        return status in TASK_STATUSES and status not in TERMINAL_STATUSES
    rule = STATE_TRANSITIONS.get(action)
    if rule is None:
        return False
    return status in rule[0]


def target_status(status: str, action: str) -> str:
    if not can_transition(status, action):
        if status in TERMINAL_STATUSES:
            raise TaskTerminalError("terminal tasks cannot be reopened")
        raise TaskStateError(f"action '{action}' is not allowed from status '{status}'")
    if action == "remind":
        return status
    return STATE_TRANSITIONS[action][1]


def _iso(value: datetime | None) -> str | None:
    return None if value is None else value.isoformat()


def _normalize_checklist(
    existing: list[dict[str, Any]], patch: list[dict[str, Any]] | None
) -> list[dict[str, Any]]:
    if patch is None:
        return [dict(item) for item in existing]
    if not isinstance(patch, list) or len(patch) > 60:
        raise ValidationError("checklist must be a list of at most 60 items")
    normalized: list[dict[str, Any]] = []
    for index, item in enumerate(patch):
        if not isinstance(item, dict):
            raise ValidationError("checklist items must be objects")
        text = str(item.get("text") or "").strip()
        if not text:
            raise ValidationError("checklist item text is required")
        item_id = str(item.get("id") or f"item-{index + 1}")
        normalized.append({"id": item_id, "text": text[:300], "done": bool(item.get("done"))})
    return normalized


class TaskService:
    """Application service for delegation drafts, durable tasks, messages and delivery."""

    def __init__(self, store: MetadataStore) -> None:
        self.store = store
        self.permissions = PermissionService(store)

    # ---------------------------------------------------------------- helpers
    @staticmethod
    def _active_user(db: OrmSession, user_id: str, *, allow_ai: bool = False) -> User:
        if not isinstance(user_id, str) or not user_id.strip():
            raise TaskAuthorizationError("authenticated user context is required")
        user = db.get(User, user_id)
        if user is None or user.disabled:
            raise TaskAuthorizationError("active user context is required")
        if user.kind != "human" and not allow_ai:
            raise TaskAuthorizationError("a human session is required")
        return user

    @staticmethod
    def _effective_read(db: OrmSession, user: User, dataset_id: str | None) -> bool:
        if not dataset_id:
            return False
        dataset = db.get(Dataset, dataset_id)
        if dataset is None:
            return False
        return "read" in PermissionService._effective_permissions(db, user, dataset)

    @staticmethod
    def _project_owner(db: OrmSession, project_id: str, user: User) -> bool:
        project = db.get(Project, project_id)
        if project is None:
            return False
        return user.is_owner or project.owner_user_id == user.id

    def _can_access_project(self, db: OrmSession, user: User, project: Project) -> bool:
        if user.is_owner or project.owner_user_id == user.id:
            return True
        datasets = db.scalars(select(Dataset).where(Dataset.project_id == project.id)).all()
        return any(
            "read" in PermissionService._effective_permissions(db, user, dataset)
            for dataset in datasets
        )

    def _is_owner_or_creator(self, db: OrmSession, user: User, task: Task) -> bool:
        return (
            user.is_owner
            or task.creator_user_id == user.id
            or self._project_owner(db, task.project_id, user)
        )

    def _scope_dataset_id(self, task: Task) -> str:
        return task.task_input_dataset_id or task.dataset_id

    def _ensure_view(self, db: OrmSession, user: User, task: Task) -> None:
        if self._is_owner_or_creator(db, user, task):
            return
        if user.id in {task.assignee_user_id, task.on_behalf_of_user_id}:
            if not self._effective_read(db, user, self._scope_dataset_id(task)):
                raise TaskAuthorizationError(
                    "dataset access is no longer granted; the task is not readable"
                )
            return
        raise ForbiddenError("actor is not a participant of this task")

    def _raw_task(self, db: OrmSession, task_id: str) -> Task:
        task = db.get(Task, canonical_uuid(task_id, field="task id"))
        if task is None:
            raise NotFoundError("task not found")
        return task

    def _user_brief(self, db: OrmSession, user_id: str | None) -> dict[str, Any] | None:
        if not user_id:
            return None
        user = db.get(User, user_id)
        if user is None:
            return {"id": user_id, "display_name": "unknown", "email": "", "kind": "unknown"}
        return {
            "id": user.id,
            "display_name": user.display_name,
            "email": user.email,
            "kind": user.kind,
        }

    def _task_dict(self, db: OrmSession, task: Task, now: datetime | None = None) -> dict[str, Any]:
        moment = now or utcnow()
        overdue = bool(
            task.deadline_at is not None
            and task.deadline_at < moment
            and task.status not in TERMINAL_STATUSES
        )
        dataset = db.get(Dataset, task.dataset_id) if task.dataset_id else None
        project = db.get(Project, task.project_id) if task.project_id else None
        return {
            "id": task.id,
            "project_id": task.project_id,
            "project_name": project.name if project is not None else None,
            "dataset_id": task.dataset_id,
            "dataset_name": dataset.display_name if dataset is not None else None,
            "task_input_dataset_id": task.task_input_dataset_id,
            "title": task.title,
            "task_type": task.task_type,
            "article_document_id": task.article_document_id,
            "creator_user_id": task.creator_user_id,
            "creator": self._user_brief(db, task.creator_user_id),
            "assignee_user_id": task.assignee_user_id,
            "assignee": self._user_brief(db, task.assignee_user_id),
            "on_behalf_of_user_id": task.on_behalf_of_user_id,
            "on_behalf_of": self._user_brief(db, task.on_behalf_of_user_id),
            "constraints": list(task.constraints or []),
            "checklist": [dict(item) for item in (task.checklist or [])],
            "deadline_at": _iso(task.deadline_at),
            "overdue": overdue,
            "result_destination": task.result_destination,
            "result_dataset_id": task.result_dataset_id,
            "network_permission": bool(task.network_permission),
            "original_edit_permission": bool(task.original_edit_permission),
            "snapshot_required": bool(task.snapshot_required),
            "status": task.status,
            "version": task.version,
            "paused_reason": task.paused_reason,
            "submitted_at": _iso(task.submitted_at),
            "reviewed_by": task.reviewed_by,
            "reviewed_at": _iso(task.reviewed_at),
            "review_decision": task.review_decision,
            "review_note": task.review_note,
            "result_summary": task.result_summary,
            "completed_at": _iso(task.completed_at),
            "canceled_at": _iso(task.canceled_at),
            "created_at": _iso(task.created_at),
            "updated_at": _iso(task.updated_at),
        }

    def _draft_dict(self, draft: TaskDraft) -> dict[str, Any]:
        return {
            "id": draft.id,
            "project_id": draft.project_id,
            "status": draft.status,
            "parsed": dict(draft.parsed or {}),
            "ambiguities": list(draft.ambiguities or []),
            "needs_clarification": draft.status == "needs_clarification" or bool(draft.ambiguities),
            "task_created": draft.task_id is not None,
            "task_id": draft.task_id,
            "requires_confirmation": draft.status == "ready",
            "explicit_authorization_required": True,
            "created_at": _iso(draft.created_at),
        }

    def _message_dict(self, message: TaskMessage) -> dict[str, Any]:
        return {
            "id": message.id,
            "task_id": message.task_id,
            "sender_user_id": message.sender_user_id,
            "kind": message.kind,
            "content": message.content,
            "attachments": list(message.attachments or []),
            "idempotency_key": message.idempotency_key,
            "created_at": _iso(message.created_at),
        }

    @staticmethod
    def _lookup_event(db: OrmSession, actor_user_id: str, key: str) -> TaskEvent | None:
        return db.scalar(
            select(TaskEvent).where(
                TaskEvent.actor_user_id == actor_user_id,
                TaskEvent.idempotency_key == key,
            )
        )

    @staticmethod
    def _event_replay(
        event: TaskEvent, *, task_id: str | None = None, action: str | None = None
    ) -> dict[str, Any]:
        if task_id is not None and event.task_id != task_id:
            raise DuplicateTaskEventError("idempotency key was already used for another task")
        if action is not None and event.action != action:
            raise DuplicateTaskEventError("idempotency key was already used for another action")
        result = dict(event.result or {})
        result["idempotent_replay"] = True
        return result

    # ----------------------------------------------------------- drafts/parse
    def create_draft(
        self,
        actor_user_id: str,
        *,
        project_id: str,
        text: str,
        idempotency_key: str,
        now: datetime | None = None,
    ) -> dict[str, Any]:
        ensure_not_in_backup_maintenance(self.store.data_dir, operation="任务")
        key = (idempotency_key or "").strip()
        if not key or len(key) > 120:
            raise ValidationError("idempotency_key is required and must be at most 120 characters")
        clean_text = (text or "").strip()
        if not clean_text:
            raise ValidationError("task request text is required")
        if len(clean_text) > 8000:
            raise ValidationError("task request text is too long")
        moment = now or utcnow()
        with self.store.session() as db:
            actor = self._active_user(db, actor_user_id)
            existing = db.scalar(
                select(TaskDraft).where(
                    TaskDraft.actor_user_id == actor.id,
                    TaskDraft.idempotency_key == key,
                )
            )
            if existing is not None:
                payload = self._draft_dict(existing)
                payload["idempotent_replay"] = True
                return payload
            project = db.get(Project, canonical_uuid(project_id, field="project id"))
            if project is None:
                raise NotFoundError("project not found")
            if not self._can_access_project(db, actor, project):
                raise ForbiddenError("project is not accessible")
            members: list[dict[str, Any]] = []
            for user in db.scalars(select(User).order_by(User.created_at, User.id)).all():
                if user.disabled:
                    continue
                if user.kind == "human":
                    members.append(
                        {
                            "id": user.id,
                            "display_name": user.display_name,
                            "email": user.email,
                            "kind": "human",
                        }
                    )
                elif user.kind == "ai" and user.parent_user_id:
                    members.append(
                        {
                            "id": user.id,
                            "display_name": user.display_name,
                            "email": user.email,
                            "kind": "ai",
                            "parent_user_id": user.parent_user_id,
                        }
                    )
            project_datasets = list(
                db.scalars(
                    select(Dataset)
                    .where(Dataset.project_id == project.id)
                    .order_by(Dataset.created_at, Dataset.id)
                ).all()
            )
            readable = [
                dataset
                for dataset in project_datasets
                if not dataset.is_ephemeral
                and "read" in PermissionService._effective_permissions(db, actor, dataset)
            ]
            dataset_briefs = [
                {
                    "id": dataset.id,
                    "display_name": dataset.display_name,
                    "is_inbox": dataset.is_inbox,
                    "owner_user_id": dataset.owner_user_id,
                }
                for dataset in readable
            ]
            documents: list[dict[str, Any]] = []
            readable_ids = [dataset.id for dataset in readable if not dataset.is_inbox]
            if readable_ids:
                documents = [
                    {"id": document.id, "title": document.title, "dataset_id": document.dataset_id}
                    for document in db.scalars(
                        select(Document)
                        .where(Document.dataset_id.in_(readable_ids))
                        .order_by(Document.created_at, Document.id)
                    ).all()
                ]
            parsed_result = parse_delegation(
                clean_text,
                members=members,
                documents=documents,
                datasets=dataset_briefs,
                now=moment,
                preferred_inbox_owner_id=actor.id,
            )
            parsed = dict(parsed_result["parsed"])
            ambiguities = list(parsed_result["ambiguities"])
            # Assignees never review their own submissions. If a draft resolves the assignee
            # to the requester, ask for another member before a task can be confirmed.
            if parsed.get("assignee_user_id") == actor.id:
                ambiguities.append(
                    {
                        "field": "assignee",
                        "reason": "self_assignee",
                        "candidates": [
                            {"id": str(item["id"]), "name": str(item.get("display_name") or "")}
                            for item in members
                            if item["id"] != actor.id
                        ],
                        "question": (
                            "不能把任务分派给自己。执行者不能复核自己的提交。"
                            "请 @ 另一位成员作为执行者。"
                        ),
                    }
                )
                parsed["assignee_user_id"] = None
                parsed["assignee_display_name"] = None
            if parsed.get("article_document_id"):
                article = next(
                    (doc for doc in documents if doc["id"] == parsed["article_document_id"]), None
                )
                if article is not None:
                    parsed["dataset_id"] = article["dataset_id"]
            elif parsed.get("result_dataset_id"):
                parsed["dataset_id"] = parsed["result_dataset_id"]
            else:
                candidates = [dataset for dataset in readable if not dataset.is_inbox]
                if len(candidates) == 1:
                    parsed["dataset_id"] = candidates[0].id
                elif len(candidates) > 1:
                    ambiguities.append(
                        {
                            "field": "dataset",
                            "reason": "multiple_datasets",
                            "candidates": [
                                {"id": dataset.id, "name": dataset.display_name}
                                for dataset in candidates
                            ],
                            "question": "请为该任务选择所属项目的数据集范围。",
                        }
                    )
            status = "needs_clarification" if ambiguities else "ready"
            draft = TaskDraft(
                actor_user_id=actor.id,
                project_id=project.id,
                text=clean_text,
                idempotency_key=key,
                parsed=parsed,
                ambiguities=ambiguities,
                status=status,
                created_at=moment,
            )
            db.add(draft)
            db.flush()
            record_audit(
                db,
                actor_user_id=actor.id,
                action="task.draft_created",
                target_type="task_draft",
                target_id=draft.id,
                detail={
                    "task_type": str(parsed.get("task_type") or "general"),
                    "task_status": status,
                    "ambiguous_fields": [str(item.get("field")) for item in ambiguities],
                },
            )
            payload = self._draft_dict(draft)
            payload["idempotent_replay"] = False
            return payload

    def get_draft(self, actor_user_id: str, draft_id: str) -> dict[str, Any]:
        with self.store.session() as db:
            actor = self._active_user(db, actor_user_id)
            draft = db.get(TaskDraft, canonical_uuid(draft_id, field="draft id"))
            if draft is None or draft.actor_user_id != actor.id:
                raise NotFoundError("task draft not found")
            return self._draft_dict(draft)

    def list_drafts(
        self, actor_user_id: str, project_id: str | None = None
    ) -> list[dict[str, Any]]:
        with self.store.session() as db:
            actor = self._active_user(db, actor_user_id)
            query = select(TaskDraft).where(TaskDraft.actor_user_id == actor.id)
            if project_id:
                query = query.where(
                    TaskDraft.project_id == canonical_uuid(project_id, field="project id")
                )
            drafts = db.scalars(query.order_by(TaskDraft.created_at.desc())).all()
            return [self._draft_dict(draft) for draft in drafts]

    def discard_draft(self, actor_user_id: str, draft_id: str) -> dict[str, Any]:
        with self.store.session() as db:
            actor = self._active_user(db, actor_user_id)
            draft = db.get(TaskDraft, canonical_uuid(draft_id, field="draft id"))
            if draft is None or draft.actor_user_id != actor.id:
                raise NotFoundError("task draft not found")
            if draft.task_id:
                raise TaskStateError("confirmed draft cannot be discarded")
            draft.status = "discarded"
            return self._draft_dict(draft)

    def confirm_draft(
        self,
        actor_user_id: str,
        draft_id: str,
        *,
        idempotency_key: str,
        explicit_authorized: bool,
        now: datetime | None = None,
    ) -> dict[str, Any]:
        ensure_not_in_backup_maintenance(self.store.data_dir, operation="任务")
        if not explicit_authorized:
            raise TaskAuthorizationError(
                "explicit authorization is required before creating a task"
            )
        key = (idempotency_key or "").strip()
        if not key or len(key) > 120:
            raise ValidationError("idempotency_key is required and must be at most 120 characters")
        moment = now or utcnow()
        with self.store.session() as db:
            actor = self._active_user(db, actor_user_id)
            replay = self._lookup_event(db, actor.id, key)
            if replay is not None:
                return self._event_replay(replay, action="confirm")
            draft = db.get(TaskDraft, canonical_uuid(draft_id, field="draft id"))
            if draft is None or draft.actor_user_id != actor.id:
                raise NotFoundError("task draft not found")
            if draft.task_id:
                task = db.get(Task, draft.task_id)
                if task is None:
                    raise NotFoundError("confirmed task not found")
                return {
                    "task": self._task_dict(db, task, moment),
                    "draft": self._draft_dict(draft),
                    "idempotent_replay": True,
                    "snapshot_deferred_to_step10": bool(task.snapshot_required),
                    "explicitly_authorized": True,
                }
            if draft.status == "discarded":
                raise TaskStateError("discarded draft cannot be confirmed")
            if draft.status == "needs_clarification" or draft.ambiguities:
                raise DraftAmbiguousError(
                    "draft has unresolved ambiguities; clarify before creating a task"
                )
            parsed = dict(draft.parsed or {})
            dataset_id = parsed.get("dataset_id")
            if not dataset_id:
                raise ValidationError("task draft has no dataset scope")
            dataset = db.get(Dataset, str(dataset_id))
            if dataset is None:
                raise NotFoundError("dataset not found")
            if "read" not in PermissionService._effective_permissions(db, actor, dataset):
                raise ForbiddenError("actor lacks read permission on the task dataset")
            assignee = db.get(User, str(parsed.get("assignee_user_id") or ""))
            if assignee is None or assignee.disabled:
                raise ValidationError("assignee is missing or disabled")
            if assignee.kind not in {"human", "ai"}:
                raise ValidationError("assignee kind is not supported")
            if assignee.id != actor.id and "share" not in PermissionService._effective_permissions(
                db, actor, dataset
            ):
                raise TaskAuthorizationError(
                    "assigning another member requires share permission on the task dataset"
                )
            on_behalf: str | None = None
            if assignee.kind == "ai":
                if not assignee.parent_user_id:
                    raise ValidationError("AI assignee has no on_behalf_of identity")
                parent = db.get(User, assignee.parent_user_id)
                if parent is None or parent.disabled or parent.kind != "human":
                    raise ForbiddenError("AI on_behalf_of human is not active")
                on_behalf = parent.id
                snapshot_required = not self._effective_read(db, assignee, dataset.id)
            else:
                snapshot_required = not self._effective_read(db, assignee, dataset.id)
            deadline_at = parsed.get("deadline_at")
            checklist = _normalize_checklist([], parsed.get("checklist") or [])
            task = Task(
                project_id=draft.project_id,
                dataset_id=dataset.id,
                creator_user_id=actor.id,
                assignee_user_id=assignee.id,
                on_behalf_of_user_id=on_behalf,
                origin_draft_id=draft.id,
                title=str(parsed.get("title") or "delegated task")[:300],
                task_type=str(parsed.get("task_type") or "general"),
                article_document_id=parsed.get("article_document_id"),
                constraints=[str(item) for item in (parsed.get("constraints") or [])],
                checklist=checklist,
                deadline_at=datetime.fromisoformat(deadline_at) if deadline_at else None,
                result_destination=parsed.get("result_destination"),
                result_dataset_id=parsed.get("result_dataset_id"),
                network_permission=bool(parsed.get("network_permission")),
                original_edit_permission=bool(parsed.get("original_edit_permission")),
                snapshot_required=snapshot_required,
                status="queued",
                version=1,
                created_at=moment,
                updated_at=moment,
            )
            db.add(task)
            db.flush()
            if assignee.kind == "ai":
                db.add(
                    AiTaskQueue(
                        task_id=task.id,
                        ai_user_id=assignee.id,
                        on_behalf_of_user_id=on_behalf,
                        status="queued",
                        created_at=moment,
                        updated_at=moment,
                    )
                )
            event = TaskEvent(
                task_id=task.id,
                actor_user_id=actor.id,
                action="confirm",
                idempotency_key=key,
                from_status="draft",
                to_status="queued",
                payload={
                    "assignee_kind": assignee.kind,
                    "snapshot_required": snapshot_required,
                    "explicitly_authorized": True,
                },
                result={},
                created_at=moment,
            )
            db.add(event)
            db.flush()
            draft.status = "confirmed"
            draft.task_id = task.id
            self.enqueue_outbox(
                db,
                user_id=assignee.id,
                task_id=task.id,
                kind="task_assigned",
                dedup_key=f"task:{task.id}:assigned",
                now=moment,
            )
            self.deliver_outbox(db, moment)
            record_audit(
                db,
                actor_user_id=actor.id,
                action="task.confirmed",
                target_type="task",
                target_id=task.id,
                detail={
                    "task_id": task.id,
                    "task_status": task.status,
                    "task_type": task.task_type,
                    "event_id": event.id,
                },
            )
            result = {
                "task": self._task_dict(db, task, moment),
                "draft": self._draft_dict(draft),
                "event_id": event.id,
                "action": "confirm",
                "explicitly_authorized": True,
                "snapshot_deferred_to_step10": snapshot_required,
                "snapshot_interface": "TaskService.prepare_task_input_dataset",
                "idempotent_replay": False,
            }
            event.result = result
            return result

    # ---------------------------------------------------------------- reading
    def list_tasks(
        self, actor_user_id: str, *, scope: str = "all", status: str | None = None
    ) -> list[dict[str, Any]]:
        if status is not None and status not in TASK_STATUSES:
            raise ValidationError(f"unknown task status: {status}")
        if scope not in {"all", "inbox", "created", "review", "ai_queue"}:
            raise ValidationError(f"unknown task scope: {scope}")
        moment = utcnow()
        with self.store.session() as db:
            actor = self._active_user(db, actor_user_id)
            tasks = db.scalars(select(Task).order_by(Task.updated_at.desc(), Task.id)).all()
            visible: list[dict[str, Any]] = []
            for task in tasks:
                if status is not None and task.status != status:
                    continue
                owner_or_creator = self._is_owner_or_creator(db, actor, task)
                if not owner_or_creator:
                    if actor.id not in {task.assignee_user_id, task.on_behalf_of_user_id}:
                        continue
                    if not self._effective_read(db, actor, self._scope_dataset_id(task)):
                        continue
                if scope == "inbox" and actor.id != task.assignee_user_id:
                    continue
                if scope == "created" and task.creator_user_id != actor.id:
                    continue
                if scope == "review" and not (
                    task.status == "pending_review"
                    and owner_or_creator
                    and actor.id != task.assignee_user_id
                ):
                    continue
                if scope == "ai_queue":
                    if task.assignee_user_id != actor.id and task.on_behalf_of_user_id != actor.id:
                        continue
                    if not owner_or_creator and actor.id != task.on_behalf_of_user_id:
                        continue
                visible.append(self._task_dict(db, task, moment))
            return visible

    def get_task(self, actor_user_id: str, task_id: str) -> dict[str, Any]:
        moment = utcnow()
        with self.store.session() as db:
            actor = self._active_user(db, actor_user_id)
            task = self._raw_task(db, task_id)
            self._ensure_view(db, actor, task)
            payload = self._task_dict(db, task, moment)
            messages = db.scalars(
                select(TaskMessage)
                .where(TaskMessage.task_id == task.id)
                .order_by(TaskMessage.created_at, TaskMessage.id)
            ).all()
            payload["messages"] = [self._message_dict(message) for message in messages]
            return payload

    def get_messages(self, actor_user_id: str, task_id: str) -> list[dict[str, Any]]:
        with self.store.session() as db:
            actor = self._active_user(db, actor_user_id)
            task = self._raw_task(db, task_id)
            self._ensure_view(db, actor, task)
            messages = db.scalars(
                select(TaskMessage)
                .where(TaskMessage.task_id == task.id)
                .order_by(TaskMessage.created_at, TaskMessage.id)
            ).all()
            return [self._message_dict(message) for message in messages]

    # --------------------------------------------------------------- messages
    def post_message(
        self,
        actor_user_id: str,
        task_id: str,
        *,
        content: str,
        idempotency_key: str,
        kind: str = "message",
        attachments: list[str] | None = None,
        now: datetime | None = None,
    ) -> dict[str, Any]:
        ensure_not_in_backup_maintenance(self.store.data_dir, operation="消息")
        if kind not in {"message", "material_request", "supplement", "progress", "submission"}:
            raise ValidationError("unsupported task message kind")
        clean = (content or "").strip()
        if not clean or len(clean) > 8000:
            raise ValidationError("message content is required and must be at most 8000 characters")
        key = (idempotency_key or "").strip()
        if not key or len(key) > 120:
            raise ValidationError("idempotency_key is required and must be at most 120 characters")
        moment = now or utcnow()
        with self.store.session() as db:
            actor = self._active_user(db, actor_user_id)
            task = self._raw_task(db, task_id)
            existing = db.scalar(
                select(TaskMessage).where(
                    TaskMessage.task_id == task.id,
                    TaskMessage.sender_user_id == actor.id,
                    TaskMessage.idempotency_key == key,
                )
            )
            if existing is not None:
                return {
                    "message": self._message_dict(existing),
                    "task_id": task.id,
                    "idempotent_replay": True,
                }
            self._ensure_view(db, actor, task)
            if task.status in TERMINAL_STATUSES:
                raise TaskTerminalError("terminal task threads are read-only")
            message = TaskMessage(
                task_id=task.id,
                sender_user_id=actor.id,
                kind=kind,
                content=clean,
                attachments=[str(item) for item in (attachments or [])],
                idempotency_key=key,
                created_at=moment,
            )
            db.add(message)
            db.flush()
            self._notify_participants(
                db,
                task,
                actor.id,
                kind="task_message",
                dedup_prefix=f"task:{task.id}:message:{message.id}",
                now=moment,
            )
            self.deliver_outbox(db, moment)
            record_audit(
                db,
                actor_user_id=actor.id,
                action="task.message",
                target_type="task",
                target_id=task.id,
                detail={"task_id": task.id, "task_status": task.status, "notification_kind": kind},
            )
            return {
                "message": self._message_dict(message),
                "task_id": task.id,
                "idempotent_replay": False,
            }

    def _notify_participants(
        self,
        db: OrmSession,
        task: Task,
        sender_id: str,
        *,
        kind: str,
        dedup_prefix: str,
        now: datetime,
    ) -> None:
        recipients: list[str] = []
        for candidate in (task.assignee_user_id, task.creator_user_id, task.on_behalf_of_user_id):
            if candidate and candidate != sender_id and candidate not in recipients:
                recipients.append(candidate)
        for recipient in recipients:
            self.enqueue_outbox(
                db,
                user_id=recipient,
                task_id=task.id,
                kind=kind,
                dedup_key=f"{dedup_prefix}:{recipient}",
                now=now,
            )

    # ---------------------------------------------------------------- actions
    def perform_action(
        self,
        actor_user_id: str,
        task_id: str,
        *,
        action: str,
        idempotency_key: str,
        expected_version: int | None = None,
        note: str | None = None,
        checklist: list[dict[str, Any]] | None = None,
        result_summary: str | None = None,
        now: datetime | None = None,
    ) -> dict[str, Any]:
        ensure_not_in_backup_maintenance(self.store.data_dir, operation="任务操作")
        key = (idempotency_key or "").strip()
        if not key or len(key) > 120:
            raise ValidationError("idempotency_key is required and must be at most 120 characters")
        moment = now or utcnow()
        with self.store.session() as db:
            actor = self._active_user(db, actor_user_id)
            task = self._raw_task(db, task_id)
            replay = self._lookup_event(db, actor.id, key)
            if replay is not None:
                return self._event_replay(replay, task_id=task.id, action=action)
            self._ensure_view(db, actor, task)
            if expected_version is not None and expected_version != task.version:
                raise StaleTaskVersionError(
                    f"task version changed: expected {expected_version}, current {task.version}"
                )
            self._authorize_action(db, actor, task, action)
            from_status = task.status
            to_status = target_status(from_status, action)
            task.status = to_status
            task.updated_at = moment
            task.version += 1

            if action == "start":
                if task.on_behalf_of_user_id:
                    queue = db.scalar(select(AiTaskQueue).where(AiTaskQueue.task_id == task.id))
                    if queue is not None:
                        queue.status = "claimed"
                        queue.claimed_at = moment
                        queue.updated_at = moment
            elif action == "request_material":
                if note and note.strip():
                    db.add(
                        TaskMessage(
                            task_id=task.id,
                            sender_user_id=actor.id,
                            kind="material_request",
                            content=note.strip(),
                            attachments=[],
                            idempotency_key=f"action:{key}",
                            created_at=moment,
                        )
                    )
            elif action == "supplement":
                if not (note and note.strip()):
                    raise ValidationError("supplement content is required")
                db.add(
                    TaskMessage(
                        task_id=task.id,
                        sender_user_id=actor.id,
                        kind="supplement",
                        content=note.strip(),
                        attachments=[],
                        idempotency_key=f"action:{key}",
                        created_at=moment,
                    )
                )
            elif action == "progress":
                task.checklist = _normalize_checklist(task.checklist or [], checklist)
                if note and note.strip():
                    db.add(
                        TaskMessage(
                            task_id=task.id,
                            sender_user_id=actor.id,
                            kind="progress",
                            content=note.strip(),
                            attachments=[],
                            idempotency_key=f"action:{key}",
                            created_at=moment,
                        )
                    )
            elif action == "submit":
                summary = (result_summary or note or "").strip()
                if not summary:
                    raise ValidationError("result summary is required when submitting for review")
                task.result_summary = summary
                task.submitted_at = moment
                db.add(
                    TaskMessage(
                        task_id=task.id,
                        sender_user_id=actor.id,
                        kind="submission",
                        content=summary,
                        attachments=[],
                        idempotency_key=f"action:{key}",
                        created_at=moment,
                    )
                )
            elif action in REVIEW_ACTIONS:
                decision = {
                    "review_accept": "accepted",
                    "review_return": "returned",
                    "review_reject": "rejected",
                }[action]
                if action == "review_return" and not (note and note.strip()):
                    raise ValidationError("return note is required")
                if action == "review_accept":
                    from app.review import ensure_review_closure

                    ensure_review_closure(db, task.id)
                task.reviewed_by = actor.id
                task.reviewed_at = moment
                task.review_decision = decision
                task.review_note = note.strip() if note and note.strip() else None
                if action == "review_accept":
                    task.completed_at = moment
                elif action == "review_return":
                    task.returned_at = moment
                    task.returned_notified_at = None
            elif action == "cancel":
                task.canceled_at = moment
                queue = db.scalar(select(AiTaskQueue).where(AiTaskQueue.task_id == task.id))
                if queue is not None:
                    queue.status = "canceled"
                    queue.updated_at = moment
            elif action == "pause":
                task.paused_reason = (note or "manual").strip()[:120]
                queue = db.scalar(select(AiTaskQueue).where(AiTaskQueue.task_id == task.id))
                if queue is not None:
                    queue.status = "paused"
                    queue.updated_at = moment
            elif action == "unpause":
                assignee = db.get(User, task.assignee_user_id)
                if assignee is None or assignee.disabled:
                    raise ForbiddenError("assignee is disabled; task cannot resume")
                if not self._effective_read(db, assignee, self._scope_dataset_id(task)):
                    raise ForbiddenError("assignee still lacks dataset read permission")
                task.paused_reason = None
                queue = db.scalar(select(AiTaskQueue).where(AiTaskQueue.task_id == task.id))
                if queue is not None:
                    queue.status = "queued"
                    queue.updated_at = moment
            elif action == "remind":
                pass
            db.flush()
            if task.status in TERMINAL_STATUSES:
                from app.review import close_task_snapshot

                close_task_snapshot(db, self.store, task, actor.id, moment)

            event = TaskEvent(
                task_id=task.id,
                actor_user_id=actor.id,
                action=action,
                idempotency_key=key,
                from_status=from_status,
                to_status=task.status,
                payload={
                    "expected_version": expected_version,
                    "has_note": bool(note and note.strip()),
                    "checklist_updated": checklist is not None,
                },
                result={},
                created_at=moment,
            )
            db.add(event)
            db.flush()

            notification_kind: str | None = None
            dedup_key: str | None = None
            target_user: str | None = None
            if action == "request_material":
                notification_kind, target_user = "task_message", task.assignee_user_id
                dedup_key = f"task:{task.id}:material:{event.id}:{target_user}"
            elif action == "supplement":
                notification_kind, target_user = "task_message", task.creator_user_id
                dedup_key = f"task:{task.id}:supplement:{event.id}:{target_user}"
            elif action == "progress":
                notification_kind, target_user = "task_message", task.creator_user_id
                dedup_key = f"task:{task.id}:progress:{event.id}:{target_user}"
            elif action == "submit":
                notification_kind, target_user = "task_submitted", task.creator_user_id
                dedup_key = f"task:{task.id}:submitted:{event.id}:{target_user}"
            elif action == "review_accept":
                notification_kind, target_user = "task_completed", task.assignee_user_id
                dedup_key = f"task:{task.id}:completed:{event.id}:{target_user}"
            elif action == "review_return":
                notification_kind, target_user = "task_returned", task.assignee_user_id
                dedup_key = f"task:{task.id}:returned:{event.id}:{target_user}"
            elif action == "review_reject":
                notification_kind, target_user = "task_rejected", task.assignee_user_id
                dedup_key = f"task:{task.id}:rejected:{event.id}:{target_user}"
            elif action == "cancel":
                recipient = (
                    task.assignee_user_id
                    if actor.id != task.assignee_user_id
                    else task.creator_user_id
                )
                notification_kind, target_user = "task_canceled", recipient
                dedup_key = f"task:{task.id}:canceled:{event.id}:{target_user}"
            elif action == "pause":
                notification_kind, target_user = "task_paused", task.assignee_user_id
                dedup_key = f"task:{task.id}:paused:{event.id}:{target_user}"
            elif action == "unpause":
                notification_kind, target_user = "task_unpaused", task.assignee_user_id
                dedup_key = f"task:{task.id}:unpaused:{event.id}:{target_user}"
            elif action == "remind":
                notification_kind, target_user = "task_reminder", task.assignee_user_id
                dedup_key = f"task:{task.id}:remind:{event.id}:{target_user}"
            if notification_kind and target_user:
                self.enqueue_outbox(
                    db,
                    user_id=target_user,
                    task_id=task.id,
                    kind=notification_kind,
                    dedup_key=str(dedup_key),
                    now=moment,
                )
            self.deliver_outbox(db, moment)
            record_audit(
                db,
                actor_user_id=actor.id,
                action="task.action",
                target_type="task",
                target_id=task.id,
                detail={
                    "task_id": task.id,
                    "task_status": task.status,
                    "task_action": action,
                    "event_id": event.id,
                    "task_type": task.task_type,
                },
            )
            result = {
                "task": self._task_dict(db, task, moment),
                "event_id": event.id,
                "action": action,
                "idempotent_replay": False,
            }
            event.result = result
            return result

    def _authorize_action(self, db: OrmSession, actor: User, task: Task, action: str) -> None:
        if task.status in TERMINAL_STATUSES:
            raise TaskTerminalError("terminal tasks cannot be reopened or modified")
        is_owner_creator = self._is_owner_or_creator(db, actor, task)
        is_assignee_actor = actor.id == task.assignee_user_id or (
            task.on_behalf_of_user_id == actor.id
        )
        if action in {"start", "progress", "resume", "submit"}:
            if not is_assignee_actor:
                raise TaskAuthorizationError("only the assignee may perform this task action")
            if not self._effective_read(db, actor, self._scope_dataset_id(task)):
                raise TaskAuthorizationError("assignee lacks current dataset read permission")
            return
        if action in {"request_material", "supplement"}:
            if not (is_owner_creator or is_assignee_actor):
                raise TaskAuthorizationError("only the creator or assignee may handle materials")
            return
        if action in REVIEW_ACTIONS:
            if not is_owner_creator:
                raise TaskAuthorizationError("only the creator or workspace owner may review")
            if actor.id == task.assignee_user_id:
                raise TaskAuthorizationError("assignees cannot review their own submission")
            return
        if action in {"cancel", "remind", "pause"}:
            if not is_owner_creator:
                raise TaskAuthorizationError(
                    "only the creator or workspace owner may do this action"
                )
            return
        if action == "unpause":
            if not (actor.is_owner or self._project_owner(db, task.project_id, actor)):
                raise TaskAuthorizationError("only the workspace owner may resume a paused task")
            return
        raise TaskStateError(f"unknown task action: {action}")

    def prepare_task_input_dataset(
        self,
        task_id: str,
        actor_user_id: str | None = None,
        *,
        reference_document_ids: list[str] | None = None,
        retention_policy: str = "delete_payload_on_close",
        now: datetime | None = None,
    ) -> dict[str, Any]:
        """Create or replay the isolated immutable task-input snapshot."""

        from app.review import SnapshotService

        return SnapshotService(self.store).prepare_task_input_dataset(
            task_id,
            actor_user_id,
            reference_document_ids=reference_document_ids,
            retention_policy=retention_policy,
            now=now,
        )

    def resolve_command(
        self,
        actor_user_id: str,
        task_id: str,
        *,
        command: str,
        idempotency_key: str,
        result_summary: str | None = None,
        note: str | None = None,
        now: datetime | None = None,
    ) -> dict[str, Any]:
        clean = (command or "").strip().lower()
        if clean in {"progress?", "progress", "\u67e5\u770b\u8fdb\u5ea6", "\u8fdb\u5ea6"}:
            with self.store.session() as db:
                actor = self._active_user(db, actor_user_id)
                task = self._raw_task(db, task_id)
                self._ensure_view(db, actor, task)
                payload = self._task_dict(db, task, now or utcnow())
                return {
                    "command": clean,
                    "resolved_action": "read",
                    "task": payload,
                    "progress": {
                        "status": task.status,
                        "checklist": [dict(item) for item in (task.checklist or [])],
                        "overdue": payload["overdue"],
                    },
                    "created_event": False,
                    "idempotent_replay": False,
                }
        if clean in {"remind", "\u63d0\u9192", "\u63d0\u9192\u4e00\u4e0b", "\u50ac\u4e00\u4e0b"}:
            result = self.perform_action(
                actor_user_id,
                task_id,
                action="remind",
                idempotency_key=idempotency_key,
                note=note,
                now=now,
            )
            result["command"] = clean
            result["resolved_action"] = "remind"
            result["created_event"] = True
            return result
        if clean in {
            "send result",
            "send_result",
            "\u53d1\u9001\u7ed3\u679c",
            "\u63d0\u4ea4\u7ed3\u679c",
        }:
            with self.store.session() as db:
                actor = self._active_user(db, actor_user_id)
                task = self._raw_task(db, task_id)
                existing = self._lookup_event(db, actor.id, idempotency_key)
                if existing is not None:
                    result = self._event_replay(existing, task_id=task.id)
                    result["command"] = clean
                    result["resolved_action"] = "submit"
                    result["created_event"] = False
                    return result
                self._ensure_view(db, actor, task)
                if task.status in {"pending_review", "completed"}:
                    return {
                        "command": clean,
                        "resolved_action": "submit",
                        "task": self._task_dict(db, task, now or utcnow()),
                        "already_submitted": True,
                        "created_event": False,
                        "idempotent_replay": True,
                    }
            result = self.perform_action(
                actor_user_id,
                task_id,
                action="submit",
                idempotency_key=idempotency_key,
                note=note,
                result_summary=result_summary,
                now=now,
            )
            result["command"] = clean
            result["resolved_action"] = "submit"
            result["created_event"] = True
            return result
        raise ValidationError(f"unsupported task command: {command}")

    # -------------------------------------------------------------- AI queue
    def _check_ai_worker(self, db: OrmSession, actor: User, ai: User) -> None:
        if ai.kind != "ai" or ai.disabled or not ai.parent_user_id:
            raise TaskAuthorizationError("AI worker identity is not active")
        if not (actor.id == ai.parent_user_id or actor.is_owner):
            raise TaskAuthorizationError("actor is not allowed to run this AI identity")

    def _pause_row(
        self,
        db: OrmSession,
        task: Task,
        *,
        actor_user_id: str,
        reason: str,
        moment: datetime,
    ) -> bool:
        if task.status not in ACTIVE_WORKER_STATUSES:
            return False
        from_status = task.status
        task.status = "paused"
        task.paused_reason = reason
        task.updated_at = moment
        task.version += 1
        queue = db.scalar(select(AiTaskQueue).where(AiTaskQueue.task_id == task.id))
        if queue is not None:
            queue.status = "paused"
            queue.updated_at = moment
        event = TaskEvent(
            task_id=task.id,
            actor_user_id=actor_user_id,
            action="pause",
            idempotency_key=f"system-pause:{task.id}:{task.version}",
            from_status=from_status,
            to_status="paused",
            payload={"reason": reason},
            result={},
            created_at=moment,
        )
        db.add(event)
        db.flush()
        self.enqueue_outbox(
            db,
            user_id=task.assignee_user_id,
            task_id=task.id,
            kind="task_paused",
            dedup_key=f"task:{task.id}:paused:{event.id}",
            now=moment,
        )
        record_audit(
            db,
            actor_user_id=actor_user_id,
            action="task.paused",
            target_type="task",
            target_id=task.id,
            detail={
                "task_id": task.id,
                "task_status": task.status,
                "task_action": "pause",
                "event_id": event.id,
            },
        )
        return True

    def pause_tasks_for_revocation(
        self,
        db: OrmSession,
        *,
        actor_user_id: str,
        dataset_id: str | None = None,
        target_user_id: str | None = None,
        reason: str = "permission_revoked",
        now: datetime | None = None,
    ) -> int:
        """Pause active delegated work affected by ACL/identity revocation, reused by Step 08."""

        moment = now or utcnow()
        tasks = db.scalars(select(Task).where(Task.status.in_(list(ACTIVE_WORKER_STATUSES)))).all()
        paused = 0
        for task in tasks:
            affected = False
            if target_user_id and (
                task.assignee_user_id == target_user_id
                or task.on_behalf_of_user_id == target_user_id
            ):
                affected = True
            if dataset_id and dataset_id in {task.dataset_id, task.task_input_dataset_id}:
                assignee = db.get(User, task.assignee_user_id)
                if assignee is not None and not self._effective_read(db, assignee, dataset_id):
                    affected = True
            if affected and self._pause_row(
                db, task, actor_user_id=actor_user_id, reason=reason, moment=moment
            ):
                paused += 1
        if paused:
            self.deliver_outbox(db, moment)
        return paused

    @classmethod
    def pause_active_tasks(
        cls,
        db: OrmSession,
        *,
        actor_user_id: str,
        dataset_id: str | None = None,
        target_user_id: str | None = None,
        reason: str = "permission_revoked",
        now: datetime | None = None,
    ) -> int:
        """Session-bound helper used inside PermissionService/MemberService transactions."""

        moment = now or utcnow()
        service = cls.__new__(cls)
        service.store = None  # type: ignore[assignment]
        service.permissions = None  # type: ignore[assignment]
        return cls.pause_tasks_for_revocation(
            service,
            db,
            actor_user_id=actor_user_id,
            dataset_id=dataset_id,
            target_user_id=target_user_id,
            reason=reason,
            now=moment,
        )

    def claim_next_ai_task(
        self,
        actor_user_id: str,
        ai_user_id: str,
        *,
        idempotency_key: str | None = None,
        now: datetime | None = None,
    ) -> dict[str, Any]:
        moment = now or utcnow()
        with self.store.session() as db:
            actor = self._active_user(db, actor_user_id)
            ai = db.get(User, ai_user_id)
            if ai is None:
                raise NotFoundError("AI worker not found")
            self._check_ai_worker(db, actor, ai)
            queues = db.scalars(
                select(AiTaskQueue)
                .where(
                    AiTaskQueue.ai_user_id == ai.id,
                    AiTaskQueue.status == "queued",
                )
                .order_by(AiTaskQueue.created_at, AiTaskQueue.id)
            ).all()
            for queue in queues:
                task = db.get(Task, queue.task_id)
                if task is None or task.status != "queued":
                    continue
                if task.assignee_user_id != ai.id or task.on_behalf_of_user_id != ai.parent_user_id:
                    self._pause_row(
                        db,
                        task,
                        actor_user_id=actor.id,
                        reason="on_behalf_mismatch",
                        moment=moment,
                    )
                    continue
                if not self._effective_read(db, ai, self._scope_dataset_id(task)):
                    self._pause_row(
                        db,
                        task,
                        actor_user_id=actor.id,
                        reason="acl_missing",
                        moment=moment,
                    )
                    continue
                key = (idempotency_key or f"ai-claim:{task.id}").strip()
                replay = self._lookup_event(db, actor.id, key)
                if replay is not None:
                    return self._event_replay(replay)
                queue.status = "claimed"
                queue.claimed_at = moment
                queue.updated_at = moment
                task.status = "in_progress"
                task.version += 1
                task.updated_at = moment
                event = TaskEvent(
                    task_id=task.id,
                    actor_user_id=actor.id,
                    action="ai_claim",
                    idempotency_key=key,
                    from_status="queued",
                    to_status="in_progress",
                    payload={
                        "ai_user_id": ai.id,
                        "on_behalf_of_user_id": ai.parent_user_id,
                    },
                    result={},
                    created_at=moment,
                )
                db.add(event)
                db.flush()
                record_audit(
                    db,
                    actor_user_id=actor.id,
                    action="task.ai_claim",
                    target_type="task",
                    target_id=task.id,
                    detail={
                        "task_id": task.id,
                        "task_status": task.status,
                        "task_action": "ai_claim",
                        "event_id": event.id,
                    },
                )
                result = {
                    "task": self._task_dict(db, task, moment),
                    "ai_user_id": ai.id,
                    "on_behalf_of_user_id": ai.parent_user_id,
                    "event_id": event.id,
                    "action": "ai_claim",
                    "idempotent_replay": False,
                }
                event.result = result
                self.deliver_outbox(db, moment)
                return result
            self.deliver_outbox(db, moment)
            return {
                "task": None,
                "ai_user_id": ai.id,
                "on_behalf_of_user_id": ai.parent_user_id,
                "idempotent_replay": False,
            }

    def process_ai_action(
        self,
        actor_user_id: str,
        ai_user_id: str,
        task_id: str,
        *,
        action: str,
        idempotency_key: str,
        note: str | None = None,
        checklist: list[dict[str, Any]] | None = None,
        result_summary: str | None = None,
        now: datetime | None = None,
    ) -> dict[str, Any]:
        if action not in {"start", "progress", "request_material", "supplement", "submit"}:
            raise TaskAuthorizationError("AI workers may only execute task work actions")
        with self.store.session() as db:
            actor = self._active_user(db, actor_user_id)
            ai = db.get(User, ai_user_id)
            if ai is None:
                raise NotFoundError("AI worker not found")
            self._check_ai_worker(db, actor, ai)
            task = self._raw_task(db, task_id)
            if task.assignee_user_id != ai.id or task.on_behalf_of_user_id != ai.parent_user_id:
                raise TaskAuthorizationError(
                    "task is not assigned to this AI on_behalf_of identity"
                )
            if not self._effective_read(db, ai, self._scope_dataset_id(task)):
                self._pause_row(
                    db,
                    task,
                    actor_user_id=actor.id,
                    reason="acl_missing",
                    moment=now or utcnow(),
                )
                self.deliver_outbox(db, now or utcnow())
                raise TaskAuthorizationError("AI worker no longer holds dataset read permission")
        return self.perform_action(
            actor_user_id,
            task_id,
            action=action,
            idempotency_key=idempotency_key,
            note=note,
            checklist=checklist,
            result_summary=result_summary,
            now=now,
        )

    # ---------------------------------------------------- notifications/timers
    def enqueue_outbox(
        self,
        db: OrmSession,
        *,
        user_id: str,
        task_id: str | None,
        kind: str,
        dedup_key: str,
        now: datetime | None = None,
        available_at: datetime | None = None,
    ) -> NotificationOutbox:
        moment = now or utcnow()
        existing = db.scalar(
            select(NotificationOutbox).where(NotificationOutbox.dedup_key == dedup_key)
        )
        if existing is not None:
            return existing
        outbox = NotificationOutbox(
            user_id=user_id,
            task_id=task_id,
            kind=kind,
            dedup_key=dedup_key,
            payload={"task_id": task_id, "notification_kind": kind},
            status="pending",
            attempts=0,
            available_at=available_at or moment,
            created_at=moment,
        )
        db.add(outbox)
        db.flush()
        return outbox

    @staticmethod
    def _notification_copy(kind: str, task_title: str | None) -> tuple[str, str]:
        titles = {
            "task_assigned": "\u65b0\u4efb\u52a1\u5df2\u5206\u914d",
            "task_message": "\u4efb\u52a1\u6709\u65b0\u6d88\u606f",
            "task_submitted": "\u4efb\u52a1\u5df2\u63d0\u4ea4\u5f85\u590d\u6838",
            "task_completed": "\u4efb\u52a1\u5df2\u901a\u8fc7\u590d\u6838",
            "task_returned": "\u4efb\u52a1\u88ab\u9000\u56de\u4fee\u6539",
            "task_returned_reminder": "\u9000\u56de\u4efb\u52a1\u5f85\u5904\u7406",
            "task_rejected": "\u4efb\u52a1\u672a\u901a\u8fc7",
            "task_canceled": "\u4efb\u52a1\u5df2\u53d6\u6d88",
            "task_reminder": "\u4efb\u52a1\u63d0\u9192",
            "task_deadline24h": "\u4efb\u52a1\u5c06\u572824\u5c0f\u65f6\u5185\u5230\u671f",
            "task_overdue": "\u4efb\u52a1\u5df2\u903e\u671f",
            "task_paused": "\u4efb\u52a1\u5df2\u6682\u505c",
            "task_unpaused": "\u4efb\u52a1\u5df2\u6062\u590d",
        }
        title = titles.get(kind, "\u4efb\u52a1\u901a\u77e5")
        body = title if not task_title else f"{title}: {task_title[:160]}"
        return title, body

    def deliver_outbox(self, db: OrmSession, now: datetime | None = None) -> int:
        moment = now or utcnow()
        rows = db.scalars(
            select(NotificationOutbox)
            .where(
                NotificationOutbox.status == "pending",
                NotificationOutbox.available_at <= moment,
            )
            .order_by(NotificationOutbox.created_at, NotificationOutbox.id)
        ).all()
        delivered = 0
        for outbox in rows:
            existing = db.scalar(
                select(TaskNotification).where(TaskNotification.dedup_key == outbox.dedup_key)
            )
            if existing is None:
                task = db.get(Task, outbox.task_id) if outbox.task_id else None
                title, body = self._notification_copy(
                    outbox.kind, task.title if task is not None else None
                )
                db.add(
                    TaskNotification(
                        user_id=outbox.user_id,
                        task_id=outbox.task_id,
                        kind=outbox.kind,
                        dedup_key=outbox.dedup_key,
                        title=title,
                        body=body,
                        created_at=moment,
                    )
                )
            outbox.status = "delivered"
            outbox.attempts += 1
            outbox.delivered_at = moment
            outbox.last_error = None
            delivered += 1
        return delivered

    def scan_timers(self, now: datetime | None = None) -> dict[str, int]:
        moment = now or utcnow()
        enqueued = 0
        with self.store.session() as db:
            tasks = db.scalars(select(Task).order_by(Task.created_at, Task.id)).all()
            for task in tasks:
                if task.deadline_at is not None:
                    if (
                        task.deadline_notified_at is None
                        and moment < task.deadline_at <= moment + timedelta(hours=24)
                    ):
                        self.enqueue_outbox(
                            db,
                            user_id=task.assignee_user_id,
                            task_id=task.id,
                            kind="task_deadline24h",
                            dedup_key=f"task:{task.id}:deadline24h",
                            now=moment,
                        )
                        task.deadline_notified_at = moment
                        enqueued += 1
                    if (
                        task.overdue_notified_at is None
                        and task.deadline_at < moment
                        and task.status not in TERMINAL_STATUSES
                    ):
                        self.enqueue_outbox(
                            db,
                            user_id=task.assignee_user_id,
                            task_id=task.id,
                            kind="task_overdue",
                            dedup_key=f"task:{task.id}:overdue:first",
                            now=moment,
                        )
                        task.overdue_notified_at = moment
                        enqueued += 1
                if (
                    task.status == "returned"
                    and task.returned_at is not None
                    and task.returned_notified_at is None
                ):
                    self.enqueue_outbox(
                        db,
                        user_id=task.assignee_user_id,
                        task_id=task.id,
                        kind="task_returned_reminder",
                        dedup_key=f"task:{task.id}:returned:{task.version}",
                        now=moment,
                    )
                    task.returned_notified_at = moment
                    enqueued += 1
            delivered = self.deliver_outbox(db, moment)
            return {"enqueued": enqueued, "delivered": delivered}

    def recover(self) -> dict[str, int]:
        """Startup recovery: scan deadline/overdue/returned timers and flush the outbox."""

        return self.scan_timers(utcnow())

    def list_notifications(
        self, actor_user_id: str, *, unread_only: bool = False, limit: int = 100
    ) -> list[dict[str, Any]]:
        if limit < 1 or limit > 500:
            raise ValidationError("notification limit must be between 1 and 500")
        with self.store.session() as db:
            actor = self._active_user(db, actor_user_id)
            query = select(TaskNotification).where(TaskNotification.user_id == actor.id)
            if unread_only:
                query = query.where(TaskNotification.read_at.is_(None))
            rows = db.scalars(
                query.order_by(TaskNotification.created_at.desc(), TaskNotification.id).limit(limit)
            ).all()
            return [
                {
                    "id": row.id,
                    "task_id": row.task_id,
                    "kind": row.kind,
                    "dedup_key": row.dedup_key,
                    "title": row.title,
                    "body": row.body,
                    "created_at": _iso(row.created_at),
                    "read_at": _iso(row.read_at),
                }
                for row in rows
            ]

    def mark_notification_read(self, actor_user_id: str, notification_id: str) -> dict[str, Any]:
        with self.store.session() as db:
            actor = self._active_user(db, actor_user_id)
            row = db.get(TaskNotification, canonical_uuid(notification_id, field="notification id"))
            if row is None or row.user_id != actor.id:
                raise NotFoundError("notification not found")
            if row.read_at is None:
                row.read_at = utcnow()
            return {
                "id": row.id,
                "task_id": row.task_id,
                "kind": row.kind,
                "dedup_key": row.dedup_key,
                "title": row.title,
                "body": row.body,
                "created_at": _iso(row.created_at),
                "read_at": _iso(row.read_at),
            }


__all__ = [
    "ACTIVE_WORKER_STATUSES",
    "REVIEW_ACTIONS",
    "STATE_TRANSITIONS",
    "TASK_STATUSES",
    "TERMINAL_STATUSES",
    "WORKER_ACTIONS",
    "TaskService",
    "can_transition",
    "target_status",
]
