"""Real Cognee 1.6.16 ACL evidence for Step 03 (Step 03b, COL-001/002/004/005/006/007/008)."""

from __future__ import annotations

import asyncio
from uuid import UUID

import pytest

from app import auth
from app.cognee_adapter import CogneeAdapter, RealCogneeBackend
from app.cognee_config import configure_cognee_environment
from app.errors import (
    ForbiddenError,
    SessionInvalidError,
    UnauthorizedError,
    ValidationError,
)
from app.models import Dataset
from app.permissions import PermissionService
from app.storage import MetadataStore
from tests.conftest import MEMBER_PASSWORD, OWNER_EMAIL, OWNER_PASSWORD

CACHE_SECRET = "仅授权时可见的证据-绝密-6f1c9a"


def test_real_cognee_role_acl_matrix_shared_dataset_id_and_revocation(tmp_path):
    data_dir = tmp_path / "runtime"
    configure_cognee_environment(data_dir)
    store = MetadataStore(data_dir=tmp_path / "core-data")
    try:
        service = PermissionService(store)
        owner = auth.bootstrap_owner(
            store, email=OWNER_EMAIL, password=OWNER_PASSWORD, display_name="所有者"
        )
        owner_token = auth.authenticate(store, email=OWNER_EMAIL, password=OWNER_PASSWORD)
        assert owner_token.user_id == owner.id
        project = service.create_project(owner.id, "项目")
        dataset = service.create_dataset(owner.id, project_id=project.id, display_name="共享资料")
        private = service.create_dataset(
            owner.id, project_id=project.id, display_name="私有资料", is_private=True
        )

        collab = auth.create_member(
            store,
            actor_user_id=owner.id,
            email="collab@dushu.test",
            password=MEMBER_PASSWORD,
            display_name="协作成员",
        )
        submit = auth.create_member(
            store,
            actor_user_id=owner.id,
            email="submit@dushu.test",
            password=MEMBER_PASSWORD,
            display_name="提交成员",
        )
        reader = auth.create_member(
            store,
            actor_user_id=owner.id,
            email="reader@dushu.test",
            password=MEMBER_PASSWORD,
            display_name="只读成员",
        )
        ai = auth.create_ai_identity(store, actor_user_id=owner.id, display_name="任务助手")

        backend = RealCogneeBackend(data_dir=str(data_dir))
        adapter = CogneeAdapter(store, service, backend=backend)

        async def scenario() -> None:
            await adapter.initialize()
            # Lazy import: Cognee was configured before its first import in this process.
            from cognee.modules.data.methods import get_authorized_dataset
            from cognee.modules.users.exceptions import PermissionDeniedError

            async def denied(coro) -> bool:
                try:
                    await coro
                except PermissionDeniedError:
                    return True
                return False

            cognee_ds = await adapter.provision_dataset(owner.id, dataset.id)
            cognee_private = await adapter.provision_dataset(owner.id, private.id)
            assert UUID(cognee_ds) != UUID(dataset.id)
            assert cognee_ds != cognee_private
            with store.session() as db:
                row = db.get(Dataset, dataset.id)
                assert row is not None and row.cognee_dataset_id == cognee_ds

            owner_cognee = await adapter.ensure_cognee_user(owner.id)
            assert str(owner_cognee.id) == str(
                (await backend.get_user(UUID(str(owner_cognee.id)))).id
            )

            # Owner holds real Cognee ACLs on its own mapped dataset ID.
            for permission in ("read", "write", "delete", "share"):
                assert await adapter.has_cognee_permission(owner.id, dataset.id, permission) is True
            owned = await get_authorized_dataset(owner_cognee, UUID(cognee_ds), "read")
            assert owned is not None and str(owned.id) == cognee_ds

            # Default-user fallback is impossible: the backend and adapter reject missing users.
            with pytest.raises(UnauthorizedError):
                await backend.has_permission(None, UUID(cognee_ds), "read")
            with pytest.raises(UnauthorizedError):
                await backend.remember(None, UUID(cognee_ds), "数据", None)
            with pytest.raises(UnauthorizedError):
                await adapter.has_cognee_permission("", dataset.id, "read")

            # --- collaborative: read + write only; delete/share denied in the app and in Cognee.
            await adapter.grant(owner.id, dataset.id, collab.id, role_template="collaborative")
            assert await adapter.has_cognee_permission(collab.id, dataset.id, "read") is True
            assert await adapter.has_cognee_permission(collab.id, dataset.id, "write") is True
            assert await adapter.has_cognee_permission(collab.id, dataset.id, "delete") is False
            assert await adapter.has_cognee_permission(collab.id, dataset.id, "share") is False
            await adapter.authorize(collab.id, dataset.id, "read")
            await adapter.authorize(collab.id, dataset.id, "write")
            with pytest.raises(ForbiddenError):
                await adapter.authorize(collab.id, dataset.id, "delete")
            with pytest.raises(ForbiddenError):
                await adapter.authorize(collab.id, dataset.id, "share")
            with pytest.raises(ForbiddenError):
                await adapter.grant(collab.id, dataset.id, reader.id, role_template="read_only")
            assert await adapter.has_cognee_permission(reader.id, dataset.id, "read") is False

            # --- submit and read-only templates: read only.
            for target in (submit, reader):
                template = "submit" if target is submit else "read_only"
                await adapter.grant(owner.id, dataset.id, target.id, role_template=template)
                assert await adapter.has_cognee_permission(target.id, dataset.id, "read") is True
                assert await adapter.has_cognee_permission(target.id, dataset.id, "write") is False
                assert await adapter.has_cognee_permission(target.id, dataset.id, "delete") is False
                assert await adapter.has_cognee_permission(target.id, dataset.id, "share") is False
                await adapter.authorize(target.id, dataset.id, "read")
                with pytest.raises(ForbiddenError):
                    await adapter.authorize(target.id, dataset.id, "write")
                with pytest.raises(ForbiddenError):
                    await adapter.authorize(target.id, dataset.id, "delete")
                with pytest.raises(ForbiddenError):
                    await adapter.authorize(target.id, dataset.id, "share")

            # --- AI identity: no implicit access; only explicit read/write task grants.
            assert await adapter.has_cognee_permission(ai.id, dataset.id, "read") is False
            ai_cognee = await adapter.ensure_cognee_user(ai.id)
            assert str(ai_cognee.parent_user_id) == str(owner_cognee.id)
            await adapter.grant(owner.id, dataset.id, ai.id, permissions=["read", "write"])
            assert await adapter.has_cognee_permission(ai.id, dataset.id, "read") is True
            assert await adapter.has_cognee_permission(ai.id, dataset.id, "write") is True
            assert await adapter.has_cognee_permission(ai.id, dataset.id, "delete") is False
            assert await adapter.has_cognee_permission(ai.id, dataset.id, "share") is False
            with pytest.raises(ForbiddenError):
                await adapter.forget(ai.id, dataset.id)
            with pytest.raises(ForbiddenError):
                await adapter.grant(owner.id, dataset.id, ai.id, permissions=["delete"])

            # --- private dataset denial (application + real Cognee ACL), no name resolution.
            collab_cognee = await adapter.ensure_cognee_user(collab.id)
            with pytest.raises(ForbiddenError):
                await adapter.authorize(collab.id, private.id, "read")
            assert await adapter.has_cognee_permission(collab.id, private.id, "read") is False
            assert (
                await backend.has_permission(collab_cognee, UUID(cognee_private), "read") is False
            )
            assert await denied(get_authorized_dataset(collab_cognee, UUID(cognee_private), "read"))

            # --- shared dataset ID access: both users address the same Cognee dataset UUID.
            shared = await get_authorized_dataset(collab_cognee, UUID(cognee_ds), "read")
            assert shared is not None and str(shared.id) == cognee_ds
            assert await adapter.has_cognee_permission(collab.id, dataset.id, "read") is True
            with pytest.raises(ValidationError):
                await adapter.has_cognee_permission(collab.id, "共享资料", "read")

            # Live retrieval-cache evidence is available only while permission holds.
            service.cache_evidence(collab.id, dataset.id, "question-1", CACHE_SECRET)
            assert service.get_cached_evidence(collab.id, dataset.id, "question-1") is not None

            # A fresh login after the grant is required (grant bumps permission_version).
            collab_token = auth.authenticate(
                store, email="collab@dushu.test", password=MEMBER_PASSWORD
            )
            assert auth.resolve_session(store, collab_token.token).user.id == collab.id

            # --- revocation: real Cognee ACL removed, old session dead, cache gone.
            assert await adapter.revoke(owner.id, dataset.id, collab.id) is True
            assert await adapter.has_cognee_permission(collab.id, dataset.id, "read") is False
            assert await adapter.has_cognee_permission(collab.id, dataset.id, "write") is False
            assert await denied(get_authorized_dataset(collab_cognee, UUID(cognee_ds), "read"))
            with pytest.raises(ForbiddenError):
                await adapter.authorize(collab.id, dataset.id, "read")
            with pytest.raises(SessionInvalidError):
                auth.resolve_session(store, collab_token.token)
            assert service.get_cached_evidence(collab.id, dataset.id, "question-1") is None

            # Re-login still cannot read until explicitly re-granted.
            relogin = auth.authenticate(store, email="collab@dushu.test", password=MEMBER_PASSWORD)
            with pytest.raises(ForbiddenError):
                await adapter.authorize(collab.id, dataset.id, "read")
            await adapter.grant(owner.id, dataset.id, collab.id, role_template="read_only")
            assert await adapter.has_cognee_permission(collab.id, dataset.id, "read") is True
            assert await adapter.has_cognee_permission(collab.id, dataset.id, "write") is False
            await adapter.authorize(collab.id, dataset.id, "read")
            with pytest.raises(SessionInvalidError):
                auth.resolve_session(store, relogin.token)
            with pytest.raises(ForbiddenError):
                await adapter.authorize(collab.id, dataset.id, "write")

        asyncio.run(scenario())
    finally:
        store.close()

    # Cache evidence is memory-only; metadata, cache, logs and Cognee roots hold no plaintext.
    secret_bytes = CACHE_SECRET.encode("utf-8")
    roots = [
        tmp_path / "core-data",
        data_dir / "cognee" / "cache",
        data_dir / "cognee" / "logs",
        data_dir / "cognee" / "data",
        data_dir / "cognee" / "system",
    ]
    for root in roots:
        for path in root.rglob("*"):
            if path.is_file():
                assert secret_bytes not in path.read_bytes(), f"plaintext leaked into {path}"
