"""Dataset-scoped ACL, permission versions and retrieval-cache invalidation.

Application roles are grant templates only. Every read/write/delete/share decision is
made here against the authenticated user's row and the dataset's UUID; datasets are never
resolved by display name. Any ACL mutation bumps the affected user's permission version
(which invalidates their old sessions), bumps the dataset ACL version, clears cached
retrieval evidence and appends a redacted audit event.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session as OrmSession

from app.errors import ForbiddenError, NotFoundError, UnauthorizedError, ValidationError
from app.models import AclGrant, Dataset, Project, Space, User, utcnow
from app.models import Session as UserSession
from app.storage import MetadataStore, record_audit

PERMISSION_TYPES: tuple[str, ...] = ("read", "write", "delete", "share")
ALL_PERMISSIONS = frozenset(PERMISSION_TYPES)

# Grant templates. They are applied when an owner/admin grants access and are never
# consulted at request time; the stored ACL row is the authority.
ROLE_TEMPLATES: dict[str, frozenset[str]] = {
    "owner": ALL_PERMISSIONS,
    "collaborative": frozenset({"read", "write"}),
    "submit": frozenset({"read"}),
    "read_only": frozenset({"read"}),
    "ai": frozenset(),
}
AI_ALLOWED_PERMISSIONS = frozenset({"read", "write"})


def canonical_uuid(value: str, *, field: str = "dataset id") -> str:
    if not isinstance(value, str):
        raise ValidationError(f"{field} must be a UUID string")
    try:
        parsed = uuid.UUID(value)
    except ValueError as exc:
        raise ValidationError(f"{field} must be a UUID, not a display name") from exc
    return str(parsed)


def validate_permissions(permissions: set[str] | frozenset[str] | list[str]) -> frozenset[str]:
    normalized = frozenset(str(item) for item in permissions)
    unknown = normalized - ALL_PERMISSIONS
    if unknown:
        raise ValidationError(f"unknown permissions: {', '.join(sorted(unknown))}")
    return normalized


@dataclass
class _CacheEntry:
    value: Any
    user_permission_version: int
    dataset_acl_version: int


class RetrievalCache:
    """Process-local evidence cache keyed by user+dataset+key, guarded by versions."""

    def __init__(self) -> None:
        self._entries: dict[tuple[str, str, str], _CacheEntry] = {}

    def put(
        self,
        *,
        user_id: str,
        user_permission_version: int,
        dataset_id: str,
        dataset_acl_version: int,
        cache_key: str,
        value: Any,
    ) -> None:
        self._entries[(user_id, dataset_id, cache_key)] = _CacheEntry(
            value=value,
            user_permission_version=user_permission_version,
            dataset_acl_version=dataset_acl_version,
        )

    def get(
        self,
        *,
        user_id: str,
        user_permission_version: int,
        dataset_id: str,
        dataset_acl_version: int,
        cache_key: str,
    ) -> Any | None:
        entry_key = (user_id, dataset_id, cache_key)
        entry = self._entries.get(entry_key)
        if entry is None:
            return None
        if (
            entry.user_permission_version != user_permission_version
            or entry.dataset_acl_version != dataset_acl_version
        ):
            self._entries.pop(entry_key, None)
            return None
        return entry.value

    def invalidate_user(self, user_id: str) -> int:
        stale = [key for key in self._entries if key[0] == user_id]
        for key in stale:
            self._entries.pop(key, None)
        return len(stale)

    def invalidate_dataset(self, dataset_id: str) -> int:
        stale = [key for key in self._entries if key[1] == dataset_id]
        for key in stale:
            self._entries.pop(key, None)
        return len(stale)

    def clear(self) -> None:
        self._entries.clear()

    def __len__(self) -> int:
        return len(self._entries)


class PermissionService:
    """Application-enforced ACL operations plus cache invalidation."""

    def __init__(self, store: MetadataStore, cache: RetrievalCache | None = None) -> None:
        self.store = store
        if cache is not None:
            self.cache = cache
        else:
            shared = getattr(store, "retrieval_cache", None)
            if shared is None:
                shared = RetrievalCache()
                store.retrieval_cache = shared
            self.cache = shared

    # ------------------------------------------------------------------ helpers
    @staticmethod
    def _get_user(db: OrmSession, user_id: str) -> User:
        if not isinstance(user_id, str) or not user_id.strip():
            raise UnauthorizedError("authenticated user context is required")
        user = db.get(User, user_id)
        if user is None:
            raise UnauthorizedError("unknown user context")
        if user.disabled:
            raise UnauthorizedError("user is disabled")
        return user

    @staticmethod
    def _get_dataset(db: OrmSession, dataset_id: str) -> Dataset:
        canonical = canonical_uuid(dataset_id)
        dataset = db.get(Dataset, canonical)
        if dataset is None:
            raise NotFoundError("dataset not found for the supplied dataset id")
        return dataset

    @staticmethod
    def _effective_permissions(db: OrmSession, user: User, dataset: Dataset) -> frozenset[str]:
        # The workspace owner has full control over their own workspace datasets.
        # Human dataset owners (member private space / inbox) also own their datasets;
        # workspace owners may read every submission inbox but never member private data.
        if user.kind == "human" and dataset.owner_user_id == user.id:
            return ALL_PERMISSIONS
        if user.kind == "human" and user.is_owner and dataset.is_inbox:
            return frozenset({"read"})
        grant = db.scalar(
            select(AclGrant).where(
                AclGrant.dataset_id == dataset.id,
                AclGrant.user_id == user.id,
                AclGrant.revoked_at.is_(None),
            )
        )
        if grant is None:
            return frozenset()
        return validate_permissions(grant.permissions)

    @staticmethod
    def _revoke_active_sessions(db: OrmSession, user_id: str, now: datetime) -> int:
        sessions = db.scalars(
            select(UserSession).where(
                UserSession.user_id == user_id,
                UserSession.revoked_at.is_(None),
            )
        ).all()
        for session in sessions:
            session.revoked_at = now
        return len(sessions)

    # --------------------------------------------------------------- authoring
    def create_project(self, actor_user_id: str, name: str) -> Project:
        clean_name = (name or "").strip()
        if not clean_name:
            raise ValidationError("project name is required")
        with self.store.session() as db:
            actor = self._get_user(db, actor_user_id)
            space = db.scalar(select(Space).where(Space.owner_user_id == actor.id).limit(1))
            if space is None:
                space = Space(owner_user_id=actor.id, name="默认空间")
                db.add(space)
                db.flush()
            project = Project(space_id=space.id, owner_user_id=actor.id, name=clean_name)
            db.add(project)
            db.flush()
            return project

    def create_dataset(
        self,
        actor_user_id: str,
        *,
        project_id: str,
        display_name: str,
        cognee_dataset_id: str | None = None,
        is_private: bool = True,
        is_inbox: bool = False,
    ) -> Dataset:
        clean_name = (display_name or "").strip()
        if not clean_name:
            raise ValidationError("dataset display name is required")
        cognee_id = (
            canonical_uuid(cognee_dataset_id, field="cognee dataset id")
            if cognee_dataset_id
            else None
        )
        with self.store.session() as db:
            actor = self._get_user(db, actor_user_id)
            project = db.get(Project, canonical_uuid(project_id, field="project id"))
            if project is None:
                raise NotFoundError("project not found")
            if not (actor.is_owner or project.owner_user_id == actor.id):
                raise ForbiddenError("only the project owner may create datasets")
            dataset = Dataset(
                project_id=project.id,
                owner_user_id=actor.id,
                display_name=clean_name,
                cognee_dataset_id=cognee_id,
                is_private=is_private,
                is_inbox=is_inbox,
            )
            db.add(dataset)
            db.flush()
            record_audit(
                db,
                actor_user_id=actor.id,
                action="dataset.create",
                target_type="dataset",
                target_id=dataset.id,
                detail={"dataset_id": dataset.id, "kind": "inbox" if is_inbox else "standard"},
            )
            return dataset

    # ------------------------------------------------------------------- ACL
    def effective_permissions(self, user_id: str, dataset_id: str) -> frozenset[str]:
        with self.store.session() as db:
            user = self._get_user(db, user_id)
            dataset = self._get_dataset(db, dataset_id)
            return self._effective_permissions(db, user, dataset)

    def authorize(self, user_id: str, dataset_id: str, permission: str) -> Dataset:
        """Return the dataset when `user_id` currently holds `permission`; else raise."""

        if permission not in PERMISSION_TYPES:
            raise ValidationError(f"unknown permission: {permission}")
        denied = False
        with self.store.session() as db:
            user = self._get_user(db, user_id)
            dataset = self._get_dataset(db, dataset_id)
            held = self._effective_permissions(db, user, dataset)
            if permission not in held:
                record_audit(
                    db,
                    actor_user_id=user.id,
                    action="acl.deny",
                    target_type="dataset",
                    target_id=dataset.id,
                    outcome="denied",
                    detail={"dataset_id": dataset.id, "version": user.permission_version},
                )
                denied = True
        if denied:
            # Raised after the transaction commits so the denial is persisted in the audit trail.
            raise ForbiddenError(f"permission '{permission}' is not granted on this dataset")
        return dataset

    def grant(
        self,
        actor_user_id: str,
        dataset_id: str,
        target_user_id: str,
        *,
        role_template: str | None = None,
        permissions: list[str] | None = None,
        invalidate_sessions: bool = True,
    ) -> AclGrant:
        """Grant or replace a user's ACL on one dataset (by ID); bumps all versions."""

        if role_template is None and permissions is None:
            raise ValidationError("grant needs a role_template or explicit permissions")
        if role_template is not None:
            if role_template not in ROLE_TEMPLATES or role_template == "owner":
                raise ValidationError(f"unknown or non-grantable role template: {role_template}")
            requested = ROLE_TEMPLATES[role_template]
        else:
            requested = frozenset()
        if permissions is not None:
            requested = requested | validate_permissions(permissions)
        requested = validate_permissions(requested)

        with self.store.session() as db:
            actor = self._get_user(db, actor_user_id)
            dataset = self._get_dataset(db, dataset_id)
            if not isinstance(target_user_id, str) or not target_user_id.strip():
                raise ValidationError("target user id is required")
            target = db.get(User, target_user_id)
            if target is None:
                raise NotFoundError("target user not found")
            if target.disabled:
                raise ForbiddenError("target user is disabled")
            if target.id == actor.id or (target.is_owner and target.kind == "human"):
                raise ForbiddenError("cannot change the owner's implicit access through a grant")
            actor_perms = self._effective_permissions(db, actor, dataset)
            if "share" not in actor_perms:
                raise ForbiddenError("actor lacks 'share' permission on this dataset")
            if target.kind == "ai":
                if not requested <= AI_ALLOWED_PERMISSIONS:
                    raise ForbiddenError(
                        "AI identities may only receive explicit read/write task grants"
                    )
                if role_template == "collaborative":
                    raise ForbiddenError("AI identities require explicit task-scoped permissions")
            else:
                if not requested:
                    raise ValidationError("grant must include at least one permission")
            if not requested:
                raise ValidationError("grant must include at least one permission")

            now = utcnow()
            grant = db.scalar(
                select(AclGrant).where(
                    AclGrant.dataset_id == dataset.id, AclGrant.user_id == target.id
                )
            )
            if grant is None:
                grant = AclGrant(
                    dataset_id=dataset.id,
                    user_id=target.id,
                    permissions=sorted(requested),
                    granted_by=actor.id,
                    granted_at=now,
                )
                db.add(grant)
            else:
                grant.permissions = sorted(requested)
                grant.granted_by = actor.id
                grant.granted_at = now
                grant.revoked_at = None
            db.flush()

            # Ephemeral per-task snapshots pass invalidate_sessions=False: granting or
            # revoking access to a task_input snapshot dataset must not sign the assignee
            # out of their other work. Effective permissions are still read from the ACL
            # on every request and both caches are invalidated below.
            if invalidate_sessions:
                target.permission_version += 1
                self._revoke_active_sessions(db, target.id, now)
            dataset.acl_version += 1
            self.cache.invalidate_user(target.id)
            self.cache.invalidate_dataset(dataset.id)
            record_audit(
                db,
                actor_user_id=actor.id,
                action="acl.grant",
                target_type="dataset",
                target_id=dataset.id,
                detail={
                    "dataset_id": dataset.id,
                    "target_user_id": target.id,
                    "permissions": sorted(requested),
                    "role_template": role_template or "explicit",
                    "version": target.permission_version,
                    "sessions_invalidated": invalidate_sessions,
                },
            )
            return grant

    def revoke(self, actor_user_id: str, dataset_id: str, target_user_id: str) -> bool:
        """Revoke a grant; immediately invalidates sessions and cached evidence."""

        return bool(self.revoke_with_receipt(actor_user_id, dataset_id, target_user_id)["revoked"])

    def revoke_with_receipt(
        self, actor_user_id: str, dataset_id: str, target_user_id: str
    ) -> dict[str, Any]:
        """Revoke a grant and report new-access, task and cache status separately."""

        with self.store.session() as db:
            actor = self._get_user(db, actor_user_id)
            dataset = self._get_dataset(db, dataset_id)
            if not isinstance(target_user_id, str) or not target_user_id.strip():
                raise ValidationError("target user id is required")
            target = db.get(User, target_user_id)
            if target is None:
                raise NotFoundError("target user not found")
            actor_perms = self._effective_permissions(db, actor, dataset)
            if "share" not in actor_perms:
                raise ForbiddenError("actor lacks 'share' permission on this dataset")
            grant = db.scalar(
                select(AclGrant).where(
                    AclGrant.dataset_id == dataset.id, AclGrant.user_id == target.id
                )
            )
            now = utcnow()
            if grant is None or grant.revoked_at is not None:
                return {
                    "revoked": False,
                    "dataset_id": dataset.id,
                    "target_user_id": target.id,
                    "new_access_blocked": False,
                    "active_tasks_paused": 0,
                    "cache_cleared": 0,
                    "sessions_revoked": 0,
                    "permission_version": target.permission_version,
                    "dataset_acl_version": dataset.acl_version,
                    "status": {
                        "new_access": "already_denied",
                        "active_tasks": "unknown_until_task_service",
                        "cache": "nothing_to_clear",
                    },
                    "occurred_at": now.isoformat(),
                }
            previous_permissions = list(grant.permissions or [])
            grant.permissions = []
            grant.revoked_at = now
            target.permission_version += 1
            dataset.acl_version += 1
            sessions_revoked = self._revoke_active_sessions(db, target.id, now)
            cache_cleared = self.cache.invalidate_user(target.id)
            cache_cleared += self.cache.invalidate_dataset(dataset.id)
            from app.tasks import TaskService

            active_tasks_paused = TaskService.pause_active_tasks(
                db,
                actor_user_id=actor.id,
                dataset_id=dataset.id,
                target_user_id=target.id,
                reason="grant_revoked",
                now=now,
            )
            record_audit(
                db,
                actor_user_id=actor.id,
                action="acl.revoke",
                target_type="dataset",
                target_id=dataset.id,
                detail={
                    "dataset_id": dataset.id,
                    "target_user_id": target.id,
                    "permissions": [],
                    "reason": "revoked",
                    "version": target.permission_version,
                    "new_access_blocked": True,
                    "cache_cleared": cache_cleared,
                    "sessions_revoked": sessions_revoked,
                    "active_tasks": active_tasks_paused,
                },
            )
            return {
                "revoked": True,
                "dataset_id": dataset.id,
                "target_user_id": target.id,
                "dataset_name": dataset.display_name,
                "removed_permissions": previous_permissions,
                "new_access_blocked": True,
                "active_tasks_paused": active_tasks_paused,
                "cache_cleared": cache_cleared,
                "sessions_revoked": sessions_revoked,
                "permission_version": target.permission_version,
                "dataset_acl_version": dataset.acl_version,
                "status": {
                    "new_access": "blocked",
                    "active_tasks": "paused" if active_tasks_paused else "none",
                    "cache": "cleared",
                },
                "occurred_at": now.isoformat(),
            }

    # ------------------------------------------------------------------ cache
    def cache_evidence(self, user_id: str, dataset_id: str, cache_key: str, value: Any) -> None:
        with self.store.session() as db:
            user = self._get_user(db, user_id)
            dataset = self._get_dataset(db, dataset_id)
            if "read" not in self._effective_permissions(db, user, dataset):
                raise ForbiddenError("permission 'read' is not granted on this dataset")
            self.cache.put(
                user_id=user.id,
                user_permission_version=user.permission_version,
                dataset_id=dataset.id,
                dataset_acl_version=dataset.acl_version,
                cache_key=cache_key,
                value=value,
            )

    def get_cached_evidence(self, user_id: str, dataset_id: str, cache_key: str) -> Any | None:
        """Return cached evidence only while the user still holds read and versions match."""

        with self.store.session() as db:
            user = self._get_user(db, user_id)
            dataset = self._get_dataset(db, dataset_id)
            if "read" not in self._effective_permissions(db, user, dataset):
                self.cache.invalidate_user(user.id)
                return None
            return self.cache.get(
                user_id=user.id,
                user_permission_version=user.permission_version,
                dataset_id=dataset.id,
                dataset_acl_version=dataset.acl_version,
                cache_key=cache_key,
            )

    def list_authorized_datasets(self, user_id: str, permission: str = "read") -> list[Dataset]:
        if permission not in PERMISSION_TYPES:
            raise ValidationError(f"unknown permission: {permission}")
        with self.store.session() as db:
            user = self._get_user(db, user_id)
            datasets = db.scalars(select(Dataset).order_by(Dataset.created_at, Dataset.id)).all()
            return [
                dataset
                for dataset in datasets
                if permission in self._effective_permissions(db, user, dataset)
            ]
