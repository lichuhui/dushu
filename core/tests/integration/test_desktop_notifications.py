"""A35 durable desktop notification hand-off: at-most-once across restarts and sleep."""

from __future__ import annotations

from fastapi.testclient import TestClient

from app.desktop_notifications import DesktopNotificationService
from app.main import create_app
from app.models import TaskNotification
from app.runtime import LaunchConfig
from app.storage import MetadataStore

TOKEN = "desktop-notify-launch-token-2026"


def _add_notification(
    store: MetadataStore, user_id: str, dedup_key: str, title: str = "任务提醒"
) -> str:
    with store.session() as db:
        row = TaskNotification(
            user_id=user_id,
            task_id=None,
            kind="task_reminder",
            dedup_key=dedup_key,
            title=title,
            body=f"{title}: 请处理",
        )
        db.add(row)
        db.flush()
        return row.id


def test_desktop_notifications_are_pending_once_and_survive_restart(store, owner):
    service = DesktopNotificationService(store)
    uid = owner["user"].id
    first_id = _add_notification(store, uid, "task:t1:deadline24h", "任务将在24小时内到期")
    second_id = _add_notification(store, uid, "task:t1:overdue:first", "任务已逾期")

    pending = service.list_pending(uid)
    assert [item["id"] for item in pending] == [first_id, second_id]
    acked = service.acknowledge(uid, first_id)
    assert acked["acknowledged"] is True
    assert acked["already_acknowledged"] is False

    # Re-ack is idempotent and never duplicates a receipt.
    again = service.acknowledge(uid, first_id)
    assert again["already_acknowledged"] is True
    assert [item["id"] for item in service.list_pending(uid)] == [second_id]

    # A fresh store instance on the same data directory simulates service restart.
    reopened = MetadataStore(data_dir=store.data_dir)
    try:
        restarted = DesktopNotificationService(reopened)
        assert [item["id"] for item in restarted.list_pending(uid)] == [second_id]
        third_id = _add_notification(reopened, uid, "task:t2:returned:2", "任务被退回修改")
        assert [item["id"] for item in restarted.list_pending(uid)] == [second_id, third_id]
    finally:
        reopened.close()


def test_desktop_notifications_api_lists_and_acknowledges(tmp_path):
    data_dir = tmp_path / "desktop-api"
    data_dir.mkdir()
    headers = {"Authorization": f"Bearer {TOKEN}"}
    with TestClient(create_app(LaunchConfig(token=TOKEN, data_dir=data_dir))) as client:
        init = client.post(
            "/onboarding/initialize",
            headers=headers,
            json={
                "owner_email": "owner@dushu.test",
                "owner_password": "Owner-passphrase-2026!",
                "display_name": "所有者",
            },
        )
        assert init.status_code == 200
        login = client.post(
            "/account/login",
            headers=headers,
            json={"email": "owner@dushu.test", "password": "Owner-passphrase-2026!"},
        ).json()
        session = login["session_token"]
        store = client.app.state.metadata_store
        assert store is not None
        notification_id = _add_notification(store, init.json()["owner_id"], "task:api:1")

        session_headers = {**headers, "X-Dushu-Session": session}
        listed = client.get("/notifications/desktop", headers=session_headers)
        assert listed.status_code == 200
        assert [item["id"] for item in listed.json()["notifications"]] == [notification_id]

        acked = client.post(
            f"/notifications/desktop/{notification_id}/ack",
            headers=headers,
            json={"session_token": session},
        )
        assert acked.status_code == 200
        assert acked.json()["acknowledged"] is True
        after = client.get("/notifications/desktop", headers=session_headers)
        assert after.json()["notifications"] == []
