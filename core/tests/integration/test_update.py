"""Signed update verification, migration rehearsal and combined rollback (Step 12c)."""

from __future__ import annotations

import base64
import hashlib
import json
from pathlib import Path

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

from app.backup import BackupService
from app.errors import ForbiddenError, ValidationError
from app.update import (
    UpdateFailedRolledBack,
    UpdateRehearsalFailed,
    UpdateService,
    UpdateVerificationError,
    canonical_manifest_bytes,
)
from tests.conftest import make_member

PINS = {"app": "1.2.0", "cognee": "1.0.0", "embedding": "e1", "config": "c1"}


def _make_bundle(
    tmp_path: Path,
    private_key: Ed25519PrivateKey,
    *,
    version: str = "1.2.0",
    target_revision: str | None = "0010_backup_snapshots",
    payload: bytes = b"new application payload",
) -> tuple[Path, bytes]:
    bundle = tmp_path / f"bundle-{version}-{target_revision or 'none'}"
    files_dir = bundle / "files"
    files_dir.mkdir(parents=True)
    (files_dir / "payload.txt").write_bytes(payload)
    manifest = {
        "format": "dushu-update-v1",
        "version": version,
        "release_id": f"rel-{version}",
        "pinned_versions": PINS,
        "target_revision": target_revision,
        "files": {"payload.txt": hashlib.sha256(payload).hexdigest()},
    }
    signature = private_key.sign(canonical_manifest_bytes(manifest))
    manifest["signature"] = base64.b64encode(signature).decode("ascii")
    (bundle / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    public = private_key.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)
    return bundle, public


def test_verify_update_rejects_bad_signature_pins_payload_and_non_owner(store, owner, tmp_path):
    private = Ed25519PrivateKey.generate()
    bundle, public = _make_bundle(tmp_path, private)
    service = UpdateService(store)
    verified = service.verify_update(
        owner["user"].id, bundle, public_key=public, pinned_versions=PINS
    )
    assert verified["verified"] is True
    assert verified["version"] == "1.2.0"
    assert verified["pinned_versions"] == PINS
    assert verified["files"]["payload.txt"]

    wrong_pin = {**PINS, "app": "9.9.9"}
    with pytest.raises(UpdateVerificationError):
        service.verify_update(
            owner["user"].id, bundle, public_key=public, pinned_versions=wrong_pin
        )

    manifest_path = bundle / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    signature = bytearray(base64.b64decode(manifest["signature"]))
    signature[0] ^= 0xFF
    manifest["signature"] = base64.b64encode(bytes(signature)).decode("ascii")
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    with pytest.raises(UpdateVerificationError):
        service.verify_update(owner["user"].id, bundle, public_key=public)

    bundle2, public2 = _make_bundle(tmp_path, private, version="1.2.1")
    (bundle2 / "files" / "payload.txt").write_bytes(b"tampered payload")
    with pytest.raises(UpdateVerificationError):
        service.verify_update(owner["user"].id, bundle2, public_key=public2)

    member = make_member(store, owner["user"].id, "update-member@dushu.test", "更新成员")
    with pytest.raises(ForbiddenError):
        service.verify_update(member["user"].id, bundle2, public_key=public2)


def test_migration_rehearsal_runs_on_a_copy_and_rejects_unknown_revision(store, owner, tmp_path):
    service = UpdateService(store)
    uid = owner["user"].id
    live_revision = store.schema_revision()
    rehearsal_dir = tmp_path / "rehearsal"
    ok = service.rehearse_migration(uid, live_revision, rehearsal_dir=rehearsal_dir)
    assert ok["ok"] is True
    assert ok["rehearsal_revision"] == live_revision
    assert (rehearsal_dir / "rehearsal.db").is_file()
    assert store.schema_revision() == live_revision

    with pytest.raises(UpdateRehearsalFailed):
        service.rehearse_migration(uid, "9999_incompatible_revision")
    assert store.schema_revision() == live_revision
    with pytest.raises(ValidationError):
        service.rehearse_migration(uid, live_revision, rehearsal_dir=store.data_dir)


