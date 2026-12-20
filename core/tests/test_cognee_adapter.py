"""Unit boundary tests for the Cognee adapter using an injected fake backend."""

from __future__ import annotations

import asyncio
from types import SimpleNamespace
from uuid import NAMESPACE_URL, UUID, uuid4, uuid5

import pytest
from sqlalchemy import select

from app import auth
from app.cognee_adapter import CogneeAdapter, RealCogneeBackend
from app.errors import ConflictError, ForbiddenError, UnauthorizedError, ValidationError
from app.models import AuditEvent, Dataset
from app.permissions import PermissionService
from tests.conftest import MEMBER_PASSWORD, make_member


class FakeCogneeBackend:
    """In-memory stand-in; records every call to assert the security boundary."""

    def __init__(self) -> None:
        self.initialized = False
        self.users: dict[str, SimpleNamespace] = {}
        self.by_email: dict[str, str] = {}
        self.datasets: dict[str, SimpleNamespace] = {}
        self.acl: set[tuple[str, str, str]] = set()
        self.calls: list[tuple] = []
        self.fail_give = False
        self.fail_revoke = False

    async def initialize(self) -> None:
        self.initialized = True

    async def create_user(self, email: str, *, parent_user_id: UUID | None) -> SimpleNamespace:
        if email in self.by_email:
            return self.users[self.by_email[email]]
        user = SimpleNamespace(
            id=uuid4(), email=email, parent_user_id=parent_user_id, tenant_id=uuid4()
        )
        self.users[str(user.id)] = user
        self.by_email[email] = str(user.id)
        self.calls.append(("create_user", email, parent_user_id))
        return user

    async def get_user(self, user_id: UUID) -> SimpleNamespace:
        return self.users[str(user_id)]

    async def create_authorized_dataset(self, name: str, user: SimpleNamespace) -> SimpleNamespace:
        if user is None:
            raise AssertionError("explicit user required")
        dataset_id = uuid5(NAMESPACE_URL, f"{name}|{user.id}")
        dataset = SimpleNamespace(id=dataset_id, name=name, owner_id=user.id)
        self.datasets[str(dataset_id)] = dataset
        for permission in ("read", "write", "delete", "share"):
            self.acl.add((str(user.id), str(dataset_id), permission))
            if getattr(user, "parent_user_id", None) is not None:
                self.acl.add((str(user.parent_user_id), str(dataset_id), permission))
        self.calls.append(("create_authorized_dataset", name, str(user.id), str(dataset_id)))
        return dataset

    async def get_authorized_dataset(
        self, user: SimpleNamespace, dataset_id: UUID, permission: str
    ) -> SimpleNamespace | None:
        if user is None:
            raise AssertionError("explicit user required")
        if str(dataset_id) not in self.datasets:
            return None
        key = (str(user.id), str(dataset_id), permission)
        return self.datasets[str(dataset_id)] if key in self.acl else None

    async def has_permission(
        self, user: SimpleNamespace, dataset_id: UUID, permission: str
    ) -> bool:
        if user is None:
            raise AssertionError("explicit user required")
        return (str(user.id), str(dataset_id), permission) in self.acl

    async def give_permission(
        self, user: SimpleNamespace, dataset_id: UUID, permission: str
    ) -> None:
        if user is None:
            raise AssertionError("explicit user required")
        if self.fail_give:
            raise RuntimeError("simulated Cognee ACL failure")
        self.acl.add((str(user.id), str(dataset_id), permission))

    async def revoke_permission(
        self, user: SimpleNamespace, dataset_id: UUID, permission: str
    ) -> None:
        if user is None:
            raise AssertionError("explicit user required")
        if self.fail_revoke:
            raise RuntimeError("simulated Cognee ACL failure")
        self.acl.discard((str(user.id), str(dataset_id), permission))

    async def remember(
        self, user: SimpleNamespace, dataset_id: UUID, data, session_id: str | None
    ) -> dict:
        assert user is not None
        self.calls.append(("remember", str(user.id), str(dataset_id), session_id, data))
        return {"operation": "remember", "session_id": session_id}

    async def recall(self, user: SimpleNamespace, dataset_id: UUID, query_text: str) -> dict:
        assert user is not None
        self.calls.append(("recall", str(user.id), str(dataset_id), query_text))
        return {"operation": "recall", "context_only": True}

    async def improve(self, user: SimpleNamespace, dataset_id: UUID) -> dict:
        assert user is not None
        self.calls.append(("improve", str(user.id), str(dataset_id)))
        return {"operation": "improve"}

    async def update(self, user: SimpleNamespace, dataset_id: UUID, data_id: UUID, data) -> dict:
        assert user is not None
        self.calls.append(("update", str(user.id), str(dataset_id), str(data_id), data))
        return {"operation": "update"}

    async def forget(self, user: SimpleNamespace, dataset_id: UUID, data_id: UUID | None) -> dict:
        assert user is not None
        self.calls.append(("forget", str(user.id), str(dataset_id), str(data_id), True))
        return {"operation": "forget"}


