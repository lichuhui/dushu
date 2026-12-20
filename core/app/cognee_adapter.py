"""Application-level Cognee adapter.

Only the operations Dushu needs are exposed (provisioning, ACL mirroring, and
remember/recall/improve/update/forget).  There is no generic management route,
no raw Cypher, and no default-user fallback:

* every call resolves an active application user and an application dataset by
  UUID through :class:`~app.permissions.PermissionService` first;
* every Cognee call receives the explicit Cognee ``User`` object and the
  mapped Cognee dataset UUID (never a display name, never ``user=None``);
* ACL grants/revocations mutate the application tables and are mirrored to
  Cognee's real ACL tables in the same adapter operation;
* tests can inject a fake backend to verify call boundaries without importing
  Cognee; the real backend loads Cognee lazily after the environment has been
  redirected by :mod:`app.cognee_config`.
"""

from __future__ import annotations

import asyncio
import importlib
from typing import Any, Protocol
from uuid import UUID

from sqlalchemy import select

from app.cognee_config import configure_cognee_environment
from app.errors import (
    ConflictError,
    ForbiddenError,
    NotFoundError,
    UnauthorizedError,
    ValidationError,
)
from app.models import AclGrant, Dataset, User
from app.permissions import PermissionService, canonical_uuid
from app.storage import MetadataStore, record_audit


def _as_uuid(value: str | UUID, field: str) -> UUID:
    if isinstance(value, UUID):
        return value
    return UUID(canonical_uuid(value, field=field))


class CogneeBackend(Protocol):
    """Low-level Cognee operations; implementations must reject ``None`` users."""

    async def initialize(self) -> None: ...

    async def create_user(self, email: str, *, parent_user_id: UUID | None) -> Any: ...

    async def get_user(self, user_id: UUID) -> Any: ...

    async def create_authorized_dataset(self, name: str, user: Any) -> Any: ...

    async def get_authorized_dataset(
        self, user: Any, dataset_id: UUID, permission: str
    ) -> Any | None: ...

    async def has_permission(self, user: Any, dataset_id: UUID, permission: str) -> bool: ...

    async def give_permission(self, user: Any, dataset_id: UUID, permission: str) -> None: ...

    async def revoke_permission(self, user: Any, dataset_id: UUID, permission: str) -> None: ...

    async def remember(
        self, user: Any, dataset_id: UUID, data: Any, session_id: str | None
    ) -> Any: ...

    async def recall(self, user: Any, dataset_id: UUID, query_text: str) -> Any: ...

    async def improve(self, user: Any, dataset_id: UUID) -> Any: ...

    async def update(self, user: Any, dataset_id: UUID, data_id: UUID, data: Any) -> Any: ...

    async def forget(self, user: Any, dataset_id: UUID, data_id: UUID | None) -> Any: ...


