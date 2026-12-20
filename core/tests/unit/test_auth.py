"""Independent identities, credentials and sessions (COL-001, COL-006, COL-008)."""

from __future__ import annotations

from datetime import timedelta

import pytest
from sqlalchemy import select

from app import auth
from app.errors import (
    ConflictError,
    ForbiddenError,
    InvalidCredentialsError,
    SessionInvalidError,
    ValidationError,
)
from app.models import AuditEvent, Session, User, utcnow
from tests.conftest import MEMBER_PASSWORD, OWNER_EMAIL, OWNER_PASSWORD, make_member


def test_owner_bootstrap_runs_once_and_hashes_the_password(store):
    owner = auth.bootstrap_owner(
        store, email="Owner@Dushu.Test", password=OWNER_PASSWORD, display_name="所有者"
    )
    assert owner.email == OWNER_EMAIL
    assert owner.is_owner is True
    assert owner.password_hash and OWNER_PASSWORD not in owner.password_hash
    assert auth.verify_password(OWNER_PASSWORD, owner.password_hash)

    with pytest.raises(ConflictError):
        auth.bootstrap_owner(
            store, email="second@dushu.test", password=OWNER_PASSWORD, display_name="第二"
        )


def test_password_policy_rejects_short_and_blank_passwords(store):
    with pytest.raises(ValidationError):
        auth.bootstrap_owner(store, email=OWNER_EMAIL, password="short", display_name="所有者")
    with pytest.raises(ValidationError):
        auth.bootstrap_owner(
            store, email=OWNER_EMAIL, password="            ", display_name="所有者"
        )


def test_member_has_independent_credentials_and_only_owner_can_create(store):
    owner = auth.bootstrap_owner(
        store, email=OWNER_EMAIL, password=OWNER_PASSWORD, display_name="所有者"
    )
    member = make_member(store, owner.id, "member@dushu.test", "成员甲")
    assert member["user"].id != owner.id
    assert member["user"].password_hash != owner.password_hash

    # The member's password does not authenticate the owner and vice versa.
    with pytest.raises(InvalidCredentialsError):
        auth.authenticate(store, email=OWNER_EMAIL, password=MEMBER_PASSWORD)
    with pytest.raises(InvalidCredentialsError):
        auth.authenticate(store, email="member@dushu.test", password=OWNER_PASSWORD)

    # A non-owner cannot mint more accounts.
    with pytest.raises(ForbiddenError):
        auth.create_member(
            store,
            actor_user_id=member["user"].id,
            email="other@dushu.test",
            password=MEMBER_PASSWORD,
            display_name="成员乙",
        )


def test_unknown_email_and_wrong_password_are_indistinguishable(store):
    auth.bootstrap_owner(store, email=OWNER_EMAIL, password=OWNER_PASSWORD, display_name="所有者")
    with pytest.raises(InvalidCredentialsError) as wrong_password:
        auth.authenticate(store, email=OWNER_EMAIL, password="wrong-password-123")
    with pytest.raises(InvalidCredentialsError) as unknown_email:
        auth.authenticate(store, email="nobody@dushu.test", password="wrong-password-123")
    assert str(wrong_password.value) == str(unknown_email.value) == "invalid email or password"


def test_session_token_is_stored_only_as_a_digest_and_resolves_the_real_user(store):
    owner = auth.bootstrap_owner(
        store, email=OWNER_EMAIL, password=OWNER_PASSWORD, display_name="所有者"
    )
    token = auth.authenticate(store, email=OWNER_EMAIL, password=OWNER_PASSWORD)
    assert len(token.token) >= 40

    with store.session() as db:
        sessions = db.scalars(select(Session)).all()
        assert len(sessions) == 1
        stored = sessions[0]
        assert stored.token_hash == auth.hash_session_token(token.token)
        assert stored.token_hash != token.token
        assert token.token not in stored.token_hash

    context = auth.resolve_session(store, token.token)
    assert context.user.id == owner.id
    assert context.session.id == token.session_id


def test_garbage_or_missing_tokens_are_rejected(store):
    for bad in ("", "not-a-token", None):
        with pytest.raises(SessionInvalidError):
            auth.resolve_session(store, bad)  # type: ignore[arg-type]


def test_expired_revoked_and_disabled_sessions_are_rejected(store):
    owner = auth.bootstrap_owner(
        store, email=OWNER_EMAIL, password=OWNER_PASSWORD, display_name="所有者"
    )
    issued_at = utcnow()
    token = auth.authenticate(store, email=OWNER_EMAIL, password=OWNER_PASSWORD, now=issued_at)

    with pytest.raises(SessionInvalidError, match="expired"):
        auth.resolve_session(store, token.token, now=issued_at + timedelta(hours=13))

    auth.revoke_session(store, session_id=token.session_id, actor_user_id=owner.id)
    with pytest.raises(SessionInvalidError, match="revoked"):
        auth.resolve_session(store, token.token)

    fresh = auth.authenticate(store, email=OWNER_EMAIL, password=OWNER_PASSWORD)
    with store.session() as db:
        user = db.get(User, owner.id)
        assert user is not None
        user.disabled = True
    with pytest.raises(SessionInvalidError):
        auth.resolve_session(store, fresh.token)


def test_permission_version_bump_invalidates_older_sessions_only(store):
    owner = auth.bootstrap_owner(
        store, email=OWNER_EMAIL, password=OWNER_PASSWORD, display_name="所有者"
    )
    old_token = auth.authenticate(store, email=OWNER_EMAIL, password=OWNER_PASSWORD)
    with store.session() as db:
        user = db.get(User, owner.id)
        assert user is not None
        user.permission_version += 1
    with pytest.raises(SessionInvalidError, match="permission"):
        auth.resolve_session(store, old_token.token)

    new_token = auth.authenticate(store, email=OWNER_EMAIL, password=OWNER_PASSWORD)
    assert auth.resolve_session(store, new_token.token).user.id == owner.id


def test_ai_identity_is_bound_to_its_parent_and_cannot_password_login(store):
    owner = auth.bootstrap_owner(
        store, email=OWNER_EMAIL, password=OWNER_PASSWORD, display_name="所有者"
    )
    ai = auth.create_ai_identity(store, actor_user_id=owner.id, display_name="写作助理")
    assert ai.kind == "ai"
    assert ai.parent_user_id == owner.id
    assert ai.password_hash is None
    assert not ai.is_owner
    with pytest.raises(InvalidCredentialsError):
        auth.authenticate(store, email=ai.email, password=MEMBER_PASSWORD)
    with pytest.raises(ValidationError):
        auth.create_ai_identity(
            store, actor_user_id=owner.id, display_name="冒充", parent_user_id="not-a-user"
        )


def test_audit_events_carry_identifiers_but_never_credentials_or_tokens(store):
    auth.bootstrap_owner(store, email=OWNER_EMAIL, password=OWNER_PASSWORD, display_name="所有者")
    token = auth.authenticate(store, email=OWNER_EMAIL, password=OWNER_PASSWORD)
    with store.session() as db:
        events = db.scalars(select(AuditEvent)).all()
        assert [event.action for event in events] == ["identity.bootstrap_owner", "session.issue"]
        serialized = " ".join(str(event.detail) for event in events)
        assert OWNER_PASSWORD not in serialized
        assert token.token not in serialized
