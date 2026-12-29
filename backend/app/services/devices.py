"""One-time pairing and bearer tokens for future remote / Android clients."""

from __future__ import annotations

import hashlib
import hmac
import secrets
import threading
import time
from datetime import datetime, timezone
from typing import Any

from ..database import Database
from ..security import hash_token, new_device_token
from ..utils import new_id, now_iso

PAIRING_TTL_SECONDS = 300
MAX_PAIR_ATTEMPTS = 12
MAX_DEVICES = 10


class PairingError(ValueError):
    pass


class DeviceService:
    def __init__(self, db: Database):
        self.db = db
        self._lock = threading.RLock()
        self._pair_hash: str | None = None
        self._pair_expires: float = 0.0
        self._pair_attempts = 0

    @staticmethod
    def _device(row: dict[str, Any]) -> dict[str, Any]:
        return {
            "id": row["id"],
            "name": row["name"],
            "created_at": row["created_at"],
            "last_seen_at": row.get("last_seen_at"),
        }

    def list_devices(self) -> list[dict[str, Any]]:
        rows = self.db.query("SELECT * FROM devices ORDER BY created_at DESC")
        return [self._device(r) for r in rows]

    def status(self, remote_enabled: bool) -> dict[str, Any]:
        with self._lock:
            active = bool(self._pair_hash) and time.time() < self._pair_expires
            expires_at = (
                datetime.fromtimestamp(self._pair_expires, timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")
                if active
                else None
            )
        return {
            "items": self.list_devices(),
            "remote_access_enabled": remote_enabled,
            "pairing_active": active,
            "pairing_expires_at": expires_at,
        }

    def start_pairing(self) -> dict[str, Any]:
        with self._lock:
            if len(self.list_devices()) >= MAX_DEVICES:
                raise PairingError("The maximum number of paired devices has been reached. Revoke a device first.")
            code = f"{secrets.randbelow(1_000_000):06d}"
            self._pair_hash = hashlib.sha256(code.encode("utf-8")).hexdigest()
            self._pair_expires = time.time() + PAIRING_TTL_SECONDS
            self._pair_attempts = 0
            expires_at = (
                datetime.fromtimestamp(self._pair_expires, timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")
            )
        return {"code": code, "expires_at": expires_at, "expires_in_seconds": PAIRING_TTL_SECONDS}

    def pair(self, code: str, name: str) -> dict[str, Any]:
        clean_code = "".join(ch for ch in str(code or "") if ch.isdigit())[:6]
        clean_name = (name or "Companion device").strip()[:60] or "Companion device"
        with self._lock:
            if not self._pair_hash or time.time() >= self._pair_expires:
                self._pair_hash = None
                raise PairingError("No active pairing code. Generate a new code on the JARVIS computer.")
            self._pair_attempts += 1
            if self._pair_attempts > MAX_PAIR_ATTEMPTS:
                self._pair_hash = None
                raise PairingError("Too many incorrect pairing attempts. Generate a new code.")
            candidate = hashlib.sha256(clean_code.encode("utf-8")).hexdigest()
            if len(clean_code) != 6 or not hmac.compare_digest(candidate, self._pair_hash):
                raise PairingError("The pairing code is incorrect or has expired.")
            self._pair_hash = None
            self._pair_expires = 0.0
            self._pair_attempts = 0
            token = new_device_token()
            device_id = new_id()
            ts = now_iso()
            self.db.execute(
                "INSERT INTO devices(id, name, token_hash, created_at, last_seen_at) VALUES(?,?,?,?,?)",
                (device_id, clean_name, hash_token(token), ts, ts),
            )
            row = self.db.one("SELECT * FROM devices WHERE id = ?", (device_id,))
        return {"device": self._device(row or {}), "token": token}

    def verify_token(self, token: str) -> dict[str, Any] | None:
        if not token:
            return None
        row = self.db.one("SELECT * FROM devices WHERE token_hash = ?", (hash_token(token),))
        if not row:
            return None
        now = time.time()
        last = row.get("last_seen_at") or ""
        # Update last_seen_at at most once per minute to reduce writes.
        try:
            from ..utils import parse_iso

            last_dt = parse_iso(last)
            if not last_dt or now - last_dt.timestamp() > 60:
                self.db.execute("UPDATE devices SET last_seen_at = ? WHERE id = ?", (now_iso(), row["id"]))
        except Exception:  # noqa: BLE001
            pass
        return self._device(row)

    def revoke(self, device_id: str) -> bool:
        return self.db.execute_rowcount("DELETE FROM devices WHERE id = ?", (device_id,)) > 0