def test_signed_update_applies_to_staged_app_and_keeps_pre_update_backup(store, owner, tmp_path):
    uid = owner["user"].id
    private = Ed25519PrivateKey.generate()
    bundle, public = _make_bundle(tmp_path, private)
    active_app = tmp_path / "app"
    active_app.mkdir()
    (active_app / "old.txt").write_text("old application", encoding="utf-8")
    backup_dir = tmp_path / "backups"
    service = UpdateService(store, backup_dir=backup_dir)
    result = service.apply_update(
        uid,
        bundle,
        public_key=public,
        active_app_dir=active_app,
        pinned_versions=PINS,
    )
    assert result["applied"] is True
    assert result["version"] == "1.2.0"
    assert result["rehearsal"]["rehearsed"] is True
    assert (active_app / "old.txt").read_text(encoding="utf-8") == "old application"
    assert (active_app / "payload.txt").read_bytes() == b"new application payload"
    previous = Path(result["previous_app_dir"])
    assert previous.is_dir()
    assert (previous / "old.txt").is_file()
    assert not (previous / "payload.txt").exists()
    assert (
        BackupService(store, backup_dir=backup_dir).verify_backup(uid, result["backup_id"])["valid"]
        is True
    )


def test_migration_rehearsal_failure_leaves_app_and_storage_untouched(store, owner, tmp_path):
    uid = owner["user"].id
    private = Ed25519PrivateKey.generate()
    bundle, public = _make_bundle(tmp_path, private, target_revision="9999_incompatible_revision")
    active_app = tmp_path / "app-fail"
    active_app.mkdir()
    (active_app / "old.txt").write_text("old application", encoding="utf-8")
    backup_dir = tmp_path / "backups"
    service = UpdateService(store, backup_dir=backup_dir)
    before_revision = store.schema_revision()
    with pytest.raises(UpdateRehearsalFailed):
        service.apply_update(
            uid,
            bundle,
            public_key=public,
            active_app_dir=active_app,
            pinned_versions=PINS,
        )
    assert (active_app / "old.txt").is_file()
    assert not (active_app / "payload.txt").exists()
    assert not active_app.with_name(active_app.name + ".update-staging").exists()
    assert store.schema_revision() == before_revision
    assert not backup_dir.exists() or list(backup_dir.rglob("*.dushubackup")) == []


def test_failure_after_swap_rolls_back_application_and_storage_together(store, owner, tmp_path):
    uid = owner["user"].id
    private = Ed25519PrivateKey.generate()
    bundle, public = _make_bundle(tmp_path, private)
    active_app = tmp_path / "app-rollback"
    active_app.mkdir()
    (active_app / "old.txt").write_text("old application", encoding="utf-8")
    backup_dir = tmp_path / "backups"
    service = UpdateService(store, backup_dir=backup_dir)

    def fail_after_swap() -> None:
        raise RuntimeError("simulated post-swap failure")

    with pytest.raises(UpdateFailedRolledBack) as caught:
        service.apply_update(
            uid,
            bundle,
            public_key=public,
            active_app_dir=active_app,
            pinned_versions=PINS,
            after_swap_hook=fail_after_swap,
        )
    result = caught.value.result
    assert result["applied"] is False
    assert result["rolled_back"] is True
    assert result["storage_restored"] is True
    assert (active_app / "old.txt").is_file()
    assert not (active_app / "payload.txt").exists()
    assert not active_app.with_name(active_app.name + ".update-staging").exists()
    assert not active_app.with_name(active_app.name + ".pre-update-rollback").exists()
    assert store.check_health() is True
    with store.session() as db:
        from app.models import User

        owner_row = db.get(User, uid)
        assert owner_row is not None and owner_row.is_owner is True
    assert (
        BackupService(store, backup_dir=backup_dir).verify_backup(uid, result["backup_id"])["valid"]
        is True
    )
