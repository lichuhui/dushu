"""Application ACL matrix and versioning (COL-004..COL-008, TASK-001) without UI checks."""

from __future__ import annotations

import uuid

import pytest
from sqlalchemy import select

from app import auth
from app.errors import ForbiddenError, NotFoundError, UnauthorizedError, ValidationError
from app.models import AuditEvent, Dataset, User
from app.permissions import ALL_PERMISSIONS, ROLE_TEMPLATES, canonical_uuid
from app.storage import record_audit
from tests.conftest import make_member


def _member(store, owner, email: str, name: str):
    return make_member(store, owner["user"].id, email, name)


def _ai(store, owner, name: str):
    return auth.create_ai_identity(store, actor_user_id=owner["user"].id, display_name=name)


def _permission_version(store, user_id: str) -> int:
    with store.session() as db:
        user = db.get(User, user_id)
        assert user is not None
        return user.permission_version


def _acl_version(store, dataset_id: str) -> int:
    with store.session() as db:
        dataset = db.get(Dataset, dataset_id)
        assert dataset is not None
        return dataset.acl_version


def test_owner_has_full_control_and_private_dataset_denies_everyone_else(
    store, service, owner, dataset
):
    assert service.effective_permissions(owner["user"].id, dataset.id) == ALL_PERMISSIONS
    for permission in ALL_PERMISSIONS:
        assert service.authorize(owner["user"].id, dataset.id, permission).id == dataset.id

    member = _member(store, owner, "member@dushu.test", "成员")
    assert service.effective_permissions(member["user"].id, dataset.id) == frozenset()
    with pytest.raises(ForbiddenError):
        service.authorize(member["user"].id, dataset.id, "read")
    assert service.list_authorized_datasets(member["user"].id) == []


def test_collaborative_template_grants_read_write_but_denies_delete_and_share(
    store, service, owner, dataset
):
    member = _member(store, owner, "collab@dushu.test", "协作助理")
    service.grant(owner["user"].id, dataset.id, member["user"].id, role_template="collaborative")

    permissions = service.effective_permissions(member["user"].id, dataset.id)
    assert permissions == frozenset({"read", "write"})
    assert service.authorize(member["user"].id, dataset.id, "read")
    assert service.authorize(member["user"].id, dataset.id, "write")
    for denied in ("delete", "share"):
        with pytest.raises(ForbiddenError):
            service.authorize(member["user"].id, dataset.id, denied)
    # A collaborative member cannot re-share the dataset.
    other = _member(store, owner, "other@dushu.test", "另一成员")
    with pytest.raises(ForbiddenError):
        service.grant(member["user"].id, dataset.id, other["user"].id, role_template="read_only")


def test_read_only_template_and_submit_inbox_model(store, service, owner, project, dataset):
    read_only = _member(store, owner, "reader@dushu.test", "只读成员")
    service.grant(owner["user"].id, dataset.id, read_only["user"].id, role_template="read_only")
    assert service.effective_permissions(read_only["user"].id, dataset.id) == frozenset({"read"})
    for denied in ("write", "delete", "share"):
        with pytest.raises(ForbiddenError):
            service.authorize(read_only["user"].id, dataset.id, denied)

    submit = _member(store, owner, "submit@dushu.test", "投稿助理")
    inbox = service.create_dataset(
        owner["user"].id, project_id=project.id, display_name="投稿收件箱", is_inbox=True
    )
    service.grant(owner["user"].id, dataset.id, submit["user"].id, role_template="submit")
    service.grant(owner["user"].id, inbox.id, submit["user"].id, permissions=["read", "write"])
    assert service.effective_permissions(submit["user"].id, dataset.id) == frozenset({"read"})
    with pytest.raises(ForbiddenError):
        service.authorize(submit["user"].id, dataset.id, "write")
    assert service.effective_permissions(submit["user"].id, inbox.id) == frozenset(
        {"read", "write"}
    )
    assert service.authorize(submit["user"].id, inbox.id, "write")
    with pytest.raises(ForbiddenError):
        service.authorize(submit["user"].id, inbox.id, "delete")


def test_ai_identity_only_receives_explicit_task_scoped_read_write(store, service, owner, dataset):
    ai = _ai(store, owner, "任务助理")
    assert service.effective_permissions(ai.id, dataset.id) == frozenset()
    with pytest.raises(ForbiddenError):
        service.authorize(ai.id, dataset.id, "read")

    service.grant(owner["user"].id, dataset.id, ai.id, permissions=["read", "write"])
    assert service.effective_permissions(ai.id, dataset.id) == frozenset({"read", "write"})

    with pytest.raises(ForbiddenError):
        service.grant(owner["user"].id, dataset.id, ai.id, permissions=["delete"])
    with pytest.raises(ForbiddenError):
        service.grant(owner["user"].id, dataset.id, ai.id, permissions=["share"])
    with pytest.raises(ForbiddenError):
        service.grant(owner["user"].id, dataset.id, ai.id, role_template="collaborative")
    with pytest.raises(ValidationError):
        service.grant(owner["user"].id, dataset.id, ai.id, role_template="ai")


