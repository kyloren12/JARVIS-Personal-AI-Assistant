"""Windows startup registration (current-user Run key)."""

from __future__ import annotations

import logging
import platform
import sys
from pathlib import Path

from ..config import PROJECT_ROOT

logger = logging.getLogger("jarvis.startup")
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
VALUE_NAME = "JARVIS"


def startup_command() -> str:
    if getattr(sys, "frozen", False):
        return f'"{sys.executable}"'
    script = PROJECT_ROOT / "desktop" / "jarvis_desktop.py"
    exe = Path(sys.executable)
    pythonw = exe.with_name("pythonw.exe")
    launcher = pythonw if pythonw.exists() else exe
    return f'"{launcher}" "{script}"'


def apply_startup_setting(enabled: bool) -> tuple[bool, str]:
    """Create or remove the HKCU Run entry. Returns (applied, message)."""
    if platform.system() != "Windows":
        return False, "Automatic launch-at-startup registration is only applied on Windows."
    try:
        import winreg

        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as key:
            if enabled:
                command = startup_command()
                winreg.SetValueEx(key, VALUE_NAME, 0, winreg.REG_SZ, command)
                return True, "JARVIS will launch when you sign in to Windows."
            try:
                winreg.DeleteValue(key, VALUE_NAME)
            except FileNotFoundError:
                pass
            return True, "Launch at startup is disabled."
    except Exception as exc:  # noqa: BLE001
        logger.warning("Could not update startup setting: %s", exc)
        return False, f"Could not update Windows startup registration: {exc}"
