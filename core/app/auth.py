"""Identity, credential and session primitives.

Rules enforced here:
* There is no default user. Every resolved request carries a real, enabled user row.
* Owner bootstrap works only when the metadata store has zero users.
* Members have independent credentials; passwords are stored as salted PBKDF2-HMAC-SHA256.
* Session tokens are random 256-bit values; only their SHA-256 digest is persisted.
* A session is valid only while it is unrevoked, unexpired, the user is enabled, and the
  user's current permission version still equals the version recorded at issue time.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
from dataclasses import dataclass
from datetime import datetime, timedelta
from functools import lru_cache

from sqlalchemy import func, select
from sqlalchemy.orm import Session as OrmSession

from app.errors import (
    ConflictError,
    ForbiddenError,
    InvalidCredentialsError,
    SessionInvalidError,
    ValidationError,
)
from app.models import Session, User, new_id, utcnow
from app.storage import MetadataStore, record_audit

PBKDF2_ALGORITHM = "pbkdf2_sha256"
PBKDF2_ITERATIONS = 600_000
PASSWORD_MIN_LENGTH = 12
SESSION_TTL_HOURS = 12
TOKEN_BYTES = 32

FAKE_AI_EMAIL_DOMAIN = "ai.dushu.localhost"


@dataclass(frozen=True)
class SessionToken:
    token: str
    session_id: str
    user_id: str
    expires_at: datetime


@dataclass(frozen=True)
class SessionContext:
    user: User
    session: Session


def normalize_email(email: str) -> str:
    normalized = (email or "").strip().lower()
    if "@" not in normalized or normalized.startswith("@") or normalized.endswith("@"):
        raise ValidationError("a valid email address is required")
    if len(normalized) > 320:
        raise ValidationError("email address is too long")
    return normalized


def validate_password(password: str) -> None:
    if not isinstance(password, str) or len(password) < PASSWORD_MIN_LENGTH:
        raise ValidationError(f"password must be at least {PASSWORD_MIN_LENGTH} characters")
    if len(password) > 1024:
        raise ValidationError("password is too long")
    if not password.strip():
        raise ValidationError("password must not be blank")


def hash_password(password: str, *, iterations: int = PBKDF2_ITERATIONS) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iterations)
    return "{}${}${}${}".format(
        PBKDF2_ALGORITHM,
        iterations,
        base64.b64encode(salt).decode("ascii"),
        base64.b64encode(digest).decode("ascii"),
    )


def verify_password(password: str, stored: str | None) -> bool:
    if not stored:
        return False
    try:
        algorithm, iteration_text, salt_text, digest_text = stored.split("$", 3)
        if algorithm != PBKDF2_ALGORITHM:
            return False
        iterations = int(iteration_text)
        salt = base64.b64decode(salt_text)
        expected = base64.b64decode(digest_text)
    except (ValueError, TypeError):
        return False
    candidate = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iterations)
    return hmac.compare_digest(candidate, expected)


@lru_cache(maxsize=1)
def _dummy_password_hash() -> str:
    # Verified when an email is unknown so the response time does not reveal account existence.
    return hash_password("dummy-password-for-timing-only")


def hash_session_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def bootstrap_owner(
    store: MetadataStore,
    *,
    email: str,
    password: str,
    display_name: str,
) -> User:
    """Create the single workspace owner. Refuses once any user exists."""

    normalized_email = normalize_email(email)
    validate_password(password)
    name = (display_name or "").strip() or "所有者"
    with store.session() as db:
        existing = db.scalar(select(func.count()).select_from(User))
        if existing and existing > 0:
            raise ConflictError("owner bootstrap is only allowed before any user exists")
        owner = User(
            email=normalized_email,
            display_name=name,
            kind="human",
            password_hash=hash_password(password),
            is_owner=True,
        )
        db.add(owner)
        db.flush()
        record_audit(
            db,
            actor_user_id=owner.id,
            action="identity.bootstrap_owner",
            target_type="user",
            target_id=owner.id,
        )
        return owner


def _require_active_actor(db: OrmSession, actor_user_id: str) -> User:
    actor = db.get(User, actor_user_id)
    if actor is None or actor.disabled:
        raise ForbiddenError("actor is not an active user")
    return actor


def create_member(
    store: MetadataStore,
    *,
    actor_user_id: str,
    email: str,
    password: str,
    display_name: str,
) -> User:
    """Owner creates an independent human member with their own credentials."""

    normalized_email = normalize_email(email)
    validate_password(password)
    name = (display_name or "").strip() or normalized_email.split("@", 1)[0]
    with store.session() as db:
        actor = _require_active_actor(db, actor_user_id)
        if not (actor.is_owner and actor.kind == "human"):
            raise ForbiddenError("only the owner may create member accounts")
        if db.scalar(select(User).where(User.email == normalized_email)) is not None:
            raise ConflictError("email is already registered")
        member = User(
            email=normalized_email,
            display_name=name,
            kind="human",
            password_hash=hash_password(password),
            is_owner=False,
        )
        db.add(member)
        db.flush()
        record_audit(
            db,
            actor_user_id=actor.id,
            action="identity.create_member",
            target_type="user",
            target_id=member.id,
        )
        return member


def create_ai_identity(
    store: MetadataStore,
    *,
    actor_user_id: str,
    display_name: str,
    parent_user_id: str | None = None,
) -> User:
    """Create an AI service identity that acts strictly on_behalf_of one human user."""

    name = (display_name or "").strip()
    if not name:
        raise ValidationError("AI identity needs a display name")
    with store.session() as db:
        actor = _require_active_actor(db, actor_user_id)
        if actor.kind != "human":
            raise ForbiddenError("AI identities must be created by a human principal")
        parent_id = parent_user_id or actor.id
        if parent_id != actor.id and not actor.is_owner:
            raise ForbiddenError("only the parent or the owner may create an AI identity")
        parent = db.get(User, parent_id)
        if parent is None or parent.disabled or parent.kind != "human":
            raise ValidationError("AI parent must be an active human user")
        ai_user = User(
            email=f"{new_id()}@{FAKE_AI_EMAIL_DOMAIN}",
            display_name=name,
            kind="ai",
            password_hash=None,
            is_owner=False,
            parent_user_id=parent.id,
        )
        db.add(ai_user)
        db.flush()
        record_audit(
            db,
            actor_user_id=actor.id,
            action="identity.create_ai",
            target_type="user",
            target_id=ai_user.id,
            detail={"kind": "ai"},
        )
        return ai_user


def _issue_session(
    db: OrmSession,
    user: User,
    *,
    ttl_hours: int,
    now: datetime,
) -> SessionToken:
    raw_token = secrets.token_urlsafe(TOKEN_BYTES)
    session = Session(
        user_id=user.id,
        token_hash=hash_session_token(raw_token),
        permission_version_at_issue=user.permission_version,
        created_at=now,
        expires_at=now + timedelta(hours=ttl_hours),
        last_seen_at=now,
    )
    db.add(session)
    db.flush()
    return SessionToken(
        token=raw_token,
        session_id=session.id,
        user_id=user.id,
        expires_at=session.expires_at,
    )


def authenticate(
    store: MetadataStore,
    *,
    email: str,
    password: str,
    ttl_hours: int = SESSION_TTL_HOURS,
    now: datetime | None = None,
) -> SessionToken:
    """Verify credentials and issue a fresh session; never reveals which part failed."""

    try:
        normalized_email = (email or "").strip().lower()
    except Exception:
        normalized_email = ""
    timestamp = now or utcnow()
    with store.session() as db:
        user = db.scalar(select(User).where(User.email == normalized_email))
        if user is None or user.kind != "human" or user.disabled:
            verify_password(password or "", _dummy_password_hash())
            raise InvalidCredentialsError("invalid email or password")
        if not verify_password(password or "", user.password_hash):
            raise InvalidCredentialsError("invalid email or password")
        token = _issue_session(db, user, ttl_hours=ttl_hours, now=timestamp)
        record_audit(
            db,
            actor_user_id=user.id,
            action="session.issue",
            target_type="session",
            target_id=token.session_id,
            detail={"session_id": token.session_id},
        )
        return token


def resolve_session(
    store: MetadataStore,
    token: str,
    *,
    now: datetime | None = None,
) -> SessionContext:
    """Resolve a bearer token to a live user + session, or raise SessionInvalidError."""

    if not token or not isinstance(token, str):
        raise SessionInvalidError("session is missing or invalid")
    timestamp = now or utcnow()
    digest = hash_session_token(token)
    with store.session() as db:
        session = db.scalar(select(Session).where(Session.token_hash == digest))
        if session is None:
            raise SessionInvalidError("session is missing or invalid")
        if session.revoked_at is not None:
            raise SessionInvalidError("session has been revoked")
        if session.expires_at <= timestamp:
            raise SessionInvalidError("session has expired")
        user = db.get(User, session.user_id)
        if user is None or user.disabled:
            raise SessionInvalidError("session user is not active")
        if session.permission_version_at_issue != user.permission_version:
            raise SessionInvalidError("session is invalidated by a permission change")
        session.last_seen_at = timestamp
        return SessionContext(user=user, session=session)


def revoke_session(
    store: MetadataStore,
    *,
    session_id: str,
    actor_user_id: str | None = None,
    reason: str = "logout",
) -> None:
    with store.session() as db:
        session = db.get(Session, session_id)
        if session is None:
            raise SessionInvalidError("session is missing or invalid")
        if actor_user_id is not None and session.user_id != actor_user_id:
            actor = db.get(User, actor_user_id)
            if actor is None or not actor.is_owner:
                raise ForbiddenError("only the session owner or workspace owner may revoke it")
        if session.revoked_at is None:
            session.revoked_at = utcnow()
            record_audit(
                db,
                actor_user_id=actor_user_id or session.user_id,
                action="session.revoke",
                target_type="session",
                target_id=session.id,
                detail={"reason": reason, "session_id": session.id},
            )
