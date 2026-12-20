"""Invitation lifecycle and paired-device credential rules (Step 08)."""

from __future__ import annotations

from datetime import datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from app import auth
from app.collaboration import DeviceService, InvitationService, MemberService
from app.errors import (
    ConflictError,
    ForbiddenError,
    InvalidCredentialsError,
    InvitationExpiredError,
    InvitationRevokedError,
    InvitationUsedError,
    SessionInvalidError,
    UnauthorizedError,
    ValidationError,
)
from app.models import Dataset, Invitation
from app.runtime import LaunchConfig
from tests.conftest import MEMBER_PASSWORD, make_member


def test_invitation_is_one_time_revocable_expirable_and_grants_chosen_template(
    store, service, owner, dataset
):
    inviter = InvitationService(store)
    created = inviter.create_invitation(
        owner["user"].id,
        email="Invitee@Dushu.Test",
        display_name="受邀请成员",
        role_template="collaborative",
        dataset_id=dataset.id,
        ttl_hours=2,
    )
    assert created["invite_code"]
    assert created["email"] == "invitee@dushu.test"
    assert created["status"] == "active"
    assert created["role_template"] == "collaborative"
    listed = inviter.list_invitations(owner["user"].id)
    assert listed and "invite_code" not in listed[0]
    assert all("code" not in key for key in listed[0])

    accepted = inviter.accept_invitation(
        created["invite_code"], password=MEMBER_PASSWORD, device_name="书房笔记本"
    )
    assert accepted["status"] == "used"
    assert accepted["workspace"]["private_dataset_id"]
    assert accepted["workspace"]["inbox_dataset_id"]
    assert accepted["grants"][0]["permissions"] == ["read", "write"]
    assert accepted["device"]["device_token"]

    member_id = accepted["user"]["id"]
    with store.session() as db:
        private = db.get(Dataset, accepted["workspace"]["private_dataset_id"])
        inbox = db.get(Dataset, accepted["workspace"]["inbox_dataset_id"])
        assert private is not None and private.is_private and not private.is_inbox
        assert inbox is not None and inbox.is_inbox
        assert db.get(Invitation, created["id"]).status == "used"
    assert service.authorize(member_id, dataset.id, "read").id == dataset.id
    assert service.authorize(member_id, dataset.id, "write").id == dataset.id
    with pytest.raises(ForbiddenError):
        service.authorize(member_id, dataset.id, "delete")

    # One-time code cannot be reused.
    with pytest.raises(InvitationUsedError):
        inviter.accept_invitation(created["invite_code"], password=MEMBER_PASSWORD)
    # Used invitation cannot be revoked.
    with pytest.raises(ConflictError):
        inviter.revoke_invitation(owner["user"].id, created["id"])

    # Revoked code fails, expired code fails.
    revoked = inviter.create_invitation(owner["user"].id, email="rev@dushu.test")
    inviter.revoke_invitation(owner["user"].id, revoked["id"])
    with pytest.raises(InvitationRevokedError):
        inviter.accept_invitation(revoked["invite_code"], password=MEMBER_PASSWORD)

    expiring = inviter.create_invitation(owner["user"].id, email="exp@dushu.test", ttl_hours=1)
    with pytest.raises(InvitationExpiredError):
        inviter.accept_invitation(
            expiring["invite_code"],
            password=MEMBER_PASSWORD,
            now=datetime.fromisoformat(expiring["expires_at"]) + timedelta(hours=1),
        )
    with store.session() as db:
        assert db.get(Invitation, expiring["id"]).status == "expired"


def test_invitation_validation_and_owner_only_controls(store, owner, dataset):
    inviter = InvitationService(store)
    member = make_member(store, owner["user"].id, "member@dushu.test", "普通成员")
    with pytest.raises(ForbiddenError):
        inviter.create_invitation(member["user"].id, email="x@dushu.test")
    with pytest.raises(ForbiddenError):
        inviter.list_invitations(member["user"].id)
    with pytest.raises(ValidationError):
        inviter.create_invitation(
            owner["user"].id,
            email="x@dushu.test",
            role_template="owner",
            dataset_id=dataset.id,
        )
    with pytest.raises(ValidationError):
        inviter.create_invitation(owner["user"].id, email="bad-email")
    with pytest.raises(ValidationError):
        inviter.create_invitation(
            owner["user"].id,
            email="x@dushu.test",
            role_template="read_only",
            dataset_id=None,
        )
    with pytest.raises(ValidationError):
        inviter.create_invitation(owner["user"].id, email="x@dushu.test", ttl_hours=999)
    duplicate = inviter.create_invitation(
        owner["user"].id, email="member@dushu.test", display_name="重复"
    )
    with pytest.raises(ConflictError):
        inviter.accept_invitation(duplicate["invite_code"], password=MEMBER_PASSWORD)

    # Revoke is idempotent for already-revoked/expired rows.
    first = inviter.revoke_invitation(owner["user"].id, duplicate["id"])
    second = inviter.revoke_invitation(owner["user"].id, duplicate["id"])
    assert first["status"] == second["status"] == "revoked"


