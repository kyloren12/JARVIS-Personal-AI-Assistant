"""Default settings and merge/validation helpers."""

from __future__ import annotations

import copy
from typing import Any

PROVIDERS = ("gemini", "groq", "ollama")
PERMISSION_LEVELS = ("automatic", "confirm", "blocked")

GESTURE_COMMANDS_DEFAULT = {
    "open_palm": "pause_listening",
    "thumbs_up": "confirm_action",
    "fist": "stop_interaction",
    "pointing": "identify_object",
}

PERMISSION_DEFAULTS = {
    "open_application": "automatic",
    "close_application": "confirm",
    "open_website": "automatic",
    "search_files": "automatic",
    "recent_project": "automatic",
    "read_document": "automatic",
    "create_note": "automatic",
    "remember": "automatic",
    "system_info": "automatic",
    "wait": "automatic",
    "type_text": "confirm",
    "run_script": "confirm",
    "delete_file": "confirm",
    "send_message": "confirm",
    "send_email": "confirm",
    "make_purchase": "confirm",
    "upload_file": "confirm",
    "install_software": "confirm",
    "change_security": "confirm",
    "publish_deploy": "confirm",
    "access_credentials": "blocked",
    "irreversible_operation": "confirm",
}


def default_settings() -> dict[str, Any]:
    return copy.deepcopy(
        {
            "general": {"assistant_name": "JARVIS", "user_name": "Sir"},
            "camera": {
                "device_index": 0,
                "width": 640,
                "height": 480,
                "fps": 8,
                "mode": "on_demand",
                "motion_sensitivity": 35,
                "min_motion_area": 500,
                "zones": [],
                "pause_when_idle": True,
                "idle_seconds": 120,
                "detect_objects": True,
                "detect_hands": True,
                "gesture_commands": dict(GESTURE_COMMANDS_DEFAULT),
            },
            "voice": {
                "push_to_talk": True,
                "wake_word_enabled": False,
                "wake_word": "jarvis",
                "language": "en-US",
                "rate": 1.0,
                "volume": 0.9,
                "tts_provider": "browser",
                "stt_provider": "browser",
                "whisper_model": "base",
                "spoken_notifications": False,
            },
            "ai": {
                "routing_mode": "auto",
                "preferred_provider": "groq",
                "allow_fallback": True,
                "gemini": {"enabled": True, "model": "gemini-3.5-flash-lite"},
                "groq": {"enabled": True, "model": "llama-3.3-70b-versatile"},
                "ollama": {
                    "enabled": True,
                    "base_url": "http://127.0.0.1:11434",
                    "model": "llama3.2:3b",
                },
            },
            "permissions": dict(PERMISSION_DEFAULTS),
            "automation": {
                "allowed_roots": ["~/Desktop", "~/Documents", "~/Downloads", "~/Projects"],
                "custom_apps": [],
            },
            "privacy": {
                "memory_enabled": True,
                "auto_extract_memory": False,
                "save_snapshots": False,
                "retain_days": 30,
                "cloud_scene_analysis": False,
            },
            "notifications": {
                "quiet_hours_enabled": False,
                "quiet_start": "22:00",
                "quiet_end": "07:00",
                "motion": False,
                "tasks": True,
                "system": True,
            },
            "startup": {"launch_on_startup": False, "start_minimized": False},
            "appearance": {"fullscreen_default": False, "reduced_motion": False},
            "resources": {"cpu_limit_percent": 60, "low_power_mode": False},
            "remote": {"enabled": False},
        }
    )


PROTECTED_AI_KEYS = {"api_key", "has_api_key", "api_key_hint"}

# Numeric limits used when merging user input.
NUMERIC_LIMITS = {
    ("camera", "device_index"): (0, 16),
    ("camera", "width"): (160, 3840),
    ("camera", "height"): (120, 2160),
    ("camera", "fps"): (1, 30),
    ("camera", "motion_sensitivity"): (1, 100),
    ("camera", "min_motion_area"): (20, 500000),
    ("camera", "idle_seconds"): (5, 86400),
    ("voice", "rate"): (0.5, 2.0),
    ("voice", "volume"): (0.0, 1.0),
    ("privacy", "retain_days"): (1, 3650),
    ("resources", "cpu_limit_percent"): (5, 100),
}


class SettingsError(ValueError):
    pass


def _is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _merge_section(key: str, current: Any, patch: Any, defaults: Any, section: str | None = None) -> Any:
    """Merge a nested section, accepting only known keys and checking types."""
    if isinstance(defaults, dict) and isinstance(patch, dict):
        base = copy.deepcopy(current) if isinstance(current, dict) else copy.deepcopy(defaults)
        if key == "permissions":
            for k, v in patch.items():
                if k not in base:
                    continue
                if v not in PERMISSION_LEVELS:
                    raise SettingsError(f"Invalid permission level for {k}: {v!r}")
                base[k] = v
            return base
        if key == "gesture_commands":
            for k, v in patch.items():
                if k in base and isinstance(v, str):
                    base[k] = v[:64]
            return base
        for k, v in patch.items():
            if k not in defaults:
                continue
            if key == "ai" and k in PROVIDERS and isinstance(v, dict) and isinstance(base.get(k), dict):
                for pk, pv in v.items():
                    if pk in PROTECTED_AI_KEYS or pk not in defaults[k]:
                        continue
                    base[k][pk] = _coerce_leaf(("ai", k, pk), base[k][pk], pv)
                continue
            base[k] = _merge_section(k, base.get(k), v, defaults[k], section or key)
        return base
    if isinstance(defaults, list):
        if not isinstance(patch, list):
            raise SettingsError(f"Expected a list for '{key}'")
        return copy.deepcopy(patch)
    return _coerce_leaf(((section or key), key) if section else (key,), current, patch, defaults)


