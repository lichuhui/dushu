"""Core-owned application metadata store (SQLite + Alembic).

The store is only opened by the single core service process; the data-directory lock from
Step 02 guarantees one writer. All schema changes go through Alembic revisions.
"""

from __future__ import annotations

import os
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, event, text
from sqlalchemy.engine import Engine, make_url
from sqlalchemy.orm import Session, sessionmaker

from app.crypto import configure_encryption, load_or_create_key, reset_encryption
from app.errors import ValidationError
from app.models import AuditEvent

MIGRATIONS_DIR = Path(__file__).resolve().parent / "migrations"

# Only routing/authorization metadata may enter the audit trail; document text, queries,
# answers, task bodies and model output are never accepted here.
ALLOWED_AUDIT_KEYS = frozenset(
    {
        "permissions",
        "role_template",
        "reason",
        "session_id",
        "dataset_id",
        "target_user_id",
        "version",
        "kind",
        "source",
        "data_class",
        "route",
        "model",
        "authorized",
        "evidence_count",
        "request_id",
        "status",
        "error_category",
        "rating",
        "mode",
        "origin",
        "job_id",
        "entry_count",
        "conflict_state",
        "consent_version",
        "invitation_kind",
        "device_id",
        "cache_cleared",
        "sessions_revoked",
        "active_tasks",
        "new_access_blocked",
        "host_online",
        "task_id",
        "task_status",
        "task_action",
        "event_id",
        "task_type",
        "notification_kind",
        "paused_tasks",
        "ambiguous_fields",
        "snapshot_id",
        "snapshot_state",
        "finding_id",
        "finding_count",
        "required_count",
        "finding_severity",
        "finding_category",
        "decision",
        "accepted_count",
        "new_version",
        "adoption_id",
        "document_id",
        "correction_id",
        "previous_entry_id",
        "corrected_entry_id",
        "export_id",
        "format_version",
        "document_count",
        "memory_count",
        "archive_sha256",
        "byte_size",
        "receipt_id",
        "stage",
        "stage_status",
        "attempts",
        "replayed_receipts",
        "removed_documents",
        "removed_files",
        "removed_memory_entries",
        "revoked_sessions",
        "invalidated_datasets",
        "invalidated_users",
        "physical_erasure_complete",
        "backup_files_present",
        "rotated_backups",
        "vacuumed",
        "backup_id",
        "backup_kind",
        "backup_status",
        "pruned_backups",
        "verified",
    }
)


def record_audit(
    session: Session,
    *,
    actor_user_id: str | None,
    action: str,
    target_type: str,
    target_id: str | None = None,
    outcome: str = "ok",
    detail: dict[str, object] | None = None,
) -> AuditEvent:
    safe_detail: dict[str, object] = {}
    for key, value in (detail or {}).items():
        if key in ALLOWED_AUDIT_KEYS and isinstance(value, (str, int, bool, list, type(None))):
            safe_detail[key] = value
    event = AuditEvent(
        actor_user_id=actor_user_id,
        action=action,
        target_type=target_type,
        target_id=target_id,
        outcome=outcome,
        detail=safe_detail,
    )
    session.add(event)
    return event


def _build_url(db_path: Path) -> str:
    path = db_path.resolve()
    path.parent.mkdir(parents=True, exist_ok=True)
    return f"sqlite+pysqlite:///{path.as_posix()}"


def build_engine(db_path: Path) -> Engine:
    url = _build_url(db_path)
    engine = create_engine(
        url,
        future=True,
        connect_args={"check_same_thread": False, "timeout": 5},
    )

    @event.listens_for(engine, "connect")
    def _apply_pragmas(dbapi_connection, _record) -> None:  # type: ignore[no-untyped-def]
        cursor = dbapi_connection.cursor()
        try:
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.execute("PRAGMA busy_timeout=5000")
        finally:
            cursor.close()

    return engine


class MetadataStore:
    """Owns one SQLite database file, its key file and its migration runner."""

    def __init__(
        self,
        *,
        db_path: Path | None = None,
        key_path: Path | None = None,
        data_dir: Path | None = None,
        auto_migrate: bool = True,
    ) -> None:
        if db_path is None:
            if data_dir is None:
                raise ValidationError("MetadataStore needs data_dir or db_path")
            base = Path(data_dir)
            db_path = base / "metadata.db"
            key_path = key_path or (base / "keys" / "metadata.key")
        if key_path is None:
            key_path = Path(db_path).parent / "keys" / "metadata.key"
        self.db_path = Path(db_path)
        self.data_dir = self.db_path.parent
        self.key_path = Path(key_path)
        self.key = load_or_create_key(self.key_path)
        configure_encryption(self.key)
        self.engine = build_engine(self.db_path)
        self._session_factory = sessionmaker(bind=self.engine, expire_on_commit=False, future=True)
        if auto_migrate:
            self.upgrade()

    def alembic_config(self) -> Config:
        config = Config()
        config.set_main_option("script_location", str(MIGRATIONS_DIR))
        config.set_main_option(
            "sqlalchemy.url",
            make_url(self.engine.url.render_as_string(hide_password=False)).render_as_string(
                hide_password=False
            ),
        )
        return config

    def upgrade(self, revision: str = "head") -> None:
        command.upgrade(self.alembic_config(), revision)

    def downgrade(self, revision: str) -> None:
        command.downgrade(self.alembic_config(), revision)

    def replace_database_bytes(self, database_bytes: bytes) -> None:
        """Atomically replace the SQLite database after a failed update rollback."""

        self.engine.dispose()
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        fd, temp_name = tempfile.mkstemp(prefix=".metadata-", dir=str(self.db_path.parent))
        try:
            with os.fdopen(fd, "wb") as handle:
                handle.write(database_bytes)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temp_name, self.db_path)
        finally:
            if os.path.exists(temp_name):
                os.unlink(temp_name)
        self.engine = build_engine(self.db_path)
        self._session_factory = sessionmaker(bind=self.engine, expire_on_commit=False, future=True)
        configure_encryption(self.key)

    def schema_revision(self) -> str | None:
        with self.engine.connect() as connection:
            try:
                row = connection.execute(text("SELECT version_num FROM alembic_version")).first()
            except Exception:
                return None
            return None if row is None else str(row[0])

    def check_health(self) -> bool:
        try:
            with self.engine.connect() as connection:
                connection.execute(text("SELECT 1"))
            return True
        except Exception:
            return False

    @contextmanager
    def session(self) -> Iterator[Session]:
        session = self._session_factory()
        try:
            yield session
            session.commit()
        except Exception:
            session.rollback()
            raise
        finally:
            session.close()

    def close(self) -> None:
        self.engine.dispose()
        reset_encryption()

    def __enter__(self) -> MetadataStore:
        return self

    def __exit__(self, *_exc: object) -> None:
        self.close()


__all__ = ["MIGRATIONS_DIR", "MetadataStore", "build_engine"]
