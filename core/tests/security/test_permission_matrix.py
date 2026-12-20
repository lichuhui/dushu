"""Role matrix, concrete permissions, share boundary and edit conflicts (Step 08)."""

from __future__ import annotations

import pytest

from app import auth
from app.documents import DocumentService
from app.errors import ForbiddenError, StaleBaseHashError, ValidationError
from app.permissions import (
    ALL_PERMISSIONS,
    ROLE_TEMPLATES,
    PermissionService,
    canonical_uuid,
)
from tests.conftest import make_member


def test_role_template_matrix_is_enforced_by_the_server(store, service, owner, dataset):
    assert set(ROLE_TEMPLATES) == {"owner", "collaborative", "submit", "read_only", "ai"}
    assert ROLE_TEMPLATES["owner"] == ALL_PERMISSIONS
    assert ROLE_TEMPLATES["collaborative"] == frozenset({"read", "write"})
    assert ROLE_TEMPLATES["submit"] == frozenset({"read"})
    assert ROLE_TEMPLATES["read_only"] == frozenset({"read"})
    assert ROLE_TEMPLATES["ai"] == frozenset()

    owner_id = owner["user"].id
    for name, template in ROLE_TEMPLATES.items():
        if name == "owner":
            for permission in ("read", "write", "delete", "share"):
                assert service.authorize(owner_id, dataset.id, permission).id == dataset.id
            continue
        member = make_member(store, owner_id, f"{name}@dushu.test", f"角色-{name}")
        member_id = member["user"].id
        if name == "ai":
            ai = auth.create_ai_identity(store, actor_user_id=owner_id, display_name="核对助手")
            member_id = ai.id
            with pytest.raises(ForbiddenError):
                service.grant(owner_id, dataset.id, member_id, role_template="collaborative")
            with pytest.raises(ForbiddenError):
                service.grant(owner_id, dataset.id, member_id, permissions=["delete"])
            service.grant(owner_id, dataset.id, member_id, permissions=["read"])
            assert service.authorize(member_id, dataset.id, "read").id == dataset.id
            with pytest.raises(ForbiddenError):
                service.authorize(member_id, dataset.id, "write")
            continue
        service.grant(owner_id, dataset.id, member_id, role_template=name)
        for permission in template:
            assert service.authorize(member_id, dataset.id, permission).id == dataset.id
        for permission in set(ALL_PERMISSIONS) - set(template):
            with pytest.raises(ForbiddenError):
                service.authorize(member_id, dataset.id, permission)
        if name != "collaborative":
            with pytest.raises(ForbiddenError):
                service.grant(member_id, dataset.id, owner_id, permissions=["read"])


def test_dataset_id_must_be_canonical_and_share_is_required_to_grant(
    store, service, owner, dataset
):
    member = make_member(store, owner["user"].id, "read@dushu.test", "只读成员")
    other = make_member(store, owner["user"].id, "other-grant@dushu.test", "读成员")
    service.grant(owner["user"].id, dataset.id, member["user"].id, role_template="read_only")
    with pytest.raises(ForbiddenError):
        service.grant(member["user"].id, dataset.id, other["user"].id, permissions=["read"])
    with pytest.raises(ValidationError):
        canonical_uuid("项目资料")
    with pytest.raises(ValidationError):
        service.create_dataset(owner["user"].id, project_id=dataset.project_id, display_name=" ")
    with pytest.raises(ForbiddenError):
        service.grant(owner["user"].id, dataset.id, owner["user"].id, permissions=["read"])
    with pytest.raises(ValidationError):
        service.grant(owner["user"].id, dataset.id, member["user"].id, permissions=["admin"])
    # A grant can never target a different user's private dataset through display names.
    with pytest.raises(ValidationError):
        service.authorize(member["user"].id, "项目资料", "read")


def test_concurrent_edit_conflict_is_rejected_without_overwrite_or_merge(
    store, owner, dataset, tmp_path
):
    docs = DocumentService(store, data_dir=tmp_path / "space")
    uid = owner["user"].id
    base = docs.import_document(
        uid, dataset.id, filename="shared.txt", media_type="text/plain", text="base"
    )
    docs.process_pending()
    doc_id = base.document["id"]
    base_hash = base.version["content_hash"]

    winner = docs.update_document(
        uid,
        doc_id,
        base_hash=base_hash,
        filename="winner.txt",
        media_type="text/plain",
        text="winner edit",
    )
    assert winner.version["version"] == 2
    with pytest.raises(StaleBaseHashError):
        docs.update_document(
            uid,
            doc_id,
            base_hash=base_hash,
            filename="stale.txt",
            media_type="text/plain",
            text="stale whole replacement",
        )
    detail = docs.get_document(uid, doc_id)
    assert detail["current_version"] == 2
    assert [version["version"] for version in detail["versions"]] == [1, 2]
    assert detail["current_hash"] == winner.version["content_hash"]

    # Conflict resolution: save as a separate copy, never mutate the winner.
    copy = docs.import_document(
        uid,
        dataset.id,
        filename="conflict-copy.txt",
        media_type="text/plain",
        text="stale whole replacement",
        title="另存副本",
    )
    docs.process_pending()
    assert copy.document["id"] != doc_id
    assert docs.get_document(uid, doc_id)["current_version"] == 2
    assert len(docs.list_documents(uid, dataset.id)) == 2
    assert PermissionService(store).authorize(uid, dataset.id, "write").id == dataset.id