def _coerce_leaf(path: tuple[str, ...], current: Any, value: Any, default: Any = None) -> Any:
    """Coerce/validate a single settings value against the default's type."""
    key = path[-1]
    reference = default if default is not None else current
    full_key = (path[0], key) if len(path) >= 2 else None
    if isinstance(reference, bool):
        if not isinstance(value, bool):
            raise SettingsError(f"Expected true or false for '{key}'")
        return value
    if isinstance(reference, (int, float)):
        if not _is_number(value):
            raise SettingsError(f"Expected a number for '{key}'")
        number = float(value)
        if full_key in NUMERIC_LIMITS:
            low, high = NUMERIC_LIMITS[full_key]
            number = max(low, min(high, number))
        elif key == "zones":
            pass
        if isinstance(reference, int):
            return int(round(number))
        return round(number, 3)
    if isinstance(reference, str):
        if not isinstance(value, str):
            raise SettingsError(f"Expected text for '{key}'")
        return value.strip()[:500]
    return value


def merge_settings(current: dict[str, Any], patch: dict[str, Any]) -> dict[str, Any]:
    """Return validated settings after merging a partial patch. Raises SettingsError."""
    defaults = default_settings()
    if not isinstance(patch, dict):
        raise SettingsError("Settings patch must be an object")
    merged = copy.deepcopy(current)
    for section, section_patch in patch.items():
        if section not in defaults:
            continue
        if section == "ai" and isinstance(section_patch, dict):
            # The router-level routing preferences live alongside providers.
            for k, v in section_patch.items():
                if k in PROVIDERS:
                    if not isinstance(v, dict):
                        continue
                    provider_current = merged["ai"].get(k, {})
                    provider_default = defaults["ai"][k]
                    merged["ai"][k] = _merge_section(k, provider_current, v, provider_default)
                elif k in defaults["ai"]:
                    merged["ai"][k] = _coerce_leaf(("ai", k), merged["ai"].get(k), v, defaults["ai"][k])
            continue
        merged[section] = _merge_section(section, merged.get(section), section_patch, defaults[section], section)
    _validate_merged(merged)
    return merged


def _validate_merged(settings: dict[str, Any]) -> None:
    ai = settings["ai"]
    if ai["routing_mode"] not in {"auto", "local_only", "prefer_provider"}:
        raise SettingsError("routing_mode must be auto, local_only, or prefer_provider")
    if ai["preferred_provider"] not in PROVIDERS:
        raise SettingsError("preferred_provider must be gemini, groq, or ollama")
    voice = settings["voice"]
    if voice["tts_provider"] not in {"browser", "system"}:
        raise SettingsError("tts_provider must be browser or system")
    if voice["stt_provider"] not in {"browser", "whisper"}:
        raise SettingsError("stt_provider must be browser or whisper")
    camera = settings["camera"]
    if camera["mode"] not in {"on_demand", "continuous"}:
        raise SettingsError("camera.mode must be on_demand or continuous")
    zones = camera.get("zones") or []
    if not isinstance(zones, list):
        raise SettingsError("camera.zones must be a list")
    clean_zones = []
    for idx, zone in enumerate(zones[:20]):
        if not isinstance(zone, dict):
            continue
        try:
            x = max(0, int(float(zone.get("x", 0))))
            y = max(0, int(float(zone.get("y", 0))))
            w = max(1, int(float(zone.get("w", camera["width"]))))
            h = max(1, int(float(zone.get("h", camera["height"]))))
        except (TypeError, ValueError):
            continue
        clean_zones.append({"name": str(zone.get("name") or f"Zone {idx + 1}")[:40], "x": x, "y": y, "w": w, "h": h})
    camera["zones"] = clean_zones

    apps = settings["automation"].get("custom_apps") or []
    if not isinstance(apps, list):
        raise SettingsError("automation.custom_apps must be a list")
    clean_apps = []
    for app in apps[:30]:
        if not isinstance(app, dict):
            continue
        name = str(app.get("name") or "").strip()[:60]
        command = str(app.get("command") or "").strip()[:500]
        if not name or not command:
            continue
        aliases_raw = app.get("aliases") or []
        if isinstance(aliases_raw, str):
            aliases_raw = [a.strip() for a in aliases_raw.split(",")]
        aliases = [str(a).strip().lower()[:40] for a in aliases_raw if str(a).strip()][:12]
        clean_apps.append({"name": name, "command": command, "aliases": aliases})
    settings["automation"]["custom_apps"] = clean_apps

    # Normalize allowed roots to strings.
    roots = settings["automation"].get("allowed_roots") or []
    settings["automation"]["allowed_roots"] = [str(r).strip() for r in roots if str(r).strip()][:20]
