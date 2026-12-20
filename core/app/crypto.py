"""At-rest protection for metadata secrets.

Dushu's application metadata database is SQLite. SQLite has no built-in page encryption and
the bundled SQLCipher wheels do not cover Windows CPython 3.12, so the selected approach
for P0 is:

* sensitive columns are encrypted application-side with AES-256-GCM (authenticated, random
  96-bit nonce, fixed AAD) through :class:`EncryptedText`;
* the 32-byte master key lives in a key file whose bytes are wrapped with Windows DPAPI
  (``CryptProtectData``, current-user scope, UI disabled). On non-Windows hosts the key is
  stored raw in a 0600 file so development can still run, and the file records which
  format it uses;
* non-sensitive identifiers remain queryable columns.

This protects secrets stored in individual columns and the key file at rest. It is not
full-database page encryption; that limitation is recorded in the plan and traceability
ledger rather than overstated here.
"""

from __future__ import annotations

import base64
import ctypes
import json
import os
import sys
import tempfile
from pathlib import Path

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from sqlalchemy import Text
from sqlalchemy.types import TypeDecorator

from app.errors import DecryptionError, EncryptionNotConfiguredError, KeyProtectionError

KEY_BYTES = 32
NONCE_BYTES = 12
_AAD = b"dushu:metadata:v1"
_DPAPI_ENTROPY = b"dushu:metadata:key:v1"
_CRYPTPROTECT_UI_FORBIDDEN = 0x1


class _DataBlob(ctypes.Structure):
    _fields_ = [("cbData", ctypes.c_uint32), ("pbData", ctypes.POINTER(ctypes.c_ubyte))]


def _dpapi_available() -> bool:
    return sys.platform == "win32"