class RealCogneeBackend:
    """Thin wrapper around the pinned Cognee 1.6.16 APIs (loaded lazily)."""

    def __init__(self, *, data_dir: str | None = None) -> None:
        self._data_dir = data_dir
        self._initialized = False

    @staticmethod
    def _require_user(user: Any) -> Any:
        if user is None:
            raise UnauthorizedError(
                "Cognee calls require an explicit user; default user is forbidden"
            )
        if not hasattr(user, "id"):
            raise ValidationError("Cognee user object is invalid")
        return user

    @staticmethod
    def _permission_name(permission: str) -> str:
        if permission not in ("read", "write", "delete", "share"):
            raise ValidationError(f"unknown permission: {permission}")
        return permission

    async def initialize(self) -> None:
        if self._initialized:
            return
        if self._data_dir is not None:
            configure_cognee_environment(self._data_dir)
        cognee = importlib.import_module("cognee")
        await cognee.run_migrations()
        self._initialized = True

    async def create_user(self, email: str, *, parent_user_id: UUID | None) -> Any:
        await self.initialize()
        methods = importlib.import_module("cognee.modules.users.methods")
        return await methods.create_user(email=email, password=None, parent_user_id=parent_user_id)

    async def get_user(self, user_id: UUID) -> Any:
        await self.initialize()
        methods = importlib.import_module("cognee.modules.users.methods")
        return await methods.get_user(user_id)

    async def create_authorized_dataset(self, name: str, user: Any) -> Any:
        await self.initialize()
        user = self._require_user(user)
        methods = importlib.import_module("cognee.modules.data.methods")
        return await methods.create_authorized_dataset(dataset_name=name, user=user)

    async def get_authorized_dataset(
        self, user: Any, dataset_id: UUID, permission: str
    ) -> Any | None:
        await self.initialize()
        user = self._require_user(user)
        self._permission_name(permission)
        methods = importlib.import_module("cognee.modules.data.methods")
        try:
            return await methods.get_authorized_dataset(user, dataset_id, permission)
        except Exception as exc:  # Cognee raises PermissionDeniedError
            if type(exc).__name__ == "PermissionDeniedError":
                return None
            raise

    async def has_permission(self, user: Any, dataset_id: UUID, permission: str) -> bool:
        await self.initialize()
        user = self._require_user(user)
        self._permission_name(permission)
        permissions = importlib.import_module("cognee.modules.users.permissions.methods")
        try:
            await permissions.check_permission_on_dataset(user, permission, dataset_id)
            return True
        except Exception as exc:
            if type(exc).__name__ == "PermissionDeniedError":
                return False
            raise

    async def give_permission(self, user: Any, dataset_id: UUID, permission: str) -> None:
        await self.initialize()
        user = self._require_user(user)
        self._permission_name(permission)
        methods = importlib.import_module("cognee.modules.users.permissions.methods")
        await methods.give_permission_on_dataset(user, dataset_id, permission)

    async def revoke_permission(self, user: Any, dataset_id: UUID, permission: str) -> None:
        await self.initialize()
        user = self._require_user(user)
        self._permission_name(permission)
        module = importlib.import_module(
            "cognee.modules.users.permissions.methods.revoke_permission_on_dataset"
        )
        await module.revoke_permission_on_dataset(user, dataset_id, permission)

    async def remember(self, user: Any, dataset_id: UUID, data: Any, session_id: str | None) -> Any:
        await self.initialize()
        user = self._require_user(user)
        cognee = importlib.import_module("cognee")
        kwargs: dict[str, Any] = {"dataset_id": dataset_id, "user": user}
        if session_id is not None:
            kwargs["session_id"] = session_id
        return await cognee.remember(data, **kwargs)

    async def recall(self, user: Any, dataset_id: UUID, query_text: str) -> Any:
        await self.initialize()
        user = self._require_user(user)
        cognee = importlib.import_module("cognee")
        return await cognee.recall(
            query_text,
            dataset_ids=[dataset_id],
            only_context=True,
            user=user,
        )

    async def improve(self, user: Any, dataset_id: UUID) -> Any:
        await self.initialize()
        user = self._require_user(user)
        cognee = importlib.import_module("cognee")
        return await cognee.improve(dataset=dataset_id, user=user)

    async def update(self, user: Any, dataset_id: UUID, data_id: UUID, data: Any) -> Any:
        await self.initialize()
        user = self._require_user(user)
        cognee = importlib.import_module("cognee")
        return await cognee.update(data_id=data_id, data=data, dataset_id=dataset_id, user=user)

    async def forget(self, user: Any, dataset_id: UUID, data_id: UUID | None) -> Any:
        await self.initialize()
        user = self._require_user(user)
        cognee = importlib.import_module("cognee")
        kwargs: dict[str, Any] = {
            "dataset_id": dataset_id,
            "clean_history": True,
            "user": user,
        }
        if data_id is not None:
            kwargs["data_id"] = data_id
        return await cognee.forget(**kwargs)


