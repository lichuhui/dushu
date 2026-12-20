"""Revocation receipt closes access, old sessions, paired devices, cache and evidence (US-08)."""

from __future__ import annotations

import pytest
from sqlalchemy import select

from app import auth
from app.collaboration import DeviceService, InvitationService
from app.errors import ForbiddenError, SessionInvalidError
from app.models import AuditEvent, Dataset, User
from tests.conftest import MEMBER_PASSWORD, make_member


def test_revocation_receipt_reports_each_status_separately_and_blocks_next_request(
    store, service, owner, dataset
):
    member = make_member(store, owner["user"].id, "revoked@dushu.test", "撤权成员")
    member_id = member["user"].id
    service.grant(owner["user"].id, dataset.id, member_id, role_template="collaborative")
    fresh = auth.authenticate(store, email="revoked@dushu.test", password=MEMBER_PASSWORD)
    assert auth.resolve_session(store, fresh.token).user.id == member_id
    service.cache_evidence(member_id, dataset.id, "k1", "evidence one")
    service.cache_evidence(member_id, dataset.id, "k2", "evidence two")
    assert service.get_cached_evidence(member_id, dataset.id, "k1") == "evidence one"

    with store.session() as db:
        user_before = db.get(User, member_id)
        dataset_before = db.get(Dataset, dataset.id)
        assert user_before is not None and dataset_before is not None
        version_before = user_before.permission_version
        acl_before = dataset_before.acl_version

    receipt = service.revoke_with_receipt(owner["user"].id, dataset.id, member_id)
    assert receipt["revoked"] is True
    assert receipt["new_access_blocked"] is True
    assert receipt["active_tasks_paused"] == 0
    assert receipt["cache_cleared"] >= 2
    assert receipt["sessions_revoked"] >= 1
    assert receipt["status"]["new_access"] == "blocked"
    assert receipt["status"]["cache"] == "cleared"
    assert "active_tasks" in receipt["status"]
    assert receipt["permission_version"] == version_before + 1
    assert receipt["dataset_acl_version"] == acl_before + 1

    with pytest.raises(ForbiddenError):
        service.authorize(member_id, dataset.id, "read")
    assert service.get_cached_evidence(member_id, dataset.id, "k1") is None
    assert service.get_cached_evidence(member_id, dataset.id, "k2") is None
    with pytest.raises(SessionInvalidError):
        auth.resolve_session(store, fresh.token)

    duplicate = service.revoke_with_receipt(owner["user"].id, dataset.id, member_id)
    assert duplicate["revoked"] is False
    assert duplicate["status"]["new_access"] == "already_denied"

    # Regrant issues new access but the old revoked session and old evidence stay dead.
    service.grant(owner["user"].id, dataset.id, member_id, role_template="read_only")
    with pytest.raises(SessionInvalidError):
        auth.resolve_session(store, fresh.token)
    assert service.get_cached_evidence(member_id, dataset.id, "k1") is None
    new_session = auth.authenticate(store, email="revoked@dushu.test", password=MEMBER_PASSWORD)
    assert auth.resolve_session(store, new_session.token).user.id == member_id
    assert service.authorize(member_id, dataset.id, "read").id == dataset.id


def test_old_paired_device_session_is_invalidated_by_permission_change(
    store, service, owner, dataset
):
    member = make_member(store, owner["user"].id, "device-old@dushu.test", "设备成员")
    inviter = InvitationService(store)
    pairing = inviter.create_invitation(
        owner["user"].id, email="device-old@dushu.test", kind="device_pairing"
    )
    accepted = inviter.accept_invitation(
        pairing["invite_code"], password=MEMBER_PASSWORD, device_name="旧设备"
    )
    device_token = accepted["device"]["device_token"]
    devices = DeviceService(store)
    assert devices.resolve_device_token(device_token).user_id == member["user"].id

    service.grant(owner["user"].id, dataset.id, member["user"].id, role_template="read_only")
    with pytest.raises(SessionInvalidError):
        devices.resolve_device_token(device_token)
    # Revoking access again keeps the old device token invalid; no cached evidence survives.
    service.cache_evidence(member["user"].id, dataset.id, "cache", "value")
    receipt = service.revoke_with_receipt(owner["user"].id, dataset.id, member["user"].id)
    assert receipt["new_access_blocked"] is True
    assert service.get_cached_evidence(member["user"].id, dataset.id, "cache") is None
    with pytest.raises(SessionInvalidError):
        devices.resolve_device_token(device_token)


def test_revocation_audit_contains_only_metadata_not_evidence(store, service, owner, dataset):
    member = make_member(store, owner["user"].id, "audit@dushu.test", "审计成员")
    service.grant(owner["user"].id, dataset.id, member["user"].id, role_template="read_only")
    service.cache_evidence(member["user"].id, dataset.id, "sensitive-query", "private body text")
    service.revoke_with_receipt(owner["user"].id, dataset.id, member["user"].id)
    with store.session() as db:
        events = list(db.scalars(select(AuditEvent).where(AuditEvent.action == "acl.revoke")).all())
        assert events
        detail = str(events[-1].detail)
        assert "private body text" not in detail
        assert "sensitive-query" not in detail
        assert "new_access_blocked" in detail or "status" in detail
