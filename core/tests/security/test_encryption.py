"""At-rest protection evidence for metadata secrets (SEC-007, Step 03 validation)."""

from __future__ import annotations

import base64
import sys

import pytest
from sqlalchemy import text

from app import auth
from app.crypto import (
    KEY_BYTES,
    decrypt_text,
    encrypt_text,
    load_or_create_key,
)
from app.errors import DecryptionError, KeyProtectionError
from app.models import User
from tests.conftest import OWNER_EMAIL, OWNER_PASSWORD


def test_key_file_is_created_with_os_protection_and_never_contains_the_raw_key(tmp_path):
    key_path = tmp_path / "keys" / "metadata.key"
    key = load_or_create_key(key_path)
    assert len(key) == KEY_BYTES
    raw = key_path.read_bytes()
    assert key not in raw
    assert base64.b64encode(key) not in raw
    assert base64.urlsafe_b64encode(key) not in raw
    if sys.platform == "win32":
        assert b'"format": "dpapi-v1"' in raw or b'"format":"dpapi-v1"' in raw
    else:
        assert b"raw-file-v1" in raw
        assert key_path.stat().st_mode & 0o077 == 0
    # Reloading yields the same key; no silent rotation.
    assert load_or_create_key(key_path) == key


def test_corrupt_key_file_fails_closed(tmp_path):
    key_path = tmp_path / "metadata.key"
    key_path.write_text('{"format": "dpapi-v1", "protected": "not-base64!!"}', encoding="utf-8")
    with pytest.raises(KeyProtectionError):
        load_or_create_key(key_path)
    key_path.write_text('{"format": "unknown"}', encoding="utf-8")
    with pytest.raises(KeyProtectionError):
        load_or_create_key(key_path)


def test_aes_gcm_roundtrip_uses_unique_nonces_and_rejects_tampering():
    key = b"k" * KEY_BYTES
    first = encrypt_text("秘密-凭证-123", key)
    second = encrypt_text("秘密-凭证-123", key)
    assert first != second
    assert "秘密-凭证-123" not in first
    assert decrypt_text(first, key) == "秘密-凭证-123"
    assert decrypt_text(second, key) == "秘密-凭证-123"

    with pytest.raises(DecryptionError):
        decrypt_text(first, b"x" * KEY_BYTES)
    tampered = first[:-2] + ("AA" if not first.endswith("AA") else "BB")
    with pytest.raises(DecryptionError):
        decrypt_text(tampered, key)
    with pytest.raises(DecryptionError):
        decrypt_text("v2.abc.def", key)


def test_encrypted_column_never_writes_plaintext_to_the_sqlite_file(store):
    owner = auth.bootstrap_owner(
        store, email=OWNER_EMAIL, password=OWNER_PASSWORD, display_name="所有者"
    )
    secret_value = "cognee-随机凭证-唯一标记-9f3a7c"
    with store.session() as db:
        user = db.get(User, owner.id)
        assert user is not None
        user.cognee_credential_ciphertext = secret_value

    with store.engine.connect() as connection:
        raw_ciphertext = connection.execute(
            text("SELECT cognee_credential_ciphertext FROM users WHERE id = :id"),
            {"id": owner.id},
        ).scalar_one()
    assert raw_ciphertext != secret_value
    assert raw_ciphertext.startswith("v1.")
    assert secret_value not in raw_ciphertext

    database_bytes = store.db_path.read_bytes()
    assert secret_value.encode("utf-8") not in database_bytes
    assert base64.b64encode(secret_value.encode("utf-8")) not in database_bytes

    with store.session() as db:
        user = db.get(User, owner.id)
        assert user is not None
        assert user.cognee_credential_ciphertext == secret_value

    # Ciphertext is bound to the configured metadata key.
    with pytest.raises(DecryptionError):
        decrypt_text(raw_ciphertext, b"z" * KEY_BYTES)


def test_cognee_env_redirects_roots_protects_key_and_encrypts_files(tmp_path):
    """Cognee file encryption and key custody evidence (SEC-007, Step 03 validation)."""

    import io
    import os

    from app.cognee_config import configure_cognee_environment

    paths = configure_cognee_environment(tmp_path / "cognee-home")
    for env_name, expected in (
        ("DATA_ROOT_DIRECTORY", paths.data_root),
        ("SYSTEM_ROOT_DIRECTORY", paths.system_root),
        ("CACHE_ROOT_DIRECTORY", paths.cache_root),
        ("COGNEE_LOGS_DIR", paths.logs_root),
    ):
        assert os.environ[env_name] == expected
        assert str(tmp_path) in expected
    assert os.environ["ENABLE_BACKEND_ACCESS_CONTROL"] == "true"
    assert os.environ["COGNEE_TRACING_ENABLED"] == "false"
    assert os.environ["FILE_ENCRYPTION_ENABLED"] == "true"
    assert os.environ["FILE_ENCRYPTION_PROVIDER"] == "local"

    # The file key is DPAPI-wrapped on disk (same facility as the metadata key) and only
    # exported to the process environment in memory.
    key_path = tmp_path / "cognee-home" / "keys" / "cognee-file.key"
    raw_key_file = key_path.read_bytes()
    exported_key = base64.b64decode(os.environ["FILE_ENCRYPTION_KEY"])
    assert len(exported_key) == KEY_BYTES
    assert exported_key not in raw_key_file
    assert base64.b64encode(exported_key) not in raw_key_file
    assert load_or_create_key(key_path) == exported_key
    if sys.platform == "win32":
        assert b"dpapi-v1" in raw_key_file

    # Real Cognee 1.6.16 encryption classes read the configured environment.
    from cognee.infrastructure.files.encryption import (
        DecryptingReader,
        EnvelopeHeader,
        FileEncryptionConfig,
        LocalKeyProvider,
        encrypt_stream,
        is_envelope,
    )
    from cognee.infrastructure.files.encryption.envelope import MAGIC

    config = FileEncryptionConfig()
    assert config.enabled is True and config.provider == "local"
    assert config.key == os.environ["FILE_ENCRYPTION_KEY"]
    provider = LocalKeyProvider.from_config(config)
    data_key = provider.generate_data_key()
    header = EnvelopeHeader.build(
        chunk_size=1024,
        provider=provider.name,
        key_id=data_key.key_id,
        wrapped_key=data_key.wrapped,
    )
    secret = "Cognee 文件正文-绝密-唯一标记-0d5e4b".encode() * 200
    sink = io.BytesIO()
    encrypt_stream(io.BytesIO(secret), sink, data_key.plaintext, header)
    sealed = sink.getvalue()
    assert sealed.startswith(MAGIC) and is_envelope(sealed[: len(MAGIC)])
    assert secret[:60] not in sealed
    assert "绝密-唯一标记".encode() not in sealed
    unwrapped = provider.unwrap_data_key(data_key.wrapped, data_key.key_id)
    assert unwrapped == data_key.plaintext
    reader = DecryptingReader(io.BytesIO(sealed), header, unwrapped)
    try:
        assert reader.read() == secret
    finally:
        reader.close()
