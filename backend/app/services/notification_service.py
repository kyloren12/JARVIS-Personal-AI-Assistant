"""Environmental events, notifications, and quiet hours."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from ..database import Database
from ..events import EventHub
from ..utils import clean_text, dumps, loads, now_iso

VISION_EVENT_TYPES = (
    "motion",
    "motion_stopped",
    "person_entered",
    "person_left",
    "object",
    "gesture",
    "inactivity",
    "camera_error",
)

NOTIFICATION_LEVELS = {"info", "success", "warning", "error"}


class NotificationService:
    def __init__(self, db: Database, hub: EventHub, settings_service: Any):
        self.db = db
        self.hub = hub
        self.settings = settings_service

    # ---------- events ----------
    @staticmethod
    def _event(row: dict[str, Any]) -> dict[str, Any]:
        return {
            "id": row["id"],
            "type": row["type"],
            "level": row["level"],
            "message": row["message"],
            "data": loads(row.get("data"), {}) or {},
            "created_at": row["created_at"],
        }

    def record_event(
        self,
        event_type: str,
        message: str,
        level: str = "info",
        data: dict[str, Any] | None = None,
        publish: bool = True,
    ) -> dict[str, Any]:
        if level not in {"info", "warning", "error"}:
            level = "info"
        ts = now_iso()
        event_id = self.db.execute(
            "INSERT INTO events(type, level, message, data, created_at) VALUES(?,?,?,?,?)",
            (event_type, level, clean_text(message, 1000), dumps(data or {}), ts),
        )
        row = self.db.one("SELECT * FROM events WHERE id = ?", (event_id,))
        event = self._event(row or {})
        if publish:
            self.hub.publish("event", event)
        return event

    def list_events(self, limit: int = 50, event_type: str | None = None, vision_only: bool = False) -> list[dict[str, Any]]:
        limit = max(1, min(int(limit or 50), 500))
        if event_type:
            rows = self.db.query(
                "SELECT * FROM events WHERE type = ? ORDER BY id DESC LIMIT ?", (event_type, limit)
            )
        elif vision_only:
            placeholders = ",".join("?" for _ in VISION_EVENT_TYPES)
            rows = self.db.query(
                f"SELECT * FROM events WHERE type IN ({placeholders}) ORDER BY id DESC LIMIT ?",
                (*VISION_EVENT_TYPES, limit),
            )
        else:
            rows = self.db.query("SELECT * FROM events ORDER BY id DESC LIMIT ?", (limit,))
        return [self._event(r) for r in rows]

    # ---------- quiet hours ----------
    @staticmethod
    def _in_quiet_hours(settings: dict[str, Any]) -> bool:
        cfg = settings.get("notifications", {})
        if not cfg.get("quiet_hours_enabled"):
            return False
        try:
            start_h, start_m = [int(x) for x in str(cfg.get("quiet_start", "22:00")).split(":")[:2]]
            end_h, end_m = [int(x) for x in str(cfg.get("quiet_end", "07:00")).split(":")[:2]]
        except (ValueError, TypeError):
            return False
        now = datetime.now()
        minutes = now.hour * 60 + now.minute
        start = start_h * 60 + start_m
        end = end_h * 60 + end_m
        if start == end:
            return False
        if start < end:
            return start <= minutes < end
        return minutes >= start or minutes < end

    # ---------- notifications ----------
    @staticmethod
    def _notification(row: dict[str, Any]) -> dict[str, Any]:
        return {
            "id": row["id"],
            "category": row["category"],
            "title": row["title"],
            "message": row["message"],
            "level": row["level"],
            "read": bool(row["read"]),
            "created_at": row["created_at"],
        }

    def notify(
        self,
        title: str,
        message: str,
        category: str = "system",
        level: str = "info",
        spoken: bool = False,
        force: bool = False,
    ) -> dict[str, Any] | None:
        """Create a notification, respecting quiet hours. Returns None if suppressed by quiet hours."""
        if level not in NOTIFICATION_LEVELS:
            level = "info"
        clean_title = clean_text(title, 160) or "JARVIS"
        clean_message = clean_text(message, 1000)
        settings = self.settings.get()
        suppress = self._in_quiet_hours(settings) and category not in {"reminder", "security"} and not force
        ts = now_iso()
        if suppress:
            # Quiet hours: keep it in the drawer, but do not push or speak it now.
            nid = self.db.execute(
                "INSERT INTO notifications(category, title, message, level, read, created_at) VALUES(?,?,?,?,?,?)",
                (category, clean_title, clean_message, level, 0, ts),
            )
            row = self.db.one("SELECT * FROM notifications WHERE id = ?", (nid,))
            return self._notification(row or {})
        nid = self.db.execute(
            "INSERT INTO notifications(category, title, message, level, read, created_at) VALUES(?,?,?,?,?,?)",
            (category, clean_title, clean_message, level, 0, ts),
        )
        row = self.db.one("SELECT * FROM notifications WHERE id = ?", (nid,))
        notification = self._notification(row or {})
        self.hub.publish("notification", notification)
        if (spoken or settings["voice"].get("spoken_notifications")) and category not in {"task"}:
            self.hub.publish("speak", {"text": f"{clean_title}. {clean_message}", "category": category})
        return notification

    def list_notifications(self, unread_only: bool = False, limit: int = 50) -> dict[str, Any]:
        limit = max(1, min(int(limit or 50), 200))
        if unread_only:
            rows = self.db.query("SELECT * FROM notifications WHERE read = 0 ORDER BY id DESC LIMIT ?", (limit,))
        else:
            rows = self.db.query("SELECT * FROM notifications ORDER BY id DESC LIMIT ?", (limit,))
        unread = int(self.db.scalar("SELECT COUNT(*) FROM notifications WHERE read = 0", default=0))
        return {"items": [self._notification(r) for r in rows], "unread_count": unread}

    def mark_read(self, notification_id: int) -> dict[str, Any] | None:
        changed = self.db.execute_rowcount("UPDATE notifications SET read = 1 WHERE id = ?", (notification_id,))
        if not changed:
            return None
        row = self.db.one("SELECT * FROM notifications WHERE id = ?", (notification_id,))
        return self._notification(row) if row else None

    def mark_all_read(self) -> int:
        return self.db.execute_rowcount("UPDATE notifications SET read = 1 WHERE read = 0")

    def delete_notification(self, notification_id: int) -> bool:
        return self.db.execute_rowcount("DELETE FROM notifications WHERE id = ?", (notification_id,)) > 0

    def unread_count(self) -> int:
        return int(self.db.scalar("SELECT COUNT(*) FROM notifications WHERE read = 0", default=0))

    def prune(self, retain_days: int) -> dict[str, int]:
        """Delete old events and read notifications beyond the retention window."""
        from datetime import timedelta, timezone

        days = max(1, int(retain_days or 30))
        cutoff = (datetime.now(timezone.utc) - timedelta(days=days)).isoformat(timespec="seconds").replace("+00:00", "Z")
        events_deleted = self.db.execute_rowcount("DELETE FROM events WHERE created_at < ?", (cutoff,))
        notes_deleted = self.db.execute_rowcount("DELETE FROM notifications WHERE created_at < ? AND read = 1", (cutoff,))
        history_deleted = self.db.execute_rowcount("DELETE FROM action_history WHERE created_at < ?", (cutoff,))
        usage_deleted = self.db.execute_rowcount("DELETE FROM ai_usage WHERE created_at < ?", (cutoff,))
        return {"events": events_deleted, "notifications": notes_deleted, "action_history": history_deleted, "ai_usage": usage_deleted}