def test_unknown_role_template_and_unknown_permission_are_rejected(store, service, owner, dataset):
    member = _member(store, owner, "m@dushu.test", "成员")
    with pytest.raises(ValidationError):
        service.grant(owner["user"].id, dataset.id, member["user"].id, role_template="superadmin")
    with pytest.raises(ValidationError):
        service.grant(owner["user"].id, dataset.id, member["user"].id, role_template="owner")
    with pytest.raises(ValidationError):
        service.grant(owner["user"].id, dataset.id, member["user"].id, permissions=["read", "fly"])
    with pytest.raises(ValidationError):
        service.authorize(owner["user"].id, dataset.id, "fly")


def test_dataset_is_resolved_only_by_uuid_never_by_display_name(store, service, owner, dataset):
    assert canonical_uuid(dataset.id) == dataset.id
    with pytest.raises(ValidationError, match="UUID"):
        canonical_uuid(dataset.display_name)
    with pytest.raises(ValidationError):
        service.authorize(owner["user"].id, dataset.display_name, "read")
    with pytest.raises(NotFoundError):
        service.authorize(owner["user"].id, str(uuid.uuid4()), "read")
    # A different dataset with the same display name in another project/owner context is a
    # distinct UUID; authorization never picks one by name.
    project_two = service.create_project(owner["user"].id, "第二项目")
    same_name = service.create_dataset(
        owner["user"].id, project_id=project_two.id, display_name="项目资料"
    )
    assert same_name.id != dataset.id
    # Cognee mappings are assigned only when each dataset is provisioned; never by name.
    assert dataset.cognee_dataset_id is None and same_name.cognee_dataset_id is None


def test_acl_mutation_bumps_versions_and_is_idempotent(store, service, owner, dataset):
    member = _member(store, owner, "m@dushu.test", "成员")
    user_version_before = _permission_version(store, member["user"].id)
    dataset_version_before = _acl_version(store, dataset.id)

    service.grant(owner["user"].id, dataset.id, member["user"].id, role_template="read_only")
    after_grant_user = _permission_version(store, member["user"].id)
    after_grant_dataset = _acl_version(store, dataset.id)
    assert after_grant_user == user_version_before + 1
    assert after_grant_dataset == dataset_version_before + 1

    # Re-granting the same role is still a mutation of the ACL row (upsert, no duplicate).
    service.grant(owner["user"].id, dataset.id, member["user"].id, role_template="read_only")
    assert _permission_version(store, member["user"].id) == after_grant_user + 1
    assert _acl_version(store, dataset.id) == after_grant_dataset + 1
    assert service.list_authorized_datasets(member["user"].id)[0].id == dataset.id

    # Updating the template replaces permissions rather than merging them.
    service.grant(owner["user"].id, dataset.id, member["user"].id, role_template="collaborative")
    assert service.effective_permissions(member["user"].id, dataset.id) == frozenset(
        {"read", "write"}
    )


def test_only_share_holders_may_grant_or_revoke_and_owner_cannot_be_targeted(
    store, service, owner, dataset
):
    member = _member(store, owner, "m@dushu.test", "成员")
    with pytest.raises(ForbiddenError):
        service.grant(member["user"].id, dataset.id, owner["user"].id, permissions=["read"])
    other = _member(store, owner, "o@dushu.test", "其他")
    with pytest.raises(ForbiddenError):
        service.grant(member["user"].id, dataset.id, other["user"].id, role_template="read_only")
    with pytest.raises(ForbiddenError):
        service.revoke(member["user"].id, dataset.id, owner["user"].id)


def test_service_requires_real_active_user_context(store, service, dataset):
    with pytest.raises(UnauthorizedError):
        service.authorize("", dataset.id, "read")
    with pytest.raises(UnauthorizedError):
        service.authorize("no-such-user", dataset.id, "read")
    with pytest.raises(UnauthorizedError):
        service.grant("", dataset.id, "no-such-user", role_template="read_only")


def test_audit_trail_is_redacted_and_appends_denials(store, service, owner, dataset):
    member = _member(store, owner, "m@dushu.test", "成员")
    service.grant(owner["user"].id, dataset.id, member["user"].id, role_template="read_only")
    with pytest.raises(ForbiddenError):
        service.authorize(member["user"].id, dataset.id, "delete")
    service.revoke(owner["user"].id, dataset.id, member["user"].id)
    with store.session() as db:
        record_audit(
            db,
            actor_user_id=owner["user"].id,
            action="audit.probe",
            target_type="dataset",
            target_id=dataset.id,
            detail={"content": "must never be stored", "dataset_id": dataset.id},
        )
    with store.session() as db:
        events = db.scalars(select(AuditEvent).order_by(AuditEvent.created_at, AuditEvent.id)).all()
        actions = [event.action for event in events]
        assert "acl.grant" in actions
        assert "acl.deny" in actions
        assert "acl.revoke" in actions
        probe = next(event for event in events if event.action == "audit.probe")
        assert probe.detail == {"dataset_id": dataset.id}
        assert "must never be stored" not in str([event.detail for event in events])


def test_role_templates_are_only_templates(store, service, owner, dataset):
    # A collaborative role label never grants extra powers; the stored ACL row does.
    assert ROLE_TEMPLATES["collaborative"] == frozenset({"read", "write"})
    member = _member(store, owner, "m@dushu.test", "成员")
    service.grant(owner["user"].id, dataset.id, member["user"].id, role_template="collaborative")
    assert "delete" not in service.effective_permissions(member["user"].id, dataset.id)
    assert "share" not in service.effective_permissions(member["user"].id, dataset.id)
