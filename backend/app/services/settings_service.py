"""Persistent settings with encrypted API keys."""

from __future__ import annotations

import copy
import os
import threading
from typing import Any

from ..database import Database
from ..security import SecretVault, mask_secret
from ..settings_defaults import (
    PROVIDERS,
    SettingsError,
    default_settings,
    merge_settings,
)
from ..utils import dumps, loads, now_iso

ENV_KEYS = {
    "gemini": "GEMINI_API_KEY",
    "groq": "GROQ_API_KEY",
    "ollama": "OLLAMA_API_KEY",
}

PROVIDER_SETUP_URLS = {
    "gemini": "https://aistudio.google.com/app/apikey",
    "groq": "https://console.groq.com/keys",
    "ollama": "https://ollama.com/download",
}

PROVIDER_NAMES = {
    "gemini": "Google Gemini",
    "groq": "Groq",
    "ollama": "Ollama (local)",
}


class SettingsService:
    def __init__(self, db: Database, vault: SecretVault):
        self.db = db
        self.vault = vault
        self._lock = threading.RLock()
        self._cache: dict[str, Any] | None = None

    # ---------- loading & saving ----------
    def _load(self) -> dict[str, Any]:
        base = default_settings()
        row = self.db.one("SELECT value FROM settings WHERE key = ?", ("settings",))
        stored = loads(row["value"], {}) if row else {}
        if isinstance(stored, dict):
            for section, value in stored.items():
                if section in base and isinstance(base[section], dict) and isinstance(value, dict):
                    base[section].update(copy.deepcopy(value))
        if not self._cache:
            self._cache = base
            if not row:
                self._persist(base)
        return self._cache

    def _persist(self, settings: dict[str, Any]) -> None:
        # Never persist derived secret flags.
        clean = copy.deepcopy(settings)
        for provider in PROVIDERS:
            entry = clean.get("ai", {}).get(provider)
            if isinstance(entry, dict):
                entry.pop("has_api_key", None)
                entry.pop("api_key_hint", None)
                entry.pop("api_key", None)
        with self.db.connect() as conn:
            conn.execute(
                "INSERT INTO settings(key, value, updated_at) VALUES(?,?,?) "
                "ON CONFLICT(key) DO UPDATE SET value=excluded.value, updated_at=excluded.updated_at",
                ("settings", dumps(clean), now_iso()),
            )

    def ensure_loaded(self) -> None:
        with self._lock:
            self._load()

    def get(self) -> dict[str, Any]:
        """A deep copy of the current settings (safe for callers to read)."""
        with self._lock:
            return copy.deepcopy(self._load())

    def reload(self) -> dict[str, Any]:
        with self._lock:
            self._cache = None
            return copy.deepcopy(self._load())

    # ---------- API keys ----------
    def _secret_key_name(self, provider: str) -> str:
        return f"secret:{provider}_api_key"

    def get_api_key(self, provider: str) -> str:
        if provider not in PROVIDERS:
            return ""
        row = self.db.one("SELECT value FROM settings WHERE key = ?", (self._secret_key_name(provider),))
        if row and row.get("value"):
            try:
                decoded = self.vault.decrypt(row["value"])
                if decoded:
                    return decoded
            except Exception:  # noqa: BLE001 - corrupted secret is treated as missing
                pass
        env_name = ENV_KEYS.get(provider, "")
        return os.environ.get(env_name, "").strip() if env_name else ""

    def set_api_key(self, provider: str, api_key: str | None) -> None:
        if provider not in PROVIDERS:
            raise SettingsError(f"Unknown AI provider: {provider}")
        key = (api_key or "").strip()
        name = self._secret_key_name(provider)
        if not key:
            self.db.execute("DELETE FROM settings WHERE key = ?", (name,))
            return
        if len(key) > 600:
            raise SettingsError("API key is too long")
        encrypted = self.vault.encrypt(key)
        with self.db.connect() as conn:
            conn.execute(
                "INSERT INTO settings(key, value, updated_at) VALUES(?,?,?) "
                "ON CONFLICT(key) DO UPDATE SET value=excluded.value, updated_at=excluded.updated_at",
                (name, encrypted, now_iso()),
            )

    def provider_public(self, provider: str) -> dict[str, Any]:
        settings = self.get()
        entry = copy.deepcopy(settings["ai"][provider])
        key = self.get_api_key(provider)
        entry["has_api_key"] = bool(key)
        entry["api_key_hint"] = mask_secret(key)
        return entry

    def public(self) -> dict[str, Any]:
        settings = self.get()
        for provider in PROVIDERS:
            entry = settings["ai"][provider]
            key = self.get_api_key(provider)
            entry["has_api_key"] = bool(key)
            entry["api_key_hint"] = mask_secret(key)
        return settings

    # ---------- updates ----------
    def update(self, patch: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
        """Merge and persist a settings patch. Returns (public_settings, old_settings)."""
        with self._lock:
            current = copy.deepcopy(self._load())
            old = copy.deepcopy(current)
            merged = merge_settings(current, patch)
            self._persist(merged)
            self._cache = merged
            return self.public(), old
