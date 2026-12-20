"""Shared fixtures for core tests. Every store lives in pytest's disposable tmp_path."""

from __future__ import annotations

import pytest

from app import auth
from app.permissions import PermissionService
from app.storage import MetadataStore

OWNER_EMAIL = "owner@dushu.test"
OWNER_PASSWORD = "Owner-passphrase-2026!"
MEMBER_PASSWORD = "Member-passphrase-2026!"


@pytest.fixture
def store(tmp_path):
    metadata = MetadataStore(data_dir=tmp_path / "core-data")
    try:
        yield metadata
    finally:
        metadata.close()


@pytest.fixture
def owner(store):
    user = auth.bootstrap_owner(
        store, email=OWNER_EMAIL, password=OWNER_PASSWORD, display_name="所有者"
    )
    token = auth.authenticate(store, email=OWNER_EMAIL, password=OWNER_PASSWORD)
    return {"user": user, "token": token}


@pytest.fixture
def service(store):
    return PermissionService(store)


@pytest.fixture
def project(service, owner):
    return service.create_project(owner["user"].id, "示例项目")


@pytest.fixture
def dataset(service, owner, project):
    return service.create_dataset(owner["user"].id, project_id=project.id, display_name="项目资料")


def make_member(store, owner_id: str, email: str, display_name: str):
    user = auth.create_member(
        store,
        actor_user_id=owner_id,
        email=email,
        password=MEMBER_PASSWORD,
        display_name=display_name,
    )
    token = auth.authenticate(store, email=email, password=MEMBER_PASSWORD)
    return {"user": user, "token": token}
