"""Member private space and submission inbox stay isolated from project datasets (Step 08)."""

from __future__ import annotations

import pytest

from app.collaboration import InvitationService, MemberService
from app.documents import DocumentService
from app.errors import ForbiddenError
from tests.conftest import MEMBER_PASSWORD, make_member


def _invite_member(store, owner_id, dataset_id, template, email, name):
    inviter = InvitationService(store)
    created = inviter.create_invitation(
        owner_id,
        email=email,
        display_name=name,
        role_template=template,
        dataset_id=dataset_id,
    )
    return inviter.accept_invitation(created["invite_code"], password=MEMBER_PASSWORD)


def test_submit_role_receives_project_read_and_private_inbox_read_write(
    store, service, owner, dataset, tmp_path
):
    accepted = _invite_member(
        store, owner["user"].id, dataset.id, "submit", "submitter@dushu.test", "提交成员"
    )
    member_id = accepted["user"]["id"]
    private_id = accepted["workspace"]["private_dataset_id"]
    inbox_id = accepted["workspace"]["inbox_dataset_id"]

    assert service.authorize(member_id, dataset.id, "read").id == dataset.id
    for denied in ("write", "delete", "share"):
        with pytest.raises(ForbiddenError):
            service.authorize(member_id, dataset.id, denied)
    for allowed in ("read", "write", "delete", "share"):
        assert service.authorize(member_id, private_id, allowed).id == private_id
        assert service.authorize(member_id, inbox_id, allowed).id == inbox_id

    # Owner reads the submission inbox but can never read or write the member private space.
    assert service.authorize(owner["user"].id, inbox_id, "read").id == inbox_id
    with pytest.raises(ForbiddenError):
        service.authorize(owner["user"].id, private_id, "read")
    with pytest.raises(ForbiddenError):
        service.authorize(owner["user"].id, inbox_id, "write")

    other = make_member(store, owner["user"].id, "other@dushu.test", "其他成员")
    with pytest.raises(ForbiddenError):
        service.authorize(other["user"].id, private_id, "read")
    with pytest.raises(ForbiddenError):
        service.authorize(other["user"].id, inbox_id, "read")

    authorized_member = {item.id for item in service.list_authorized_datasets(member_id)}
    assert authorized_member == {dataset.id, private_id, inbox_id}
    authorized_owner = {item.id for item in service.list_authorized_datasets(owner["user"].id)}
    assert inbox_id in authorized_owner
    assert private_id not in authorized_owner


def test_submitted_document_lands_in_inbox_not_project_dataset(store, owner, dataset, tmp_path):
    accepted = _invite_member(
        store, owner["user"].id, dataset.id, "submit", "submitter@dushu.test", "提交成员"
    )
    member_id = accepted["user"]["id"]
    inbox_id = accepted["workspace"]["inbox_dataset_id"]
    docs = DocumentService(store, data_dir=tmp_path / "space")

    with pytest.raises(ForbiddenError):
        docs.import_document(
            member_id,
            dataset.id,
            filename="blocked.txt",
            media_type="text/plain",
            text="should not enter shared project dataset",
        )
    submission = docs.import_document(
        member_id,
        inbox_id,
        filename="submission.txt",
        media_type="text/plain",
        text="submission goes to inbox",
        title="成员提交",
    )
    docs.process_pending()
    doc_id = submission.document["id"]

    inbox_docs = docs.list_documents(owner["user"].id, inbox_id)
    assert [item["id"] for item in inbox_docs] == [doc_id]
    assert docs.list_documents(owner["user"].id, dataset.id) == []
    assert docs.get_document(owner["user"].id, doc_id)["id"] == doc_id
    # Owner sees it in inbox only; member sees their private inbox document.
    assert docs.get_document(member_id, doc_id)["id"] == doc_id


def test_member_listing_shows_concrete_permissions_and_status(store, service, owner, dataset):
    accepted = _invite_member(
        store, owner["user"].id, dataset.id, "collaborative", "collab@dushu.test", "协作成员"
    )
    from app import auth

    auth.authenticate(store, email="collab@dushu.test", password=MEMBER_PASSWORD)
    members = MemberService(store).list_members(owner["user"].id)
    collab = next(item for item in members if item["id"] == accepted["user"]["id"])
    assert collab["online"] is True
    assert collab["private_space_ready"] is True
    assert collab["inbox_ready"] is True
    sources = {row["source"]: row for row in collab["datasets"]}
    assert sources["private"]["is_private"] is True
    assert sources["inbox"]["is_inbox"] is True
    assert sources["grant"]["dataset_id"] == dataset.id
    assert sources["grant"]["permissions"] == ["read", "write"]
    assert all("password" not in key for key in collab)
    templates = {row["name"]: row for row in MemberService.role_templates()}
    assert templates["owner"]["permissions"] == ["delete", "read", "share", "write"]
    assert templates["collaborative"]["permissions"] == ["read", "write"]
    assert templates["submit"]["permissions"] == ["read"]
    assert templates["read_only"]["permissions"] == ["read"]
    assert templates["ai"]["permissions"] == []
    assert templates["submit"]["can_write"] is False