def test_device_pairing_requires_existing_password_and_revokes_independently(store, owner):
    inviter = InvitationService(store)
    member = make_member(store, owner["user"].id, "pair@dushu.test", "配对成员")
    pairing = inviter.create_invitation(
        owner["user"].id, email="pair@dushu.test", kind="device_pairing"
    )
    with pytest.raises(InvalidCredentialsError):
        inviter.accept_invitation(pairing["invite_code"], password="Wrong-passphrase-2026!")
    accepted = inviter.accept_invitation(
        pairing["invite_code"], password=MEMBER_PASSWORD, device_name="办公室主机"
    )
    assert accepted["device"]["device_token"]
    devices = DeviceService(store)
    identity = devices.resolve_device_token(accepted["device"]["device_token"])
    assert identity.user_id == member["user"].id
    assert identity.device_id == accepted["device"]["id"]
    with pytest.raises(InvitationUsedError):
        inviter.accept_invitation(pairing["invite_code"], password=MEMBER_PASSWORD)

    devices.revoke_device(owner["user"].id, accepted["device"]["id"])
    with pytest.raises(SessionInvalidError):
        devices.resolve_device_token(accepted["device"]["device_token"])
    with pytest.raises(ForbiddenError):
        devices.list_devices(member["user"].id)


def test_disable_member_revokes_credentials_and_reports_status(store, service, owner, dataset):
    inviter = InvitationService(store)
    created = inviter.create_invitation(
        owner["user"].id,
        email="disable@dushu.test",
        role_template="read_only",
        dataset_id=dataset.id,
    )
    accepted = inviter.accept_invitation(
        created["invite_code"], password=MEMBER_PASSWORD, device_name="临时设备"
    )
    member_id = accepted["user"]["id"]
    live = auth.authenticate(store, email="disable@dushu.test", password=MEMBER_PASSWORD)
    service.cache_evidence(member_id, dataset.id, "q", "cached")

    receipt = MemberService(store).disable_member(owner["user"].id, member_id)
    assert receipt["disabled"] is True
    assert receipt["new_access_blocked"] is True
    assert receipt["sessions_revoked"] >= 1
    assert receipt["devices_revoked"] == 1
    assert receipt["cache_cleared"] >= 1
    assert set(receipt["status"]) >= {"new_access", "active_tasks", "cache"}
    with pytest.raises(SessionInvalidError):
        auth.resolve_session(store, live.token)
    with pytest.raises(SessionInvalidError):
        DeviceService(store).resolve_device_token(accepted["device"]["device_token"])
    with pytest.raises((ForbiddenError, UnauthorizedError)):
        service.authorize(member_id, dataset.id, "read")
    with pytest.raises(ForbiddenError):
        MemberService(store).disable_member(member_id, owner["user"].id)


def test_invitation_api_flow(tmp_path):
    launch_token = "invitation-api-launch-token-2026"
    data_dir = tmp_path / "api-data"
    data_dir.mkdir()
    app = __import__("app.main", fromlist=["create_app"]).create_app(
        LaunchConfig(token=launch_token, data_dir=data_dir)
    )
    headers = {"Authorization": f"Bearer {launch_token}"}
    with TestClient(app) as client:
        init = client.post(
            "/onboarding/initialize",
            headers=headers,
            json={
                "owner_email": "owner@dushu.test",
                "owner_password": "Owner-passphrase-2026!",
                "display_name": "所有者",
            },
        )
        assert init.status_code == 200
        login = client.post(
            "/account/login",
            headers=headers,
            json={"email": "owner@dushu.test", "password": "Owner-passphrase-2026!"},
        )
        session_token = login.json()["session_token"]
        project = client.post(
            "/projects",
            headers=headers,
            json={"session_token": session_token, "name": "协作项目"},
        ).json()
        dataset = client.post(
            f"/projects/{project['id']}/datasets",
            headers=headers,
            json={"session_token": session_token, "display_name": "共享资料"},
        ).json()
        invite = client.post(
            "/invitations",
            headers=headers,
            json={
                "session_token": session_token,
                "email": "invitee@dushu.test",
                "display_name": "成员一",
                "role_template": "read_only",
                "dataset_id": dataset["id"],
            },
        )
        assert invite.status_code == 200
        code = invite.json()["invite_code"]
        accepted = client.post(
            "/invitations/accept",
            headers=headers,
            json={"code": code, "password": MEMBER_PASSWORD},
        )
        assert accepted.status_code == 200
        member_id = accepted.json()["user"]["id"]
        listing = client.get("/members", headers={**headers, "X-Dushu-Session": session_token})
        assert listing.status_code == 200
        assert any(member["id"] == member_id for member in listing.json()["members"])
        roles = client.get(
            "/permissions/roles", headers={**headers, "X-Dushu-Session": session_token}
        )
        assert roles.status_code == 200
        assert {item["name"] for item in roles.json()["role_templates"]} >= {
            "collaborative",
            "submit",
            "read_only",
        }
        revoke = client.post(
            f"/datasets/{dataset['id']}/grants/{member_id}/revoke",
            headers=headers,
            json={"session_token": session_token},
        )
        assert revoke.status_code == 200
        assert revoke.json()["new_access_blocked"] is True
        disabled = client.post(
            f"/members/{member_id}/disable",
            headers=headers,
            json={"session_token": session_token},
        )
        assert disabled.status_code == 200
        assert disabled.json()["disabled"] is True
        member_login = client.post(
            "/account/login",
            headers=headers,
            json={"email": "invitee@dushu.test", "password": MEMBER_PASSWORD},
        )
        assert member_login.status_code == 401