@pytest.fixture
def fake() -> FakeCogneeBackend:
    return FakeCogneeBackend()


@pytest.fixture
def adapter(store, service: PermissionService, fake: FakeCogneeBackend) -> CogneeAdapter:
    return CogneeAdapter(store, service, backend=fake)


def _op_names(fake: FakeCogneeBackend) -> list[str]:
    return [call[0] for call in fake.calls]


def _dataset_row(store, dataset_id: str) -> Dataset:
    with store.session() as db:
        row = db.get(Dataset, dataset_id)
        assert row is not None
        return row


def test_provision_dataset_maps_real_cognee_id_and_is_idempotent(
    store, service, adapter, fake, owner, dataset
):
    owner_id = owner["user"].id
    member = make_member(store, owner_id, "member@dushu.test", "成员")["user"]
    with pytest.raises(ConflictError):
        asyncio.run(adapter.has_cognee_permission(owner_id, dataset.id, "read"))
    with pytest.raises(ForbiddenError):
        asyncio.run(adapter.provision_dataset(member.id, dataset.id))

    cognee_id = asyncio.run(adapter.provision_dataset(owner_id, dataset.id))
    assert str(UUID(cognee_id)) != dataset.id
    assert _dataset_row(store, dataset.id).cognee_dataset_id == cognee_id
    owner_cognee = str(fake.by_email[owner["user"].email])
    assert (owner_cognee, cognee_id, "read") in fake.acl
    assert (owner_cognee, cognee_id, "write") in fake.acl
    assert (owner_cognee, cognee_id, "delete") in fake.acl
    assert (owner_cognee, cognee_id, "share") in fake.acl
    calls_before = list(fake.calls)

    again = asyncio.run(adapter.provision_dataset(owner_id, dataset.id))
    assert again == cognee_id
    assert fake.calls == calls_before

    with store.session() as db:
        actions = [row.action for row in db.scalars(select(AuditEvent))]
    assert "cognee.identity.provision" in actions
    assert "cognee.dataset.provision" in actions


def test_ai_identity_uses_human_parent_and_only_explicit_limited_acl(
    store, service, adapter, fake, owner, dataset
):
    owner_user = owner["user"]
    owner_cognee = asyncio.run(adapter.ensure_cognee_user(owner_user.id))
    assert str(owner_cognee.id) == fake.by_email[owner_user.email]

    ai = auth.create_ai_identity(store, actor_user_id=owner_user.id, display_name="研究助手")
    ai_cognee = asyncio.run(adapter.ensure_cognee_user(ai.id))
    assert str(ai_cognee.parent_user_id) == str(owner_cognee.id)
    assert (fake.by_email[ai.email], str(ai_cognee.parent_user_id)) == (
        str(ai_cognee.id),
        str(owner_cognee.id),
    )
    assert any(
        call[0] == "create_user" and call[1] == ai.email and call[2] == UUID(str(owner_cognee.id))
        for call in fake.calls
    )

    cognee_id = asyncio.run(adapter.provision_dataset(owner_user.id, dataset.id))
    # The AI identity has no implicit access, even though its parent owns the dataset.
    assert not asyncio.run(adapter.has_cognee_permission(ai.id, dataset.id, "read"))
    with pytest.raises(ForbiddenError):
        asyncio.run(adapter.remember(ai.id, dataset.id, "任务输入"))

    granted = asyncio.run(
        adapter.grant(owner_user.id, dataset.id, ai.id, permissions=["read", "write"])
    )
    assert granted == ["read", "write"]
    assert (str(ai_cognee.id), cognee_id, "read") in fake.acl
    assert (str(ai_cognee.id), cognee_id, "write") in fake.acl
    assert (str(ai_cognee.id), cognee_id, "delete") not in fake.acl
    assert (str(ai_cognee.id), cognee_id, "share") not in fake.acl
    asyncio.run(adapter.remember(ai.id, dataset.id, "任务输入"))
    asyncio.run(adapter.recall(ai.id, dataset.id, "总结一下"))
    with pytest.raises(ForbiddenError):
        asyncio.run(adapter.forget(ai.id, dataset.id))
    with pytest.raises(ForbiddenError):
        asyncio.run(adapter.grant(owner_user.id, dataset.id, ai.id, permissions=["delete"]))