class CogneeAdapter:
    """Authorized application operations backed by Cognee."""

    def __init__(
        self,
        store: MetadataStore,
        permissions: PermissionService,
        *,
        backend: CogneeBackend | None = None,
        data_dir: str | None = None,
    ) -> None:
        self.store = store
        self.permissions = permissions
        if backend is None:
            if data_dir is None:
                raise ValidationError("CogneeAdapter needs a backend or a data_dir")
            backend = RealCogneeBackend(data_dir=data_dir)
        self.backend = backend
        self._initialized = False
        self._init_lock = asyncio.Lock()

    async def initialize(self) -> None:
        if self._initialized:
            return
        async with self._init_lock:
            if not self._initialized:
                await self.backend.initialize()
                self._initialized = True

    # ------------------------------------------------------------- identities
    def _active_user(self, user_id: str) -> User:
        if not isinstance(user_id, str) or not user_id.strip():
            raise UnauthorizedError("an authenticated user is required")
        with self.store.session() as db:
            user = db.get(User, user_id)
            if user is None or user.disabled:
                raise UnauthorizedError("unknown or disabled user")
            db.expunge(user)
            return user

    def _dataset_row(self, dataset_id: str) -> Dataset:
        canonical = canonical_uuid(dataset_id, field="dataset id")
        with self.store.session() as db:
            dataset = db.get(Dataset, canonical)
            if dataset is None:
                raise NotFoundError("dataset not found")
            db.expunge(dataset)
            return dataset

    async def ensure_cognee_user(self, user_id: str, *, _seen: frozenset[str] = frozenset()) -> Any:
        """Create or return the Cognee identity for an application user."""

        await self.initialize()
        user = self._active_user(user_id)
        if user.cognee_user_id:
            return await self.backend.get_user(UUID(user.cognee_user_id))
        if user.id in _seen:
            raise ConflictError("AI parent cycle detected")
        parent_cognee_id: UUID | None = None
        if user.kind == "ai":
            if not user.parent_user_id:
                raise ValidationError("AI identity requires a human parent")
            parent = self._active_user(user.parent_user_id)
            parent_cognee = await self.ensure_cognee_user(parent.id, _seen=_seen | {user.id})
            parent_cognee_id = UUID(str(parent_cognee.id))
        cognee_user = await self.backend.create_user(user.email, parent_user_id=parent_cognee_id)
        cognee_user_id = str(cognee_user.id)
        with self.store.session() as db:
            row = db.get(User, user.id)
            if row is None:
                raise UnauthorizedError("unknown or disabled user")
            if row.cognee_user_id and row.cognee_user_id != cognee_user_id:
                raise ConflictError("Cognee identity mapping changed concurrently")
            row.cognee_user_id = cognee_user_id
            record_audit(
                db,
                actor_user_id=user.id,
                action="cognee.identity.provision",
                target_type="user",
                target_id=user.id,
                detail={"kind": user.kind, "reason": "provisioned"},
            )
        return cognee_user

    # ----------------------------------------------------------- provisioning
    async def provision_dataset(self, actor_user_id: str, dataset_id: str) -> str:
        """Create the Cognee dataset and persist its real Cognee UUID in metadata."""

        await self.initialize()
        actor = self._active_user(actor_user_id)
        dataset = self._dataset_row(dataset_id)
        if not (actor.is_owner and actor.kind == "human") and dataset.owner_user_id != actor.id:
            raise ForbiddenError("only the dataset owner may provision it in Cognee")
        cognee_user = await self.ensure_cognee_user(actor.id)
        if dataset.cognee_dataset_id:
            existing = await self.backend.get_authorized_dataset(
                cognee_user, UUID(dataset.cognee_dataset_id), "read"
            )
            if existing is not None:
                return dataset.cognee_dataset_id
        name = f"{dataset.display_name} [{dataset.id}]"
        created = await self.backend.create_authorized_dataset(name, cognee_user)
        cognee_id = canonical_uuid(str(created.id), field="Cognee dataset id")
        with self.store.session() as db:
            row = db.get(Dataset, dataset.id)
            if row is None:
                raise NotFoundError("dataset not found")
            row.cognee_dataset_id = cognee_id
            record_audit(
                db,
                actor_user_id=actor.id,
                action="cognee.dataset.provision",
                target_type="dataset",
                target_id=dataset.id,
                detail={"dataset_id": dataset.id, "reason": "provisioned"},
            )
        return cognee_id

    def _require_mapping(self, dataset_id: str) -> tuple[Dataset, UUID]:
        dataset = self._dataset_row(dataset_id)
        if not dataset.cognee_dataset_id:
            raise ConflictError("dataset is not provisioned in Cognee")
        return dataset, UUID(dataset.cognee_dataset_id)

    # ---------------------------------------------------------------- ACL sync
    def _explicit_permissions(self, user_id: str, dataset_id: str) -> frozenset[str]:
        with self.store.session() as db:
            grant = db.scalar(
                select(AclGrant).where(
                    AclGrant.dataset_id == dataset_id,
                    AclGrant.user_id == user_id,
                    AclGrant.revoked_at.is_(None),
                )
            )
            if grant is None:
                return frozenset()
            return frozenset(grant.permissions or [])

    async def grant(
        self,
        actor_user_id: str,
        dataset_id: str,
        target_user_id: str,
        *,
        role_template: str | None = None,
        permissions: list[str] | None = None,
    ) -> list[str]:
        """Grant/replace an explicit ACL in the app store, then mirror to Cognee."""

        await self.initialize()
        canonical_dataset = canonical_uuid(dataset_id, field="dataset id")
        self._require_mapping(canonical_dataset)
        before = self._explicit_permissions(target_user_id, canonical_dataset)

        grant = self.permissions.grant(
            actor_user_id,
            canonical_dataset,
            target_user_id,
            role_template=role_template,
            permissions=permissions,
        )
        new_permissions = sorted(grant.permissions or [])
        try:
            _, cognee_dataset_id = self._require_mapping(canonical_dataset)
            target_cognee = await self.ensure_cognee_user(target_user_id)
            for permission in new_permissions:
                await self.backend.give_permission(target_cognee, cognee_dataset_id, permission)
            for permission in sorted(before - set(new_permissions)):
                await self.backend.revoke_permission(target_cognee, cognee_dataset_id, permission)
        except Exception as exc:
            self._compensate_grant(actor_user_id, canonical_dataset, target_user_id, before)
            raise ConflictError(
                "failed to mirror the grant into Cognee; application grant rolled back"
            ) from exc
        return new_permissions

    def _compensate_grant(
        self,
        actor_user_id: str,
        dataset_id: str,
        target_user_id: str,
        before: frozenset[str],
    ) -> None:
        try:
            if before:
                self.permissions.grant(
                    actor_user_id, dataset_id, target_user_id, permissions=sorted(before)
                )
            else:
                self.permissions.revoke(actor_user_id, dataset_id, target_user_id)
        except Exception:
            # Keep the original mirror error; the application layer still denies securely
            # when revocation succeeded, and callers see the ConflictError.
            return False
        return True

    async def revoke(self, actor_user_id: str, dataset_id: str, target_user_id: str) -> bool:
        """Revoke an explicit ACL in the app store (fail-closed), then mirror to Cognee."""

        await self.initialize()
        canonical_dataset = canonical_uuid(dataset_id, field="dataset id")
        dataset, cognee_dataset_id = self._require_mapping(canonical_dataset)
        del dataset
        before = self._explicit_permissions(target_user_id, canonical_dataset)
        revoked = self.permissions.revoke(actor_user_id, canonical_dataset, target_user_id)
        if not before:
            return revoked
        target_cognee = await self.ensure_cognee_user(target_user_id)
        try:
            for permission in sorted(before):
                await self.backend.revoke_permission(target_cognee, cognee_dataset_id, permission)
        except Exception as exc:
            raise ConflictError(
                "application access revoked, but mirroring the revocation into Cognee failed"
            ) from exc
        return revoked

    async def has_cognee_permission(self, user_id: str, dataset_id: str, permission: str) -> bool:
        """Diagnostic: check the real Cognee ACL for the mapped, explicit user."""

        await self.initialize()
        _, cognee_dataset_id = self._require_mapping(dataset_id)
        cognee_user = await self.ensure_cognee_user(user_id)
        return await self.backend.has_permission(cognee_user, cognee_dataset_id, permission)

    async def authorize(
        self, user_id: str, dataset_id: str, permission: str
    ) -> tuple[Dataset, Any, UUID]:
        """Enforce application permission, then verify the Cognee ACL as defense in depth."""

        await self.initialize()
        dataset = self.permissions.authorize(user_id, dataset_id, permission)
        if not dataset.cognee_dataset_id:
            raise ConflictError("dataset is not provisioned in Cognee")
        cognee_dataset_id = UUID(dataset.cognee_dataset_id)
        cognee_user = await self.ensure_cognee_user(user_id)
        allowed = await self.backend.has_permission(cognee_user, cognee_dataset_id, permission)
        if not allowed:
            raise ForbiddenError(f"Cognee ACL denied permission '{permission}' on this dataset")
        return dataset, cognee_user, cognee_dataset_id

    # -------------------------------------------------------------- operations
    async def remember(
        self,
        actor_user_id: str,
        dataset_id: str,
        data: Any,
        *,
        session_id: str | None = None,
    ) -> Any:
        dataset, cognee_user, cognee_dataset_id = await self.authorize(
            actor_user_id, dataset_id, "write"
        )
        del dataset
        return await self._translate(
            self.backend.remember(cognee_user, cognee_dataset_id, data, session_id)
        )

    async def recall(self, actor_user_id: str, dataset_id: str, query_text: str) -> Any:
        dataset, cognee_user, cognee_dataset_id = await self.authorize(
            actor_user_id, dataset_id, "read"
        )
        del dataset
        return await self._translate(
            self.backend.recall(cognee_user, cognee_dataset_id, query_text)
        )

    async def improve(self, actor_user_id: str, dataset_id: str) -> Any:
        dataset, cognee_user, cognee_dataset_id = await self.authorize(
            actor_user_id, dataset_id, "write"
        )
        del dataset
        return await self._translate(self.backend.improve(cognee_user, cognee_dataset_id))

    async def update(self, actor_user_id: str, dataset_id: str, data_id: str, data: Any) -> Any:
        dataset, cognee_user, cognee_dataset_id = await self.authorize(
            actor_user_id, dataset_id, "write"
        )
        del dataset
        canonical_data = _as_uuid(data_id, "data id")
        return await self._translate(
            self.backend.update(cognee_user, cognee_dataset_id, canonical_data, data)
        )

    async def forget(self, actor_user_id: str, dataset_id: str, data_id: str | None = None) -> Any:
        dataset, cognee_user, cognee_dataset_id = await self.authorize(
            actor_user_id, dataset_id, "delete"
        )
        del dataset
        canonical_data = _as_uuid(data_id, "data id") if data_id is not None else None
        return await self._translate(
            self.backend.forget(cognee_user, cognee_dataset_id, canonical_data)
        )

    @staticmethod
    async def _translate(awaitable: Any) -> Any:
        try:
            return await awaitable
        except Exception as exc:
            if type(exc).__name__ == "PermissionDeniedError":
                raise ForbiddenError("Cognee denied the dataset operation") from exc
            raise


__all__ = [
    "CogneeAdapter",
    "CogneeBackend",
    "RealCogneeBackend",
    "configure_cognee_environment",
]
