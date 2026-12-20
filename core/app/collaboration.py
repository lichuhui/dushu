"""Invitations, paired devices, member admin and submission inboxes (Step 08)."""

from __future__ import annotations

import secrets
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import select

from app import auth
from app.errors import (
    ConflictError,
    ForbiddenError,
    InvalidCredentialsError,
    InvitationExpiredError,
    InvitationRevokedError,
    InvitationUsedError,
    NotFoundError,
    SessionInvalidError,
    ValidationError,
)
from app.models import (
    AclGrant,
    Dataset,
    Invitation,
    PairedDevice,
    Project,
    Space,
    User,
    new_id,
    utcnow,
)
from app.models import Session as UserSession
from app.permissions import (
    ALL_PERMISSIONS,
    PERMISSION_TYPES,
    ROLE_TEMPLATES,
    PermissionService,
    validate_permissions,
)
from app.storage import MetadataStore, record_audit

INVITATION_KINDS = ("member_invite", "device_pairing")
MIN_TTL_HOURS = 1
MAX_TTL_HOURS = 168
DEFAULT_TTL_HOURS = 24
PAIRING_TOKEN_BYTES = 32
INVITE_CODE_BYTES = 24


def _iso(value: datetime | None) -> str | None:
    return value.isoformat() if value is not None else None


def _now(now: datetime | None = None) -> datetime:
    return now or utcnow()


def _hash_token(token: str) -> str:
    return auth.hash_session_token(token)


@dataclass(frozen=True)
class LanIdentity:
    device_id: str
    device_name: str
    user_id: str
    display_name: str
    is_owner: bool
    permission_version: int