def _dpapi_call(data: bytes, *, protect: bool) -> bytes:
    if not _dpapi_available():
        raise KeyProtectionError("Windows DPAPI is not available on this host")
    crypt32 = ctypes.WinDLL("crypt32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

    def make_blob(raw: bytes):  # type: ignore[no-untyped-def]
        buffer = ctypes.create_string_buffer(raw, len(raw))
        blob = _DataBlob(len(raw), ctypes.cast(buffer, ctypes.POINTER(ctypes.c_ubyte)))
        return blob, buffer

    in_blob, _in_buffer = make_blob(data)
    entropy_blob, _entropy_buffer = make_blob(_DPAPI_ENTROPY)
    out_blob = _DataBlob()
    if protect:
        crypt32.CryptProtectData.argtypes = [
            ctypes.POINTER(_DataBlob),
            ctypes.c_wchar_p,
            ctypes.POINTER(_DataBlob),
            ctypes.c_void_p,
            ctypes.c_void_p,
            ctypes.c_uint32,
            ctypes.POINTER(_DataBlob),
        ]
        crypt32.CryptProtectData.restype = ctypes.c_int
        ok = crypt32.CryptProtectData(
            ctypes.byref(in_blob),
            "Dushu metadata key",
            ctypes.byref(entropy_blob),
            None,
            None,
            _CRYPTPROTECT_UI_FORBIDDEN,
            ctypes.byref(out_blob),
        )
    else:
        crypt32.CryptUnprotectData.argtypes = [
            ctypes.POINTER(_DataBlob),
            ctypes.c_void_p,
            ctypes.POINTER(_DataBlob),
            ctypes.c_void_p,
            ctypes.c_void_p,
            ctypes.c_uint32,
            ctypes.POINTER(_DataBlob),
        ]
        crypt32.CryptUnprotectData.restype = ctypes.c_int
        ok = crypt32.CryptUnprotectData(
            ctypes.byref(in_blob),
            None,
            ctypes.byref(entropy_blob),
            None,
            None,
            _CRYPTPROTECT_UI_FORBIDDEN,
            ctypes.byref(out_blob),
        )
    if not ok:
        error = ctypes.get_last_error()
        raise KeyProtectionError(f"DPAPI call failed with Windows error {error}")
    try:
        return ctypes.string_at(out_blob.pbData, out_blob.cbData)
    finally:
        kernel32.LocalFree(out_blob.pbData)


def _write_private_atomic(path: Path, payload: dict[str, str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    data = json.dumps(payload, sort_keys=True).encode("utf-8")
    fd, temp_name = tempfile.mkstemp(prefix=".key-", dir=str(path.parent))
    try:
        if os.name == "nt":
            os.close(fd)
            with open(temp_name, "wb") as handle:
                handle.write(data)
        else:
            os.fchmod(fd, 0o600)
            with os.fdopen(fd, "wb") as handle:
                handle.write(data)
        os.replace(temp_name, path)
    finally:
        if os.path.exists(temp_name):
            os.unlink(temp_name)


def load_or_create_key(path: Path) -> bytes:
    """Return the 32-byte master key, creating a protected key file on first use.

    On Windows the file stores only a DPAPI-wrapped blob; the raw key never touches disk.
    A corrupt or foreign file raises :class:`KeyProtectionError` instead of silently
    rotating the key (which would make existing ciphertext unreadable).
    """

    path = Path(path)
    if path.exists():
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
            if payload.get("format") == "dpapi-v1":
                if not _dpapi_available():
                    raise KeyProtectionError("key file requires Windows DPAPI on this host")
                raw = _dpapi_call(base64.b64decode(payload["protected"]), protect=False)
            elif payload.get("format") == "raw-file-v1":
                raw = base64.b64decode(payload["key"])
            else:
                raise KeyProtectionError("unrecognised key file format")
        except KeyProtectionError:
            raise
        except Exception as exc:  # corrupted JSON / base64 / DPAPI failure
            raise KeyProtectionError(
                f"cannot read metadata key file: {type(exc).__name__}"
            ) from exc
        if len(raw) != KEY_BYTES:
            raise KeyProtectionError("metadata key file does not contain a 32-byte key")
        return raw

    key = os.urandom(KEY_BYTES)
    if _dpapi_available():
        payload = {
            "format": "dpapi-v1",
            "protected": base64.b64encode(_dpapi_call(key, protect=True)).decode("ascii"),
        }
    else:
        payload = {"format": "raw-file-v1", "key": base64.b64encode(key).decode("ascii")}
    _write_private_atomic(path, payload)
    return key


def encrypt_text(plaintext: str, key: bytes) -> str:
    nonce = os.urandom(NONCE_BYTES)
    ciphertext = AESGCM(key).encrypt(nonce, plaintext.encode("utf-8"), _AAD)
    return "v1.{}.{}".format(
        base64.urlsafe_b64encode(nonce).decode("ascii").rstrip("="),
        base64.urlsafe_b64encode(ciphertext).decode("ascii").rstrip("="),
    )


def decrypt_text(token: str, key: bytes) -> str:
    try:
        version, nonce_part, ciphertext_part = token.split(".", 2)
        if version != "v1":
            raise ValueError("unsupported ciphertext version")
        nonce = base64.urlsafe_b64decode(nonce_part + "=" * (-len(nonce_part) % 4))
        ciphertext = base64.urlsafe_b64decode(ciphertext_part + "=" * (-len(ciphertext_part) % 4))
        return AESGCM(key).decrypt(nonce, ciphertext, _AAD).decode("utf-8")
    except (InvalidTag, ValueError, UnicodeDecodeError) as exc:
        raise DecryptionError("encrypted value could not be decrypted with this key") from exc


_active_key: bytes | None = None


def configure_encryption(key: bytes) -> None:
    """Install the process-wide key used by :class:`EncryptedText` columns."""

    global _active_key
    if len(key) != KEY_BYTES:
        raise EncryptionNotConfiguredError("encryption key must be exactly 32 bytes")
    _active_key = bytes(key)


def reset_encryption() -> None:
    global _active_key
    _active_key = None


def active_key() -> bytes:
    if _active_key is None:
        raise EncryptionNotConfiguredError("metadata encryption key is not configured")
    return _active_key


class EncryptedText(TypeDecorator):
    """SQLAlchemy column type: AES-GCM ciphertext at rest, plaintext str in Python."""

    impl = Text
    cache_ok = False

    def process_bind_param(self, value, dialect):  # type: ignore[no-untyped-def]
        if value is None:
            return None
        if not isinstance(value, str):
            raise TypeError("EncryptedText only accepts str or None")
        return encrypt_text(value, active_key())

    def process_result_value(self, value, dialect):  # type: ignore[no-untyped-def]
        if value is None:
            return None
        return decrypt_text(value, active_key())
