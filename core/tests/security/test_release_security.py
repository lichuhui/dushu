"""Release security regression cases: signatures, traversal, tamper and authorization."""

from __future__ import annotations

import base64
import hashlib
import json
from pathlib import Path

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

from app.backup import BackupService, BackupVerificationError, open_backup_archive
from app.deletion import DeletionService
from app.documents import DocumentService
from app.errors import ForbiddenError
from app.memory_governance import EncryptedExportService
from app.restore import RestoreService
from app.update import (
    UpdateService,
    UpdateVerificationError,
    canonical_manifest_bytes,
)
from tests.conftest import make_member

PINS = {"app": "1.2.0", "cognee": "1.0.0", "embedding": "e1", "config": "c1"}


def _signed_bundle(
    tmp_path: Path,
    private: Ed25519PrivateKey,
    *,
    files: dict[str, bytes] | None = None,
    mutate=None,
) -> tuple[Path, bytes]:
    bundle = tmp_path / "release-security-bundle"
    files_dir = bundle / "files"
    files_dir.mkdir(parents=True)
    payloads = files or {"payload.txt": b"release security payload"}
    for name, data in payloads.items():
        relative = Path(name)
        if relative.is_absolute() or relative.drive or relative.root or ".." in relative.parts:
            continue
        target = files_dir / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
    manifest = {
        "format": "dushu-update-v1",
        "version": "1.2.0",
        "release_id": "rel-sec",
        "pinned_versions": dict(PINS),
        "target_revision": "0010_backup_snapshots",
        "files": {name: hashlib.sha256(data).hexdigest() for name, data in payloads.items()},
    }
    if mutate is not None:
        mutate(manifest)
    signature = private.sign(canonical_manifest_bytes(manifest))
    manifest["signature"] = base64.b64encode(signature).decode("ascii")
    (bundle / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    public = private.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)
    return bundle, public


@pytest.mark.parametrize(
    "field,mutation",
    [
        ("version", "1.2.1"),
        ("release_id", "rel-tampered"),
        ("pinned_versions", {"app": "9.9.9", "cognee": "1.0.0", "embedding": "e1", "config": "c1"}),
        ("files", {"payload.txt": "0" * 64}),
        ("target_revision", "9999_tampered"),
        ("format", "dushu-update-v0"),
    ],
)
def test_signed_update_rejects_post_signature_manifest_tampering(
    store, owner, tmp_path, field, mutation
):
    private = Ed25519PrivateKey.generate()
    bundle, public = _signed_bundle(tmp_path, private)
    manifest_path = bundle / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest[field] = mutation
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    with pytest.raises(UpdateVerificationError):
        UpdateService(store).verify_update(owner["user"].id, bundle, public_key=public)


@pytest.mark.parametrize(
    "path",
    ["../escape.txt", "/absolute.txt", "nested/../../escape.txt", "a/../../b.txt"],
)
def test_signed_update_rejects_path_traversal_payload_names(store, owner, tmp_path, path):
    private = Ed25519PrivateKey.generate()
    bundle, public = _signed_bundle(tmp_path, private, files={path: b"escape payload"})
    with pytest.raises(UpdateVerificationError):
        UpdateService(store).verify_update(owner["user"].id, bundle, public_key=public)


@pytest.mark.parametrize("bad_key", [b"", b"short", b"0" * 32, b"not-a-key"])
def test_signed_update_rejects_invalid_public_key_bytes(store, owner, tmp_path, bad_key):
    private = Ed25519PrivateKey.generate()
    bundle, _ = _signed_bundle(tmp_path, private)
    with pytest.raises(UpdateVerificationError):
        UpdateService(store).verify_update(owner["user"].id, bundle, public_key=bad_key)


@pytest.mark.parametrize("position", ["header", "body", "truncated"])
def test_backup_archive_rejects_tampered_header_body_and_truncation(
    store, owner, tmp_path, position
):
    uid = owner["user"].id
    backup_dir = tmp_path / "backups"
    created = BackupService(store, backup_dir=backup_dir).create_backup(uid, kind="manual")
    archive = backup_dir / created["relative_path"]
    data = archive.read_bytes()
    if position == "header":
        tampered = b"BADHDR\n" + data[7:]
    elif position == "body":
        tampered = data[:-5] + bytes([data[-5] ^ 0xFF]) + data[-4:]
    else:
        tampered = data[:12]
    archive.write_bytes(tampered)
    with pytest.raises(BackupVerificationError):
        open_backup_archive(tampered, store.key)
    with pytest.raises(BackupVerificationError):
        RestoreService(store, backup_dir=backup_dir).restore_backup(
            uid, created["backup_id"], tmp_path / f"restore-{position}"
        )


@pytest.mark.parametrize(
    "action",
    [
        "backup_create",
        "backup_list",
        "backup_verify",
        "restore",
        "export",
        "delete_document",
        "replay_ledger",
        "update_verify",
    ],
)
def test_member_cannot_invoke_owner_release_operations(store, owner, dataset, tmp_path, action):
    uid = owner["user"].id
    member = make_member(store, uid, f"sec-{action}@dushu.test", "安全成员")["user"]
    backup_dir = tmp_path / "backups"
    backups = BackupService(store, backup_dir=backup_dir)
    created = backups.create_backup(uid, kind="manual")
    documents = DocumentService(store)
    submission = documents.import_document(
        uid,
        dataset.id,
        filename=f"sec-{action}.md",
        media_type="text/markdown",
        text="安全回归文档正文并不允许成员操作。",
        title="安全回归文档",
    )
    documents.process_pending()
    private = Ed25519PrivateKey.generate()
    bundle, public = _signed_bundle(tmp_path, private)

    with pytest.raises(ForbiddenError):
        if action == "backup_create":
            backups.create_backup(member.id, kind="manual")
        elif action == "backup_list":
            backups.list_backups(member.id)
        elif action == "backup_verify":
            backups.verify_backup(member.id, created["backup_id"])
        elif action == "restore":
            RestoreService(store, backup_dir=backup_dir).restore_backup(
                member.id, created["backup_id"], tmp_path / "member-restore"
            )
        elif action == "export":
            EncryptedExportService(store).export_project(
                member.id, dataset.project_id, passphrase="release-security-pass"
            )
        elif action == "delete_document":
            DeletionService(store).request_delete(member.id, submission.document["id"])
        elif action == "replay_ledger":
            DeletionService(store).replay_ledger_on_restore(member.id)
        else:
            UpdateService(store).verify_update(member.id, bundle, public_key=public)
