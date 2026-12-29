"""Encryption, settings validation, and secret-handling tests."""

from __future__ import annotations

from pathlib import Path

from app.security import SecretVault, mask_secret


def test_secret_vault_roundtrip_and_mask(tmp_path: Path) -> None:
    vault = SecretVault(tmp_path / ".secret.key")
    token = vault.encrypt("AIzaSyExampleSecret1234")
    assert token != "AIzaSyExampleSecret1234"
    assert "AIzaSyExample" not in token
    assert vault.decrypt(token) == "AIzaSyExampleSecret1234"
    # A different key cannot decrypt the token.
    other = SecretVault(tmp_path / "other.key")
    assert other.decrypt(token) == ""
    assert mask_secret("AIzaSyExampleSecret1234") == "••••1234"
    assert mask_secret("") == ""


def test_settings_validation_and_clamps(client) -> None:
    bad = client.put("/api/settings", json={"camera": {"fps": "fast"}})
    assert bad.status_code == 422
    bad = client.put("/api/settings", json={"permissions": {"delete_file": "sometimes"}})
    assert bad.status_code == 422
    bad = client.put("/api/settings", json={"ai": {"routing_mode": "magic"}})
    assert bad.status_code == 422

    clamped = client.put("/api/settings", json={"camera": {"fps": 999}, "unknown_section": {"x": 1}})
    assert clamped.status_code == 200
    body = clamped.json()
    assert body["settings"]["camera"]["fps"] == 30
    assert "unknown_section" not in body["settings"]
    assert "providers" in body
    client.put("/api/settings", json={"camera": {"fps": 8}})

    # Protected secret fields cannot be injected through the generic settings endpoint.
    protected = client.put(
        "/api/settings",
        json={"ai": {"gemini": {"api_key": "INJECTED", "has_api_key": True, "api_key_hint": "hack", "model": "custom-model"}}},
    )
    assert protected.status_code == 200
    gemini = protected.json()["settings"]["ai"]["gemini"]
    assert gemini["model"] == "custom-model"
    assert gemini["has_api_key"] is False
    assert "INJECTED" not in protected.text
    client.put("/api/settings", json={"ai": {"gemini": {"model": "gemini-3.5-flash-lite"}}})


def test_api_key_is_encrypted_at_rest_and_masked(client, ctx, monkeypatch) -> None:
    async def no_network(provider: str, force: bool = False):
        return {"provider": provider, "models": [], "available": False, "last_error": None, "checked_at": 0.0}

    monkeypatch.setattr(ctx.providers, "refresh_provider", no_network)
    secret = "AIzaSyTEST_SECRET_DO_NOT_LEAK_9876"

    saved = client.put("/api/settings/api-key", json={"provider": "gemini", "api_key": secret})
    assert saved.status_code == 200
    assert secret not in saved.text
    provider = saved.json()["providers"]["providers"]["gemini"]
    assert provider["has_api_key"] is True
    assert provider["api_key_hint"] == "••••9876"

    row = ctx.db.one("SELECT value FROM settings WHERE key = ?", ("secret:gemini_api_key",))
    assert row is not None
    assert secret not in row["value"]
    assert ctx.settings.get_api_key("gemini") == secret

    public = client.get("/api/settings")
    assert public.status_code == 200
    assert secret not in public.text
    assert public.json()["settings"]["ai"]["gemini"]["api_key_hint"] == "••••9876"

    cleared = client.put("/api/settings/api-key", json={"provider": "gemini", "api_key": ""})
    assert cleared.status_code == 200
    assert cleared.json()["providers"]["providers"]["gemini"]["has_api_key"] is False
    assert ctx.db.one("SELECT value FROM settings WHERE key = ?", ("secret:gemini_api_key",)) is None
    assert ctx.settings.get_api_key("gemini") == ""
