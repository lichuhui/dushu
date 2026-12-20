"""Cognee runtime configuration and portable snapshot checks."""

from __future__ import annotations

import base64
import json
import os
from pathlib import Path

from app.cognee_config import (
    COGNEE_VERSION,
    cognee_config_snapshot,
    configure_cognee_environment,
    write_config_snapshot,
)


def test_environment_redirects_roots_enables_acl_and_protects_key(tmp_path):
    paths = configure_cognee_environment(tmp_path / "data-home")
    assert paths.data_root.endswith(os.path.join("cognee", "data"))
    assert paths.system_root.endswith(os.path.join("cognee", "system"))
    assert paths.cache_root.endswith(os.path.join("cognee", "cache"))
    assert paths.logs_root.endswith(os.path.join("cognee", "logs"))
    assert os.environ["DATA_ROOT_DIRECTORY"] == paths.data_root
    assert os.environ["ENABLE_BACKEND_ACCESS_CONTROL"] == "true"
    assert os.environ["COGNEE_TRACING_ENABLED"] == "false"
    assert os.environ["ENABLE_TELEMETRY"] == "false"
    assert os.environ["FILE_ENCRYPTION_ENABLED"] == "true"
    assert os.environ["FILE_ENCRYPTION_PROVIDER"] == "local"
    raw_key_file = Path(paths.file_key_path).read_bytes()
    exported = base64.b64decode(os.environ["FILE_ENCRYPTION_KEY"])
    assert len(exported) == 32
    assert exported not in raw_key_file
    assert base64.b64encode(exported) not in raw_key_file


def test_snapshot_records_release_native_components_and_backends(tmp_path):
    snapshot = cognee_config_snapshot()
    assert snapshot["cognee_release"] == COGNEE_VERSION == "1.6.16"
    assert snapshot["pin"] == "cognee==1.6.16"
    assert snapshot["security_switches"]["ENABLE_BACKEND_ACCESS_CONTROL"].startswith("true")
    assert snapshot["storage_backends"]["relational"].startswith("sqlite")
    assert snapshot["storage_backends"]["vector"].startswith("lancedb")
    assert "embedding_configuration" in snapshot
    assert snapshot["file_encryption"]["provider"] == "local"
    assert snapshot["metadata_database_encryption"]["mechanism"].startswith("SQLite")
    native = snapshot["native_components"]
    assert native["cryptography"] and native["lancedb"] and native["pyarrow"]

    target = tmp_path / "snapshot.json"
    write_config_snapshot(target)
    loaded = json.loads(target.read_text(encoding="utf-8"))
    assert loaded["cognee_release"] == "1.6.16"
    assert loaded["data_layout"]["file_key_path"].startswith("<data_dir>")
    assert "secret" not in json.dumps(loaded).lower()


def test_checked_in_snapshot_matches_generator():
    repo_root = Path(__file__).resolve().parents[2]
    checked_in = json.loads(
        (repo_root / "docs" / "cognee-config-snapshot.json").read_text(encoding="utf-8")
    )
    generated = cognee_config_snapshot()
    assert checked_in["cognee_release"] == generated["cognee_release"] == "1.6.16"
    assert checked_in["storage_backends"] == generated["storage_backends"]
    assert checked_in["file_encryption"] == generated["file_encryption"]
    assert checked_in["data_layout"] == generated["data_layout"]