class InvitationService:
    """Owner-issued short-lived one-time invitations and device pairing codes."""

    def __init__(self, store: MetadataStore) -> None:
        self.store = store
        self.permissions = PermissionService(store)

    def _require_owner(self, db: Any, actor_user_id: str) -> User:
        actor = db.get(User, actor_user_id)
        if actor is None or actor.disabled or not actor.is_owner or actor.kind != "human":
            raise ForbiddenError("only the workspace owner may manage invitations")
        return actor

    @staticmethod
    def _invitation_dict(row: Invitation, *, invite_code: str | None = None) -> dict[str, Any]:
        payload = {
            "id": row.id,
            "kind": row.kind,
            "email": row.email,
            "display_name": row.display_name,
            "role_template": row.role_template,
            "dataset_id": row.dataset_id,
            "status": row.status,
            "created_by": row.created_by,
            "created_at": _iso(row.created_at),
            "expires_at": _iso(row.expires_at),
            "used_by": row.used_by,
            "used_at": _iso(row.used_at),
            "revoked_at": _iso(row.revoked_at),
        }
        if invite_code is not None:
            payload["invite_code"] = invite_code
        return payload

    def create_invitation(
        self,
        actor_user_id: str,
        *,
        email: str,
        display_name: str = "",
        kind: str = "member_invite",
        role_template: str | None = None,
        dataset_id: str | None = None,
        ttl_hours: int = DEFAULT_TTL_HOURS,
        now: datetime | None = None,
    ) -> dict[str, Any]:
        clean_kind = (kind or "member_invite").strip()
        if clean_kind not in INVITATION_KINDS:
            raise ValidationError("invitation kind must be member_invite or device_pairing")
        normalized_email = auth.normalize_email(email)
        clean_name = (display_name or "").strip() or normalized_email.split("@", 1)[0]
        if role_template is not None and (
            role_template not in ROLE_TEMPLATES or role_template == "owner"
        ):
            raise ValidationError("unknown or non-grantable role template")
        if (role_template is None) != (dataset_id is None):
            raise ValidationError("role_template and dataset_id must be provided together")
        if not isinstance(ttl_hours, int) or not (MIN_TTL_HOURS <= ttl_hours <= MAX_TTL_HOURS):
            raise ValidationError(f"ttl_hours must be between {MIN_TTL_HOURS} and {MAX_TTL_HOURS}")
        moment = _now(now)
        raw_code = secrets.token_urlsafe(INVITE_CODE_BYTES)
        with self.store.session() as db:
            actor = self._require_owner(db, actor_user_id)
            if dataset_id is not None:
                dataset = db.get(Dataset, dataset_id)
                if dataset is None:
                    raise NotFoundError("dataset not found")
                if not (
                    (actor.is_owner and dataset.owner_user_id == actor.id)
                    or db.scalar(
                        select(AclGrant).where(
                            AclGrant.dataset_id == dataset.id,
                            AclGrant.user_id == actor.id,
                            AclGrant.revoked_at.is_(None),
                        )
                    )
                ):
                    raise ForbiddenError("inviter cannot share this dataset")
            elif clean_kind == "device_pairing":
                existing = db.scalar(select(User).where(User.email == normalized_email))
                if existing is None or existing.disabled or existing.kind != "human":
                    raise NotFoundError("active member account not found")
            row = Invitation(
                id=new_id(),
                kind=clean_kind,
                email=normalized_email,
                display_name=clean_name,
                role_template=role_template,
                dataset_id=dataset_id,
                code_hash=_hash_token(raw_code),
                status="active",
                created_by=actor.id,
                created_at=moment,
                expires_at=moment + timedelta(hours=ttl_hours),
            )
            db.add(row)
            db.flush()
            record_audit(
                db,
                actor_user_id=actor.id,
                action="invitation.created",
                target_type="invitation",
                target_id=row.id,
                detail={
                    "invitation_kind": clean_kind,
                    "dataset_id": dataset_id,
                    "status": "active",
                },
            )
            return self._invitation_dict(row, invite_code=raw_code)

    def _expire_if_needed(self, row: Invitation, moment: datetime) -> None:
        if row.status == "active" and row.expires_at <= moment:
            row.status = "expired"

    def list_invitations(self, actor_user_id: str, *, now: datetime | None = None) -> list[dict]:
        moment = _now(now)
        with self.store.session() as db:
            self._require_owner(db, actor_user_id)
            rows = list(db.scalars(select(Invitation).order_by(Invitation.created_at.desc())))
            for row in rows:
                self._expire_if_needed(row, moment)
            return [self._invitation_dict(row) for row in rows]

    def revoke_invitation(
        self, actor_user_id: str, invitation_id: str, *, now: datetime | None = None
    ) -> dict[str, Any]:
        moment = _now(now)
        with self.store.session() as db:
            actor = self._require_owner(db, actor_user_id)
            row = db.get(Invitation, invitation_id)
            if row is None:
                raise NotFoundError("invitation not found")
            if row.status == "used":
                raise ConflictError("a used invitation cannot be revoked")
            if row.status == "active" and row.expires_at > moment:
                row.status = "revoked"
                row.revoked_at = moment
                record_audit(
                    db,
                    actor_user_id=actor.id,
                    action="invitation.revoked",
                    target_type="invitation",
                    target_id=row.id,
                    detail={"invitation_kind": row.kind, "status": "revoked"},
                )
            else:
                self._expire_if_needed(row, moment)
            return self._invitation_dict(row)

    def _provision_personal_workspace(self, db: Any, member: User) -> dict[str, str]:
        space = db.scalar(
            select(Space)
            .where(Space.owner_user_id == member.id)
            .order_by(Space.created_at.asc())
            .limit(1)
        )
        if space is None:
            space = Space(owner_user_id=member.id, name=f"{member.display_name} 的私有空间")
            db.add(space)
            db.flush()
        project = db.scalar(
            select(Project)
            .where(Project.owner_user_id == member.id)
            .order_by(Project.created_at.asc())
            .limit(1)
        )
        if project is None:
            project = Project(space_id=space.id, owner_user_id=member.id, name="我的空间")
            db.add(project)
            db.flush()
        private = db.scalar(
            select(Dataset).where(
                Dataset.project_id == project.id,
                Dataset.owner_user_id == member.id,
                Dataset.is_private.is_(True),
                Dataset.is_inbox.is_(False),
            )
        )
        if private is None:
            private = Dataset(
                project_id=project.id,
                owner_user_id=member.id,
                display_name="私有资料",
                is_private=True,
                is_inbox=False,
            )
            db.add(private)
            db.flush()
        inbox = db.scalar(
            select(Dataset).where(
                Dataset.project_id == project.id,
                Dataset.owner_user_id == member.id,
                Dataset.is_inbox.is_(True),
            )
        )
        if inbox is None:
            inbox = Dataset(
                project_id=project.id,
                owner_user_id=member.id,
                display_name="提交箱",
                is_private=True,
                is_inbox=True,
            )
            db.add(inbox)
            db.flush()
        return {
            "space_id": space.id,
            "project_id": project.id,
            "private_dataset_id": private.id,
            "inbox_dataset_id": inbox.id,
        }

    def ensure_personal_workspace(self, actor_user_id: str, member_id: str) -> dict[str, str]:
        with self.store.session() as db:
            self._require_owner(db, actor_user_id)
            member = db.get(User, member_id)
            if member is None or member.disabled or member.kind != "human":
                raise NotFoundError("active member account not found")
            return self._provision_personal_workspace(db, member)

    def _issue_device(
        self,
        db: Any,
        user: User,
        *,
        invitation: Invitation,
        device_name: str,
        now: datetime,
    ) -> tuple[PairedDevice, str]:
        raw_token = secrets.token_urlsafe(PAIRING_TOKEN_BYTES)
        device = PairedDevice(
            id=new_id(),
            user_id=user.id,
            invitation_id=invitation.id,
            device_name=device_name.strip()[:120] or "配对设备",
            token_hash=_hash_token(raw_token),
            permission_version_at_issue=user.permission_version,
            status="active",
            created_at=now,
            last_seen_at=now,
        )
        db.add(device)
        db.flush()
        record_audit(
            db,
            actor_user_id=user.id,
            action="device.paired",
            target_type="paired_device",
            target_id=device.id,
            detail={"device_id": device.id, "status": "active"},
        )
        return device, raw_token

    def accept_invitation(
        self,
        code: str,
        *,
        password: str | None = None,
        display_name: str | None = None,
        device_name: str | None = None,
        now: datetime | None = None,
    ) -> dict[str, Any]:
        if not isinstance(code, str) or not code.strip():
            raise ValidationError("invitation code is required")
        moment = _now(now)
        with self.store.session() as db:
            row = db.scalar(select(Invitation).where(Invitation.code_hash == _hash_token(code)))
            if row is None:
                raise ValidationError("invalid invitation code")
            if row.status == "revoked":
                raise InvitationRevokedError("invitation has been revoked")
            if row.status == "used":
                raise InvitationUsedError("invitation has already been used")
            if row.status == "expired" or row.expires_at <= moment:
                row.status = "expired"
                # Persist the expired marker before raising: the session context rolls back
                # mutations on exceptions, and expired status must remain observable.
                db.commit()
                raise InvitationExpiredError("invitation has expired")
            existing_user = db.scalar(select(User).where(User.email == row.email))
            if row.kind == "device_pairing":
                if existing_user is None or existing_user.disabled or existing_user.kind != "human":
                    raise InvalidCredentialsError("invalid email or password")
                if not auth.verify_password(password or "", existing_user.password_hash):
                    raise InvalidCredentialsError("invalid email or password")
                user = existing_user
                grants: list[dict[str, Any]] = []
                workspace: dict[str, str] | None = None
            else:
                if existing_user is not None:
                    raise ConflictError("email is already registered")
                auth.validate_password(password or "")
                name = (display_name or row.display_name).strip() or row.email.split("@", 1)[0]
                user = User(
                    email=row.email,
                    display_name=name[:120],
                    kind="human",
                    password_hash=auth.hash_password(password or ""),
                    is_owner=False,
                )
                db.add(user)
                db.flush()
                workspace = self._provision_personal_workspace(db, user)
                grants = []
                if row.dataset_id is not None and row.role_template is not None:
                    dataset = db.get(Dataset, row.dataset_id)
                    if dataset is None:
                        raise NotFoundError("invited dataset no longer exists")
                    requested = ROLE_TEMPLATES[row.role_template]
                    grant = AclGrant(
                        dataset_id=dataset.id,
                        user_id=user.id,
                        permissions=sorted(requested),
                        granted_by=row.created_by,
                        granted_at=moment,
                    )
                    db.add(grant)
                    dataset.acl_version += 1
                    db.flush()
                    grants.append(
                        {
                            "dataset_id": dataset.id,
                            "dataset_name": dataset.display_name,
                            "role_template": row.role_template,
                            "permissions": sorted(requested),
                        }
                    )
                    record_audit(
                        db,
                        actor_user_id=row.created_by,
                        action="acl.grant",
                        target_type="dataset",
                        target_id=dataset.id,
                        detail={
                            "dataset_id": dataset.id,
                            "target_user_id": user.id,
                            "permissions": sorted(requested),
                            "role_template": row.role_template,
                            "version": user.permission_version,
                        },
                    )
                record_audit(
                    db,
                    actor_user_id=row.created_by,
                    action="identity.create_member",
                    target_type="user",
                    target_id=user.id,
                    detail={"invitation_kind": row.kind, "status": "used"},
                )
            device_payload: dict[str, Any] | None = None
            if device_name:
                device, raw_device_token = self._issue_device(
                    db, user, invitation=row, device_name=device_name, now=moment
                )
                device_payload = {
                    "id": device.id,
                    "device_name": device.device_name,
                    "status": device.status,
                    "device_token": raw_device_token,
                }
            row.status = "used"
            row.used_by = user.id
            row.used_at = moment
            record_audit(
                db,
                actor_user_id=user.id,
                action="invitation.accepted",
                target_type="invitation",
                target_id=row.id,
                detail={
                    "invitation_kind": row.kind,
                    "dataset_id": row.dataset_id,
                    "status": "used",
                },
            )
            return {
                "invitation_id": row.id,
                "kind": row.kind,
                "status": row.status,
                "user": {
                    "id": user.id,
                    "email": user.email,
                    "display_name": user.display_name,
                    "is_owner": bool(user.is_owner),
                    "permission_version": user.permission_version,
                },
                "workspace": workspace,
                "grants": grants,
                "device": device_payload,
            }


