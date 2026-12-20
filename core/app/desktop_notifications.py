"""Durable desktop notification hand-off (A35).

The core owns the notification inbox/outbox in SQLite; this module records which inbox
events have already been shown as native desktop notifications. Receipts are stored in a
JSON file in the core data directory so a restart or sleep/wake cycle never replays an
already acknowledged event, while new events still surface exactly once.
"""

from __future__ import annotations

import json
import os
import tempfile
from datetime import UTC, datetime
from pathlib import Path

from app.errors import NotFoundError, ValidationError
from app.models import TaskNotification, User
from app.storage import MetadataStore

RECEIPTS_FILE = "desktop-receipts.json"


def _utc_now() -> str:
    return datetime.now(UTC).isoformat()


class DesktopNotificationService:
    def __init__(self, store: MetadataStore) -> None:
        self.store = store
        self.path = Path(store.data_dir) / "notifications" / RECEIPTS_FILE

    def _load(self) -> dict[str, dict[str, str]]:
        if not self.path.exists():
            return {}
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            # A corrupt receipt file must not cause duplicate desktop notifications.
            return {}
        return raw if isinstance(raw, dict) else {}

    def _save(self, receipts: dict[str, dict[str, str]]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fd, temp_name = tempfile.mkstemp(prefix=".desktop-receipts-", dir=str(self.path.parent))
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                json.dump(receipts, handle, ensure_ascii=False, sort_keys=True)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temp_name, self.path)
        finally:
            if os.path.exists(temp_name):
                os.unlink(temp_name)

    def list_pending(self, actor_user_id: str, *, limit: int = 20) -> list[dict[str, object]]:
        if limit < 1 or limit > 100:
            raise ValidationError("desktop notification limit must be between 1 and 100")
        receipts = self._load().get(actor_user_id, {})
        with self.store.session() as db:
            user = db.get(User, actor_user_id)
            if user is None or user.disabled:
                return []
            rows = db.query(TaskNotification).filter(TaskNotification.user_id == user.id)
            rows = rows.order_by(TaskNotification.created_at.asc(), TaskNotification.id.asc())
            pending: list[dict[str, object]] = []
            for row in rows.all():
                if row.dedup_key in receipts:
                    continue
                pending.append(
                    {
                        "id": row.id,
                        "task_id": row.task_id,
                        "kind": row.kind,
                        "dedup_key": row.dedup_key,
                        "title": row.title,
                        "body": row.body,
                        "created_at": row.created_at.isoformat() if row.created_at else None,
                        "read_at": row.read_at.isoformat() if row.read_at else None,
                    }
                )
                if len(pending) >= limit:
                    break
        return pending

    def acknowledge(self, actor_user_id: str, notification_id: str) -> dict[str, object]:
        with self.store.session() as db:
            user = db.get(User, actor_user_id)
            if user is None or user.disabled:
                raise NotFoundError("notification not found")
            row = db.get(TaskNotification, notification_id)
            if row is None or row.user_id != user.id:
                raise NotFoundError("notification not found")
            dedup_key = row.dedup_key
        receipts = self._load()
        user_receipts = receipts.setdefault(actor_user_id, {})
        already = dedup_key in user_receipts
        if not already:
            user_receipts[dedup_key] = _utc_now()
            self._save(receipts)
        return {
            "acknowledged": True,
            "already_acknowledged": already,
            "notification_id": notification_id,
            "dedup_key": dedup_key,
        }
