"""Low-write maintenance gate used while a consistent backup snapshot is built (A43)."""

from __future__ import annotations

import json
import os
import tempfile
from datetime import UTC, datetime
from pathlib import Path

from app.errors import BackupMaintenanceError

MAINTENANCE_FILE = "backup-maintenance.json"


def _utc_now() -> str:
    return datetime.now(UTC).isoformat()


class MaintenanceGate:
    def __init__(self, data_dir: Path | str) -> None:
        self.path = Path(data_dir) / MAINTENANCE_FILE

    def current(self) -> dict[str, object] | None:
        if not self.path.exists():
            return None
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            return data if isinstance(data, dict) else {"reason": "backup"}
        except (OSError, json.JSONDecodeError):
            return {"reason": "backup"}

    def is_active(self) -> bool:
        return self.path.exists()

    def acquire(self, *, reason: str, backup_id: str | None = None) -> dict[str, object]:
        if self.path.exists():
            raise BackupMaintenanceError("备份维护窗口进行中, 请稍后重试")
        state = {
            "active": True,
            "reason": reason,
            "backup_id": backup_id,
            "started_at": _utc_now(),
        }
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fd, temp_name = tempfile.mkstemp(prefix=".backup-gate-", dir=str(self.path.parent))
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                json.dump(state, handle, ensure_ascii=False)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temp_name, self.path)
        finally:
            if os.path.exists(temp_name):
                os.unlink(temp_name)
        return state

    def release(self) -> None:
        self.path.unlink(missing_ok=True)

    def ensure_writes_allowed(self, *, operation: str = "write") -> None:
        active = self.current()
        if active is not None:
            reason = active.get("reason") or "backup"
            raise BackupMaintenanceError(
                f"备份低写入窗口进行中({reason}), 已暂停新的{operation}; 请稍后重试"
            )


def ensure_not_in_backup_maintenance(data_dir: Path | str, *, operation: str = "写入") -> None:
    MaintenanceGate(data_dir).ensure_writes_allowed(operation=operation)