class DeviceService:
    """Paired device token authentication and revocation."""

    def __init__(self, store: MetadataStore) -> None:
        self.store = store

    @staticmethod
    def _device_dict(device: PairedDevice) -> dict[str, Any]:
        return {
            "id": device.id,
            "user_id": device.user_id,
            "invitation_id": device.invitation_id,
            "device_name": device.device_name,
            "status": device.status,
            "created_at": _iso(device.created_at),
            "last_seen_at": _iso(device.last_seen_at),
            "expires_at": _iso(device.expires_at),
            "revoked_at": _iso(device.revoked_at),
        }

    def resolve_device_token(self, token: str, *, now: datetime | None = None) -> LanIdentity:
        if not isinstance(token, str) or not token.strip():
            raise SessionInvalidError("paired device token is missing")
        moment = _now(now)
        with self.store.session() as db:
            device = db.scalar(
                select(PairedDevice).where(PairedDevice.token_hash == _hash_token(token))
            )
            if device is None or device.status != "active" or device.revoked_at is not None:
                raise SessionInvalidError("paired device is unknown or revoked")
            if device.expires_at is not None and device.expires_at <= moment:
                raise SessionInvalidError("paired device credential has expired")
            user = db.get(User, device.user_id)
            if user is None or user.disabled or user.kind != "human":
                raise SessionInvalidError("paired device user is not active")
            if device.permission_version_at_issue != user.permission_version:
                raise SessionInvalidError("paired device is invalidated by a permission change")
            device.last_seen_at = moment
            return LanIdentity(
                device_id=device.id,
                device_name=device.device_name,
                user_id=user.id,
                display_name=user.display_name,
                is_owner=bool(user.is_owner),
                permission_version=user.permission_version,
            )

    def list_devices(
        self, actor_user_id: str, *, member_id: str | None = None
    ) -> list[dict[str, Any]]:
        with self.store.session() as db:
            actor = db.get(User, actor_user_id)
            if actor is None or actor.disabled or not actor.is_owner:
                raise ForbiddenError("only the workspace owner may list paired devices")
            query = select(PairedDevice)
            if member_id:
                query = query.where(PairedDevice.user_id == member_id)
            rows = list(db.scalars(query.order_by(PairedDevice.created_at.desc())))
            return [self._device_dict(row) for row in rows]

    def revoke_device(self, actor_user_id: str, device_id: str) -> dict[str, Any]:
        moment = _now()
        with self.store.session() as db:
            actor = db.get(User, actor_user_id)
            if actor is None or actor.disabled or not actor.is_owner:
                raise ForbiddenError("only the workspace owner may revoke paired devices")
            device = db.get(PairedDevice, device_id)
            if device is None:
                raise NotFoundError("paired device not found")
            if device.status != "revoked":
                device.status = "revoked"
                device.revoked_at = moment
                record_audit(
                    db,
                    actor_user_id=actor.id,
                    action="device.revoked",
                    target_type="paired_device",
                    target_id=device.id,
                    detail={"device_id": device.id, "status": "revoked"},
                )
            return self._device_dict(device)


