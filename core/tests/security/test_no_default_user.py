"""Security evidence: no code path may fall back to a default/anonymous user (COL-006, SEC-002)."""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from sqlalchemy import func, select

from app import auth
from app.errors import (
    ForbiddenError,
    InvalidCredentialsError,
    SessionInvalidError,
    UnauthorizedError,
)
from app.models import User
from tests.conftest import OWNER_EMAIL, OWNER_PASSWORD


def test_store_creation_creates_zero_users_and_no_default_principal(store):
    with store.session() as db:
        assert db.scalar(select(func.count()).select_from(User)) == 0
    with pytest.raises(SessionInvalidError):
        auth.resolve_session(store, "00000000-0000-0000-0000-000000000000")
    with pytest.raises(InvalidCredentialsError):
        auth.authenticate(store, email="default@cognee.local", password="anything-123456")


def test_permission_service_rejects_missing_and_unknown_user_context(store, service, dataset):
    with pytest.raises(UnauthorizedError):
        service.authorize(None, dataset.id, "read")  # type: ignore[arg-type]
    with pytest.raises(UnauthorizedError):
        service.authorize("   ", dataset.id, "read")
    with pytest.raises(UnauthorizedError):
        service.authorize("unknown-user-id", dataset.id, "read")
    with pytest.raises(UnauthorizedError):
        service.effective_permissions("unknown-user-id", dataset.id)
    with pytest.raises(UnauthorizedError):
        service.list_authorized_datasets("unknown-user-id")


def test_new_member_never_inherits_owner_datasets_without_an_explicit_grant(
    store, service, owner, dataset, project
):
    owner_user = owner["user"]
    member = auth.create_member(
        store,
        actor_user_id=owner_user.id,
        email="fresh@dushu.test",
        password="Fresh-member-pass-2026!",
        display_name="新成员",
    )
    assert service.effective_permissions(member.id, dataset.id) == frozenset()
    assert service.list_authorized_datasets(member.id) == []
    with pytest.raises(ForbiddenError):
        service.authorize(member.id, dataset.id, "read")
    # Another user's project/dataset existence is not leaked through authorization as a hit.
    with pytest.raises(UnauthorizedError):
        service.authorize("", dataset.id, "read")


def test_session_resolution_never_invents_a_user_from_a_token(store):
    auth.bootstrap_owner(store, email=OWNER_EMAIL, password=OWNER_PASSWORD, display_name="所有者")
    with pytest.raises(SessionInvalidError):
        auth.resolve_session(store, "Bearer forged-token-value")


def test_application_code_never_calls_cognee_default_user_fallback():
    app_dir = Path(__file__).resolve().parents[2] / "app"
    offenders = []
    pattern = re.compile(r"get_default_user\s*\(")
    for path in app_dir.glob("*.py"):
        if pattern.search(path.read_text(encoding="utf-8")):
            offenders.append(path.name)
    assert offenders == [], f"default-user fallback referenced in {offenders}"
