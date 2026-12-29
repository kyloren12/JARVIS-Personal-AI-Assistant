"""Local reminders with a lightweight due-check loop."""

from __future__ import annotations

import asyncio
import logging
from typing import Any

from ..database import Database
from ..utils import clean_text, now_iso, parse_iso

logger = logging.getLogger("jarvis.reminders")


class ReminderService:
    def __init__(self, db: Database, notifications: Any, hub: Any):
        self.db = db
        self.notifications = notifications
        self.hub = hub

    @staticmethod
    def _row(row: dict[str, Any]) -> dict[str, Any]:
        return {
            "id": row["id"],
            "title": row["title"],
            "due_at": row["due_at"],
            "completed": bool(row["completed"]),
            "notified": bool(row["notified"]),
            "created_at": row["created_at"],
        }

    def list(self) -> list[dict[str, Any]]:
        rows = self.db.query(
            "SELECT * FROM reminders ORDER BY completed ASC, due_at ASC, id DESC LIMIT 200"
        )
        return [self._row(r) for r in rows]

    def get(self, reminder_id: int) -> dict[str, Any] | None:
        row = self.db.one("SELECT * FROM reminders WHERE id = ?", (reminder_id,))
        return self._row(row) if row else None

    def create(self, title: str, due_at: str) -> dict[str, Any]:
        clean_title = clean_text(title, 300)
        if not clean_title:
            raise ValueError("Reminder title cannot be empty")
        parsed = parse_iso(due_at)
        if not parsed:
            raise ValueError("due_at must be an ISO-8601 date and time")
        normalized = parsed.isoformat(timespec="seconds").replace("+00:00", "Z")
        reminder_id = self.db.execute(
            "INSERT INTO reminders(title, due_at, completed, notified, created_at) VALUES(?,?,0,0,?)",
            (clean_title, normalized, now_iso()),
        )
        return self.get(reminder_id) or {}

    def update(self, reminder_id: int, patch: dict[str, Any]) -> dict[str, Any] | None:
        row = self.db.one("SELECT * FROM reminders WHERE id = ?", (reminder_id,))
        if not row:
            return None
        title = clean_text(patch.get("title", row["title"]), 300) or row["title"]
        due_at = row["due_at"]
        if "due_at" in patch and patch["due_at"]:
            parsed = parse_iso(str(patch["due_at"]))
            if not parsed:
                raise ValueError("due_at must be an ISO-8601 date and time")
            due_at = parsed.isoformat(timespec="seconds").replace("+00:00", "Z")
            # Moving a reminder re-arms it.
            notified = 0
        else:
            notified = int(row["notified"])
        completed = int(bool(patch.get("completed", bool(row["completed"]))))
        if completed:
            notified = 1
        self.db.execute(
            "UPDATE reminders SET title = ?, due_at = ?, completed = ?, notified = ? WHERE id = ?",
            (title, due_at, completed, notified, reminder_id),
        )
        return self.get(reminder_id)

    def delete(self, reminder_id: int) -> bool:
        return self.db.execute_rowcount("DELETE FROM reminders WHERE id = ?", (reminder_id,)) > 0

    def check_due(self) -> list[dict[str, Any]]:
        """Mark due reminders as notified and send a notification. Returns fired reminders."""
        now = now_iso()
        due_rows = self.db.query(
            "SELECT * FROM reminders WHERE completed = 0 AND notified = 0 AND due_at <= ? ORDER BY due_at ASC LIMIT 20",
            (now,),
        )
        fired = []
        for row in due_rows:
            changed = self.db.execute_rowcount(
                "UPDATE reminders SET notified = 1 WHERE id = ? AND notified = 0", (row["id"],)
            )
            if not changed:
                continue
            fired.append(self._row({**row, "notified": 1}))
            self.notifications.notify(
                title="Reminder",
                message=row["title"],
                category="reminder",
                level="info",
                spoken=True,
                force=True,
            )
            self.notifications.record_event(
                "reminder", f"Reminder: {row['title']}", "info", {"reminder_id": row["id"]}
            )
        return fired

    async def run(self, stop_event: asyncio.Event) -> None:
        while not stop_event.is_set():
            try:
                self.check_due()
            except Exception:  # noqa: BLE001 - loop must keep running
                logger.exception("Reminder check failed")
            try:
                await asyncio.wait_for(stop_event.wait(), timeout=1.5)
            except asyncio.TimeoutError:
                pass