def test_operations_pass_explicit_user_and_dataset_ids_and_authorize_first(
    store, service, adapter, fake, owner, dataset
):
    owner_id = owner["user"].id
    member = make_member(store, owner_id, "bob@dushu.test", "成员")["user"]
    member_cognee = asyncio.run(adapter.ensure_cognee_user(member.id))
    cognee_id = asyncio.run(adapter.provision_dataset(owner_id, dataset.id))
    owner_cognee = asyncio.run(adapter.ensure_cognee_user(owner_id))

    permanent = asyncio.run(adapter.remember(owner_id, dataset.id, "永久内容"))
    assert permanent["operation"] == "remember"
    assert fake.calls[-1] == (
        "remember",
        str(owner_cognee.id),
        cognee_id,
        None,
        "永久内容",
    )
    session = asyncio.run(
        adapter.remember(owner_id, dataset.id, "会话内容", session_id="session-1")
    )
    assert session["session_id"] == "session-1"
    assert fake.calls[-1][3] == "session-1"

    assert asyncio.run(adapter.recall(owner_id, dataset.id, "问题"))["context_only"] is True
    assert fake.calls[-1] == ("recall", str(owner_cognee.id), cognee_id, "问题")
    asyncio.run(adapter.improve(owner_id, dataset.id))
    assert fake.calls[-1] == ("improve", str(owner_cognee.id), cognee_id)
    data_id = str(uuid4())
    asyncio.run(adapter.update(owner_id, dataset.id, data_id, "新版内容"))
    assert fake.calls[-1] == ("update", str(owner_cognee.id), cognee_id, data_id, "新版内容")
    asyncio.run(adapter.forget(owner_id, dataset.id, data_id))
    assert fake.calls[-1] == ("forget", str(owner_cognee.id), cognee_id, data_id, True)
    asyncio.run(adapter.forget(owner_id, dataset.id))
    assert fake.calls[-1] == ("forget", str(owner_cognee.id), cognee_id, "None", True)

    calls_before = list(fake.calls)
    with pytest.raises(ForbiddenError):
        asyncio.run(adapter.recall(member.id, dataset.id, "偷看"))
    with pytest.raises(ForbiddenError):
        asyncio.run(adapter.remember(member.id, dataset.id, "偷写"))
    with pytest.raises(ForbiddenError):
        asyncio.run(adapter.forget(member.id, dataset.id))
    assert fake.calls == calls_before

    asyncio.run(adapter.grant(owner_id, dataset.id, member.id, role_template="collaborative"))
    asyncio.run(adapter.recall(member.id, dataset.id, "按授权读取"))
    assert fake.calls[-1] == ("recall", str(member_cognee.id), cognee_id, "按授权读取")
    asyncio.run(adapter.remember(member.id, dataset.id, "按授权写入"))
    asyncio.run(adapter.improve(member.id, dataset.id))
    with pytest.raises(ForbiddenError):
        asyncio.run(adapter.forget(member.id, dataset.id))

    asyncio.run(adapter.grant(owner_id, dataset.id, member.id, role_template="read_only"))
    calls_before = list(fake.calls)
    with pytest.raises(ForbiddenError):
        asyncio.run(adapter.remember(member.id, dataset.id, "降级后写入"))
    asyncio.run(adapter.recall(member.id, dataset.id, "降级后读取"))
    assert len(fake.calls) == len(calls_before) + 1

    with pytest.raises(UnauthorizedError):
        asyncio.run(adapter.recall("", dataset.id, "匿名"))
    with pytest.raises(UnauthorizedError):
        asyncio.run(adapter.recall("no-such-user", dataset.id, "匿名"))