class MemberService:
    """Owner-only member administration with concrete dataset permission display."""

    def __init__(self, store: MetadataStore) -> None:
        self.store = store
        self.permissions = PermissionService(store)
        self.devices = DeviceService(store)

    @staticmethod
    def role_templates() -> list[dict[str, Any]]:
        return [
            {
                "name": name,
                "permissions": sorted(permissions),
                "can_read": "read" in permissions,
                "can_write": "write" in permissions,
                "can_delete": "delete" in permissions,
                "can_share": "share" in permissions,
            }
            for name, permissions in sorted(ROLE_TEMPLATES.items())
        ]

    def _require_owner(self, db: Any, actor_user_id: str) -> User:
        actor = db.get(User, actor_user_id)
        if actor is None or actor.disabled or not actor.is_owner or actor.kind != "human":
            raise ForbiddenError("only the workspace owner may manage members")
        return actor

    def list_members(self, actor_user_id: str) -> list[dict[str, Any]]:
        with self.store.session() as db:
            self._require_owner(db, actor_user_id)
            users = list(db.scalars(select(User).order_by(User.created_at.asc(), User.id.asc())))
            datasets = {item.id: item for item in db.scalars(select(Dataset))}
            projects = {item.id: item for item in db.scalars(select(Project))}
            grants = list(
                db.scalars(
                    select(AclGrant)
                    .where(AclGrant.revoked_at.is_(None))
                    .order_by(AclGrant.granted_at.asc())
                )
            )
            devices = list(db.scalars(select(PairedDevice).order_by(PairedDevice.created_at.asc())))
            sessions = list(
                db.scalars(
                    select(UserSession).where(
                        UserSession.revoked_at.is_(None),
                        UserSession.expires_at > utcnow(),
                    )
                )
            )
            session_users = {item.user_id for item in sessions}
            device_users = {item.user_id for item in devices if item.status == "active"}
            result: list[dict[str, Any]] = []
            for user in users:
                if user.kind != "human":
                    result.append(
                        {
                            "id": user.id,
                            "email": user.email,
                            "display_name": user.display_name,
                            "kind": user.kind,
                            "is_owner": False,
                            "disabled": bool(user.disabled),
                            "permission_version": user.permission_version,
                            "parent_user_id": user.parent_user_id,
                            "scope": {
                                "note": "AI 服务身份无独立登录\uff0c仅任务授予的显式 read/write",
                                "permissions": [],
                            },
                            "datasets": [],
                            "devices": [],
                            "presence": "service_identity",
                        }
                    )
                    continue
                owned = [
                    dataset for dataset in datasets.values() if dataset.owner_user_id == user.id
                ]
                member_grants = [grant for grant in grants if grant.user_id == user.id]
                dataset_rows: list[dict[str, Any]] = []
                for dataset in owned:
                    project = projects.get(dataset.project_id)
                    dataset_rows.append(
                        {
                            "dataset_id": dataset.id,
                            "dataset_name": dataset.display_name,
                            "project_name": project.name if project else None,
                            "is_private": bool(dataset.is_private),
                            "is_inbox": bool(dataset.is_inbox),
                            "source": "inbox" if dataset.is_inbox else "private",
                            "permissions": sorted(ALL_PERMISSIONS),
                        }
                    )
                for grant in member_grants:
                    dataset = datasets.get(grant.dataset_id)
                    if dataset is None:
                        continue
                    project = projects.get(dataset.project_id)
                    dataset_rows.append(
                        {
                            "dataset_id": dataset.id,
                            "dataset_name": dataset.display_name,
                            "project_name": project.name if project else None,
                            "is_private": bool(dataset.is_private),
                            "is_inbox": bool(dataset.is_inbox),
                            "source": "grant",
                            "permissions": sorted(validate_permissions(grant.permissions or [])),
                        }
                    )
                member_devices = [
                    DeviceService._device_dict(item) for item in devices if item.user_id == user.id
                ]
                result.append(
                    {
                        "id": user.id,
                        "email": user.email,
                        "display_name": user.display_name,
                        "kind": user.kind,
                        "is_owner": bool(user.is_owner),
                        "disabled": bool(user.disabled),
                        "permission_version": user.permission_version,
                        "datasets": dataset_rows,
                        "devices": member_devices,
                        "presence": "online"
                        if user.id in session_users or user.id in device_users
                        else "offline",
                        "online": user.id in session_users or user.id in device_users,
                        "private_space_ready": any(
                            row["source"] == "private" for row in dataset_rows
                        ),
                        "inbox_ready": any(row["source"] == "inbox" for row in dataset_rows),
                    }
                )
            return result

    def list_grants(self, actor_user_id: str, dataset_id: str) -> list[dict[str, Any]]:
        with self.store.session() as db:
            self._require_owner(db, actor_user_id)
            dataset = db.get(Dataset, dataset_id)
            if dataset is None:
                raise NotFoundError("dataset not found")
            rows = list(
                db.scalars(
                    select(AclGrant).where(
                        AclGrant.dataset_id == dataset_id,
                        AclGrant.revoked_at.is_(None),
                    )
                )
            )
            return [
                {
                    "id": row.id,
                    "dataset_id": row.dataset_id,
                    "user_id": row.user_id,
                    "permissions": sorted(validate_permissions(row.permissions or [])),
                    "granted_by": row.granted_by,
                    "granted_at": _iso(row.granted_at),
                }
                for row in rows
            ]

    def disable_member(self, actor_user_id: str, member_id: str) -> dict[str, Any]:
        moment = _now()
        with self.store.session() as db:
            actor = self._require_owner(db, actor_user_id)
            member = db.get(User, member_id)
            if member is None:
                raise NotFoundError("member not found")
            if member.id == actor.id or member.is_owner:
                raise ForbiddenError("the workspace owner cannot be disabled")
            if member.kind != "human":
                raise ForbiddenError("only human members can be disabled")
            sessions_revoked = 0
            devices_revoked = 0
            if not member.disabled:
                member.disabled = True
                member.permission_version += 1
                sessions_revoked = self.permissions._revoke_active_sessions(db, member.id, moment)
                for device in db.scalars(
                    select(PairedDevice).where(
                        PairedDevice.user_id == member.id,
                        PairedDevice.status == "active",
                    )
                ):
                    device.status = "revoked"
                    device.revoked_at = moment
                    devices_revoked += 1
                grants = list(
                    db.scalars(
                        select(AclGrant).where(
                            AclGrant.user_id == member.id,
                            AclGrant.revoked_at.is_(None),
                        )
                    )
                )
                for grant in grants:
                    dataset = db.get(Dataset, grant.dataset_id)
                    if dataset is not None:
                        dataset.acl_version += 1
                cache_cleared = self.permissions.cache.invalidate_user(member.id)
                from app.tasks import TaskService

                active_tasks_paused = TaskService.pause_active_tasks(
                    db,
                    actor_user_id=actor.id,
                    target_user_id=member.id,
                    reason="member_disabled",
                    now=moment,
                )
                record_audit(
                    db,
                    actor_user_id=actor.id,
                    action="member.disabled",
                    target_type="user",
                    target_id=member.id,
                    detail={
                        "status": "disabled",
                        "new_access_blocked": True,
                        "cache_cleared": cache_cleared,
                        "sessions_revoked": sessions_revoked,
                        "active_tasks": active_tasks_paused,
                    },
                )
            else:
                cache_cleared = 0
                active_tasks_paused = 0
            return {
                "disabled": True,
                "user_id": member.id,
                "new_access_blocked": True,
                "sessions_revoked": sessions_revoked,
                "devices_revoked": devices_revoked,
                "cache_cleared": cache_cleared,
                "active_tasks_paused": active_tasks_paused,
                "permission_version": member.permission_version,
                "status": {
                    "new_access": "blocked",
                    "active_tasks": "paused" if active_tasks_paused else "none",
                    "cache": "cleared",
                    "devices": "revoked",
                },
            }

    def ensure_workspace(self, actor_user_id: str, member_id: str) -> dict[str, Any]:
        return InvitationService(self.store).ensure_personal_workspace(actor_user_id, member_id)


__all__ = [
    "PERMISSION_TYPES",
    "ROLE_TEMPLATES",
    "DeviceService",
    "InvitationService",
    "LanIdentity",
    "MemberService",
]
