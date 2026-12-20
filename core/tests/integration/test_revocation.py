"""Revocation evidence against the real persisted metadata store (US-08, COL-008, SEC-004)."""

from __future__ import annotations

import pytest
from sqlalchemy import select

from app import auth
from app.errors import ForbiddenError, SessionInvalidError
from app.models import AuditEvent, Dataset, User
from tests.conftest import make_member


def test_revocation_blocks_next_request_old_session_and_cached_evidence(
    store, service, owner, dataset
):
    member = make_member(store, owner["user"].id, "collab@dushu.test", "协作助理")
    member_id = member["user"].id
    service.grant(owner["user"].id, dataset.id, member_id, role_template="collaborative")

    # The grant revoked pre-grant sessions; authenticate again for a live session.
    fresh = auth.authenticate(store, email="collab@dushu.test", password="Member-passphrase-2026!")
    context = auth.resolve_session(store, fresh.token)
    assert context.user.permission_version == 2
    assert service.authorize(member_id, dataset.id, "read")

    service.cache_evidence(member_id, dataset.id, "q:summary", {"answer": "sourced evidence"})
    assert service.get_cached_evidence(member_id, dataset.id, "q:summary") == {
        "answer": "sourced evidence"
    }

    with store.session() as db:
        dataset_before = db.get(Dataset, dataset.id)
        user_before = db.get(User, member_id)
        assert dataset_before is not None and user_before is not None
        acl_before = dataset_before.acl_version
        version_before = user_before.permission_version

    assert service.revoke(owner["user"].id, dataset.id, member_id) is True

    # 1. Next request is denied, including for cached evidence.
    with pytest.raises(ForbiddenError):
        service.authorize(member_id, dataset.id, "read")
    assert service.get_cached_evidence(member_id, dataset.id, "q:summary") is None
    with pytest.raises(ForbiddenError):
        service.cache_evidence(member_id, dataset.id, "q:new", "value")

    # 2. The old session is invalid immediately.
    with pytest.raises(SessionInvalidError):
        auth.resolve_session(store, fresh.token)

    # 3. Versions advanced exactly once for the revocation.
    with store.session() as db:
        dataset_after = db.get(Dataset, dataset.id)
        user_after = db.get(User, member_id)
        assert dataset_after is not None and user_after is not None
        assert dataset_after.acl_version == acl_before + 1
        assert user_after.permission_version == version_before + 1

    # 4. A newly authenticated session exists but still cannot read the revoked dataset.
    relogin = auth.authenticate(
        store, email="collab@dushu.test", password="Member-passphrase-2026!"
    )
    assert auth.resolve_session(store, relogin.token).user.id == member_id
    with pytest.raises(ForbiddenError):
        service.authorize(member_id, dataset.id, "read")
    assert service.list_authorized_datasets(member_id) == []

    # 5. Audit records the mutation without content bodies.
    with store.session() as db:
        actions = [event.action for event in db.scalars(select(AuditEvent)).all()]
        assert "acl.revoke" in actions
        revoke_event = db.scalars(
            select(AuditEvent).where(AuditEvent.action == "acl.revoke")
        ).first()
        assert revoke_event is not None
        assert revoke_event.target_id == dataset.id
        assert "sourced evidence" not in str(revoke_event.detail)


def test_revocation_is_idempotent_and_regrant_requires_new_session(store, service, owner, dataset):
    member = make_member(store, owner["user"].id, "m@dushu.test", "成员")
    member_id = member["user"].id
    service.grant(owner["user"].id, dataset.id, member_id, role_template="read_only")
    service.revoke(owner["user"].id, dataset.id, member_id)
    with store.session() as db:
        user = db.get(User, member_id)
        assert user is not None
        frozen_version = user.permission_version
        dataset_row = db.get(Dataset, dataset.id)
        assert dataset_row is not None
        frozen_acl = dataset_row.acl_version
    assert service.revoke(owner["user"].id, dataset.id, member_id) is False
    with store.session() as db:
        user = db.get(User, member_id)
        dataset_row = db.get(Dataset, dataset.id)
        assert user is not None and dataset_row is not None
        assert user.permission_version == frozen_version
        assert dataset_row.acl_version == frozen_acl

    service.grant(owner["user"].id, dataset.id, member_id, role_template="read_only")
    with pytest.raises(SessionInvalidError):
        auth.resolve_session(store, member["token"].token)
    new_token = auth.authenticate(store, email="m@dushu.test", password="Member-passphrase-2026!")
    assert service.authorize(member_id, dataset.id, "read").id == dataset.id
    assert auth.resolve_session(store, new_token.token).user.id == member_id


def test_acl_change_invalidates_cached_evidence_even_on_permission_downgrade(
    store, service, owner, dataset
):
    member = make_member(store, owner["user"].id, "collab@dushu.test", "协作助理")
    member_id = member["user"].id
    service.grant(owner["user"].id, dataset.id, member_id, role_template="collaborative")
    live = auth.authenticate(store, email="collab@dushu.test", password="Member-passphrase-2026!")
    service.cache_evidence(member_id, dataset.id, "k", "evidence")
    assert service.get_cached_evidence(member_id, dataset.id, "k") == "evidence"

    service.grant(owner["user"].id, dataset.id, member_id, role_template="read_only")
    assert service.get_cached_evidence(member_id, dataset.id, "k") is None
    with pytest.raises(SessionInvalidError):
        auth.resolve_session(store, live.token)
    assert service.effective_permissions(member_id, dataset.id) == frozenset({"read"})
    with pytest.raises(ForbiddenError):
        service.authorize(member_id, dataset.id, "write")