def test_grant_revoke_mirror_real_acl_and_rollback_on_mirror_failure(
    store, service, adapter, fake, owner, dataset
):
    owner_id = owner["user"].id
    member = make_member(store, owner_id, "carol@dushu.test", "成员")["user"]
    other = make_member(store, owner_id, "dave@dushu.test", "成员二")["user"]
    cognee_id = asyncio.run(adapter.provision_dataset(owner_id, dataset.id))
    member_cognee = str(asyncio.run(adapter.ensure_cognee_user(member.id)).id)
    other_cognee = str(asyncio.run(adapter.ensure_cognee_user(other.id)).id)

    assert asyncio.run(
        adapter.grant(owner_id, dataset.id, member.id, role_template="collaborative")
    ) == ["read", "write"]
    assert (member_cognee, cognee_id, "read") in fake.acl
    assert (member_cognee, cognee_id, "write") in fake.acl
    assert (member_cognee, cognee_id, "delete") not in fake.acl

    assert asyncio.run(
        adapter.grant(owner_id, dataset.id, member.id, role_template="read_only")
    ) == ["read"]
    assert (member_cognee, cognee_id, "read") in fake.acl
    assert (member_cognee, cognee_id, "write") not in fake.acl

    assert asyncio.run(adapter.revoke(owner_id, dataset.id, member.id)) is True
    assert (member_cognee, cognee_id, "read") not in fake.acl
    assert service.effective_permissions(member.id, dataset.id) == frozenset()
    assert asyncio.run(adapter.revoke(owner_id, dataset.id, member.id)) is False

    asyncio.run(adapter.grant(owner_id, dataset.id, member.id, role_template="read_only"))
    fake.fail_give = True
    with pytest.raises(ConflictError):
        asyncio.run(adapter.grant(owner_id, dataset.id, other.id, role_template="read_only"))
    assert service.effective_permissions(other.id, dataset.id) == frozenset()
    assert (other_cognee, cognee_id, "read") not in fake.acl
    fake.fail_give = False

    fake.fail_revoke = True
    with pytest.raises(ConflictError):
        asyncio.run(adapter.revoke(owner_id, dataset.id, member.id))
    # The application decision is fail-closed even if the Cognee mirror failed.
    assert service.effective_permissions(member.id, dataset.id) == frozenset()


def test_real_backend_rejects_missing_user_bad_permissions_and_display_names(
    adapter, fake, owner, dataset
):
    backend = RealCogneeBackend()
    with pytest.raises(UnauthorizedError):
        backend._require_user(None)
    with pytest.raises(ValidationError):
        backend._permission_name("admin")
    owner_id = owner["user"].id
    asyncio.run(adapter.provision_dataset(owner_id, dataset.id))
    calls_before = list(fake.calls)
    with pytest.raises(ValidationError):
        asyncio.run(adapter.recall(owner_id, dataset.display_name, "显示名不是 ID"))
    with pytest.raises(ValidationError):
        asyncio.run(adapter.authorize(owner_id, dataset.id, "admin"))
    assert fake.calls == calls_before


def test_member_password_login_identity_remains_independent(store, adapter, fake, owner, dataset):
    owner_id = owner["user"].id
    member = auth.create_member(
        store,
        actor_user_id=owner_id,
        email="eve@dushu.test",
        password=MEMBER_PASSWORD,
        display_name="独立成员",
    )
    asyncio.run(adapter.provision_dataset(owner_id, dataset.id))
    asyncio.run(adapter.ensure_cognee_user(member.id))
    # The Cognee account for a human member is passwordless and distinct from the owner.
    created = [c for c in fake.calls if c[0] == "create_user"]
    assert any(c[1] == "eve@dushu.test" for c in created)
    assert len({fake.by_email[owner["user"].email], fake.by_email["eve@dushu.test"]}) == 2
    # Owner identity mapping is stable.
    again = asyncio.run(adapter.ensure_cognee_user(owner_id))
    assert str(again.id) == fake.by_email[owner["user"].email]
