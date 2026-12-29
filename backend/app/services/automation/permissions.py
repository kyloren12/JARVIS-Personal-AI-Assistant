"""Permission levels and descriptions for automation categories."""

from __future__ import annotations

from typing import Any

PERMISSION_INFO: dict[str, dict[str, str]] = {
    "open_application": {"label": "Open applications", "description": "Launch allowlisted desktop applications.", "risk": "low"},
    "close_application": {"label": "Close applications", "description": "Close running applications. Unsaved work can be lost.", "risk": "medium"},
    "open_website": {"label": "Open websites", "description": "Open a URL in the default browser.", "risk": "low"},
    "search_files": {"label": "Search files", "description": "Search file names inside allowed folders.", "risk": "low"},
    "recent_project": {"label": "Find recent projects", "description": "Scan allowed folders for recently changed project directories.", "risk": "low"},
    "read_document": {"label": "Read documents", "description": "Read text, Markdown, code, PDF, and DOCX files inside allowed folders.", "risk": "low"},
    "create_note": {"label": "Create notes", "description": "Save a note to local memory.", "risk": "low"},
    "remember": {"label": "Save memories", "description": "Save a long-term memory locally.", "risk": "low"},
    "system_info": {"label": "Read system info", "description": "Inspect CPU, memory, disk, battery, and running applications.", "risk": "low"},
    "wait": {"label": "Wait / pause", "description": "Pause a workflow for a number of seconds.", "risk": "low"},
    "type_text": {"label": "Type text", "description": "Type text into the active window using PyAutoGUI.", "risk": "medium"},
    "run_script": {"label": "Run scripts", "description": "Execute a script file inside allowed folders.", "risk": "high"},
    "delete_file": {"label": "Delete files", "description": "Permanently delete a file inside allowed folders.", "risk": "high"},
    "send_message": {"label": "Send messages", "description": "Send messages through connected messaging tools.", "risk": "high"},
    "send_email": {"label": "Send emails", "description": "Send email on your behalf.", "risk": "high"},
    "make_purchase": {"label": "Make purchases", "description": "Buy items or complete payments.", "risk": "high"},
    "upload_file": {"label": "Upload files", "description": "Upload a local file to an external service.", "risk": "high"},
    "install_software": {"label": "Install software", "description": "Install or update software on this computer.", "risk": "high"},
    "change_security": {"label": "Change security settings", "description": "Modify firewall, antivirus, or account security settings.", "risk": "high"},
    "publish_deploy": {"label": "Publish or deploy", "description": "Publish content or deploy code to a remote service.", "risk": "high"},
    "access_credentials": {"label": "Access credentials", "description": "Read saved passwords, API keys, or tokens.", "risk": "critical"},
    "irreversible_operation": {"label": "Irreversible operations", "description": "Any action that cannot be undone.", "risk": "high"},
}


def permission_level(settings: dict[str, Any], category: str) -> str:
    permissions = settings.get("permissions", {})
    level = permissions.get(category)
    if level not in {"automatic", "confirm", "blocked"}:
        return "confirm"
    return level


def permission_info(category: str) -> dict[str, str]:
    return PERMISSION_INFO.get(category, {"label": category.replace("_", " ").title(), "description": "", "risk": "medium"})
