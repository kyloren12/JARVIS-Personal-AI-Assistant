"""Real local automation tools. Only allowlisted apps, folders, and extensions are used."""

from __future__ import annotations

import asyncio
import json
import os
import platform
import re
import shlex
import shutil
import subprocess
import sys
import time
import zipfile
from pathlib import Path
from typing import Any, Callable
from urllib.parse import urlparse
from xml.etree import ElementTree

try:
    import psutil
except Exception:  # pragma: no cover
    psutil = None  # type: ignore[assignment]

from ...utils import clean_text, parse_iso, word_tokens

SYSTEM = platform.system()


class ToolError(RuntimeError):
    pass


TOOL_SPECS: list[dict[str, Any]] = [
    {
        "tool": "open_application",
        "label": "Open application",
        "description": "Launch an allowlisted application, optionally with a folder or file path (for example VS Code with a project folder).",
        "category": "open_application",
        "params": [
            {"name": "app", "label": "Application", "type": "text", "required": True, "placeholder": "calculator, notepad, vscode..."},
            {"name": "path", "label": "Folder or file (optional)", "type": "text", "required": False, "placeholder": "{{prev.path}} or C:\\Projects\\demo"},
        ],
    },
    {
        "tool": "close_application",
        "label": "Close application",
        "description": "Close running processes that match an allowlisted application.",
        "category": "close_application",
        "params": [{"name": "app", "label": "Application", "type": "text", "required": True, "placeholder": "notepad"}],
    },
    {
        "tool": "open_website",
        "label": "Open website",
        "description": "Open an http(s) URL in the default web browser.",
        "category": "open_website",
        "params": [{"name": "url", "label": "URL", "type": "text", "required": True, "placeholder": "https://example.com"}],
    },
    {
        "tool": "search_files",
        "label": "Search files",
        "description": "Search file and folder names inside the allowed folders.",
        "category": "search_files",
        "params": [
            {"name": "query", "label": "Search text", "type": "text", "required": True, "placeholder": "budget"},
            {"name": "root", "label": "Folder (optional)", "type": "text", "required": False, "placeholder": "Leave empty for all allowed folders"},
            {"name": "limit", "label": "Maximum results", "type": "number", "required": False, "default": 10},
        ],
    },
    {
        "tool": "recent_project",
        "label": "Find recent project",
        "description": "Find the most recently modified project folder in the allowed folders.",
        "category": "recent_project",
        "params": [{"name": "root", "label": "Folder (optional)", "type": "text", "required": False, "placeholder": "Leave empty for all allowed folders"}],
    },
    {
        "tool": "read_document",
        "label": "Read document",
        "description": "Read the text of a document (TXT, MD, CSV, JSON, code, PDF, DOCX) inside the allowed folders.",
        "category": "read_document",
        "params": [{"name": "path", "label": "Document path", "type": "text", "required": True, "placeholder": "C:\\Users\\me\\Documents\\notes.txt"}],
    },
    {
        "tool": "system_info",
        "label": "System information",
        "description": "Read current CPU, memory, disk, battery, and uptime information.",
        "category": "system_info",
        "params": [],
    },
    {
        "tool": "list_running_apps",
        "label": "List running apps",
        "description": "List the names of applications that currently have running processes.",
        "category": "system_info",
        "params": [],
    },
    {
        "tool": "create_note",
        "label": "Create note",
        "description": "Create a local note in JARVIS memory.",
        "category": "create_note",
        "params": [
            {"name": "title", "label": "Title", "type": "text", "required": True, "placeholder": "Groceries"},
            {"name": "content", "label": "Content", "type": "textarea", "required": False, "placeholder": "Note text"},
        ],
    },
    {
        "tool": "remember",
        "label": "Save memory",
        "description": "Save a durable fact or preference to local memory.",
        "category": "remember",
        "params": [{"name": "content", "label": "Memory", "type": "textarea", "required": True, "placeholder": "My favorite editor is VS Code"}],
    },
    {
        "tool": "wait",
        "label": "Wait",
        "description": "Pause a workflow for a few seconds.",
        "category": "wait",
        "params": [{"name": "seconds", "label": "Seconds", "type": "number", "required": True, "default": 2}],
    },
    {
        "tool": "run_script",
        "label": "Run script",
        "description": "Run a Python, PowerShell, shell, batch, or command script inside the allowed folders. Requires approval.",
        "category": "run_script",
        "params": [
            {"name": "path", "label": "Script path", "type": "text", "required": True, "placeholder": "C:\\Projects\\backup.ps1"},
            {"name": "args", "label": "Arguments (optional)", "type": "text", "required": False, "placeholder": "--dry-run"},
        ],
    },
    {
        "tool": "type_text",
        "label": "Type text",
        "description": "Type text into the active window. Requires PyAutoGUI and explicit approval.",
        "category": "type_text",
        "params": [{"name": "text", "label": "Text to type", "type": "textarea", "required": True, "placeholder": "Hello"}],
    },
    {
        "tool": "delete_file",
        "label": "Delete file",
        "description": "Permanently delete a file inside the allowed folders. Requires approval.",
        "category": "delete_file",
        "params": [{"name": "path", "label": "File path", "type": "text", "required": True, "placeholder": "C:\\Users\\me\\Downloads\\old.txt"}],
    },
]

TOOLS_BY_NAME: dict[str, dict[str, Any]] = {spec["tool"]: spec for spec in TOOL_SPECS}

TEXT_EXTENSIONS = {
    ".txt", ".md", ".markdown", ".rst", ".csv", ".tsv", ".json", ".jsonl", ".yaml", ".yml", ".xml", ".html", ".htm",
    ".css", ".js", ".ts", ".tsx", ".jsx", ".py", ".java", ".c", ".h", ".cpp", ".hpp", ".cs", ".go", ".rs", ".rb",
    ".php", ".sql", ".ini", ".cfg", ".conf", ".toml", ".log", ".bat", ".cmd", ".ps1", ".sh", ".env.example",
}
SCRIPT_EXTENSIONS = {".py", ".ps1", ".sh", ".bat", ".cmd"}
SKIP_DIR_NAMES = {
    "node_modules", "__pycache__", ".git", ".hg", ".svn", ".venv", "venv", "env", "dist", "build", "target",
    ".idea", ".vscode", "site-packages", "AppData", "Library", "$RECYCLE.BIN", "System Volume Information",
}
PROJECT_MARKERS = ("package.json", "pyproject.toml", "requirements.txt", "Cargo.toml", "go.mod", "pom.xml", "build.gradle", "composer.json", "Gemfile", ".git", ".sln")
KNOWN_SITES = {
    "youtube": "https://www.youtube.com",
    "google": "https://www.google.com",
    "gmail": "https://mail.google.com",
    "github": "https://github.com",
    "gitlab": "https://gitlab.com",
    "stackoverflow": "https://stackoverflow.com",
    "stack overflow": "https://stackoverflow.com",
    "chatgpt": "https://chatgpt.com",
    "twitter": "https://x.com",
    "x": "https://x.com",
    "reddit": "https://www.reddit.com",
    "wikipedia": "https://www.wikipedia.org",
    "linkedin": "https://www.linkedin.com",
    "netflix": "https://www.netflix.com",
    "spotify": "https://open.spotify.com",
    "maps": "https://maps.google.com",
    "google maps": "https://maps.google.com",
    "amazon": "https://www.amazon.com",
}


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "").strip().lower())


def build_website_url(raw: str) -> str:
    text = clean_text(raw, 500).strip().strip('"\'<>')
    if not text:
        raise ToolError("A website URL is required.")
    if text.lower() in KNOWN_SITES:
        return KNOWN_SITES[text.lower()]
    if not re.match(r"^[a-zA-Z][a-zA-Z0-9+.-]*://", text):
        if text.lower().startswith("www.") or "." in text.split("/")[0]:
            text = "https://" + text
        elif text.lower() in KNOWN_SITES:
            return KNOWN_SITES[text.lower()]
        else:
            text = "https://www." + text.replace(" ", "") + ".com"
    parsed = urlparse(text)
    if parsed.scheme not in {"http", "https"}:
        raise ToolError("Only http:// and https:// website URLs are allowed.")
    if not parsed.hostname or "." not in parsed.hostname and parsed.hostname != "localhost":
        raise ToolError("That does not look like a valid website address.")
    if any(ch.isspace() for ch in text):
        raise ToolError("Website URLs cannot contain spaces.")
    return text


def _normcase_path(path: str | Path) -> str:
    return os.path.normcase(os.path.abspath(str(path)))


class ToolBox:
    def __init__(self, db: Any, settings_service: Any, memory_service: Any, system_info_provider: Callable[[], dict[str, Any]]):
        self.db = db
        self.settings = settings_service
        self.memory = memory_service
        self.system_info_provider = system_info_provider

    # ------------------------------------------------------------------
    # Path and app resolution
    # ------------------------------------------------------------------
    def allowed_roots(self) -> list[Path]:
        settings = self.settings.get()
        roots: list[Path] = []
        for raw in settings["automation"].get("allowed_roots", []):
            try:
                path = Path(os.path.expandvars(str(raw))).expanduser()
                if not path.is_absolute():
                    path = Path.home() / path
                resolved = path.resolve(strict=False)
                if resolved not in roots:
                    roots.append(resolved)
            except (OSError, RuntimeError, ValueError):
                continue
        return roots

    def _ensure_within_roots(self, candidate: Path) -> Path:
        roots = self.allowed_roots()
        if not roots:
            raise ToolError("No allowed folders are configured. Add a folder in Automation or Settings first.")
        try:
            target = candidate.resolve(strict=False)
        except (OSError, RuntimeError) as exc:
            raise ToolError(f"Invalid path: {exc}") from exc
        target_norm = _normcase_path(target)
        for root in roots:
            root_norm = _normcase_path(root)
            try:
                if os.path.commonpath([target_norm, root_norm]) == root_norm:
                    return target
            except ValueError:
                continue
        raise ToolError(
            f"Access denied: '{candidate}' is outside the allowed folders. Allowed folders: "
            + ", ".join(str(r) for r in roots)
        )

    def resolve_allowed_path(self, raw_path: str, *, must_exist: bool = True, kind: str = "any") -> Path:
        text = clean_text(raw_path, 1000).strip().strip('"\'')
        if not text:
            raise ToolError("A file or folder path is required.")
        expanded = Path(os.path.expandvars(text)).expanduser()
        candidates: list[Path] = []
        if expanded.is_absolute():
            candidates.append(expanded)
        else:
            for root in self.allowed_roots():
                candidates.append(root / expanded)
            candidates.append(Path.cwd() / expanded)
        chosen: Path | None = None
        for cand in candidates:
            try:
                resolved = cand.resolve(strict=False)
            except (OSError, RuntimeError):
                continue
            try:
                self._ensure_within_roots(resolved)
            except ToolError:
                continue
            if resolved.exists():
                chosen = resolved
                break
            if chosen is None:
                chosen = resolved
        if chosen is None:
            raise ToolError(f"Access denied or path not found: '{text}' is outside the allowed folders.")
        chosen = self._ensure_within_roots(chosen)
        if must_exist and not chosen.exists():
            raise ToolError(f"Path not found inside the allowed folders: {chosen}")
        if kind == "file" and chosen.exists() and not chosen.is_file():
            raise ToolError(f"Not a file: {chosen}")
        if kind == "dir" and chosen.exists() and not chosen.is_dir():
            raise ToolError(f"Not a folder: {chosen}")
        return chosen

    @staticmethod
    def _first_executable(candidates: list[str]) -> str | None:
        for cand in candidates:
            if not cand:
                continue
            found = shutil.which(cand)
            if found:
                return found
            expanded = os.path.expandvars(os.path.expanduser(cand))
            if os.path.isfile(expanded):
                return expanded
        return None

    def available_apps(self) -> list[dict[str, Any]]:
        """Built-in allowlisted apps for this OS plus user-defined custom apps."""
        settings = self.settings.get()
        apps: list[dict[str, Any]] = []
        if SYSTEM == "Windows":
            local = os.environ.get("LOCALAPPDATA", "")
            pf = os.environ.get("ProgramFiles", r"C:\Program Files")
            pf86 = os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")
            vscode_exe = self._first_executable([
                os.path.join(local, r"Programs\Microsoft VS Code\Code.exe"),
                os.path.join(pf, r"Microsoft VS Code\Code.exe"),
                os.path.join(pf86, r"Microsoft VS Code\Code.exe"),
            ])
            apps += [
                {"id": "notepad", "name": "Notepad", "aliases": ["notepad", "text editor", "notepad app"], "command": "notepad.exe", "available": bool(shutil.which("notepad.exe") or os.path.exists(r"C:\Windows\System32\notepad.exe")), "category": "Utility"},
                {"id": "calculator", "name": "Calculator", "aliases": ["calculator", "calc"], "command": "calc.exe", "available": bool(shutil.which("calc.exe") or os.path.exists(r"C:\Windows\System32\calc.exe")), "category": "Utility"},
                {"id": "paint", "name": "Paint", "aliases": ["paint", "mspaint"], "command": "mspaint.exe", "available": bool(shutil.which("mspaint.exe") or os.path.exists(r"C:\Windows\System32\mspaint.exe")), "category": "Utility"},
                {"id": "file_explorer", "name": "File Explorer", "aliases": ["file explorer", "explorer", "files", "file manager", "my files"], "command": "explorer.exe", "available": bool(shutil.which("explorer.exe") or os.path.exists(r"C:\Windows\explorer.exe")), "category": "System"},
                {"id": "vscode", "name": "Visual Studio Code", "aliases": ["vscode", "vs code", "visual studio code", "code", "development environment", "dev environment", "my editor"], "command": vscode_exe or (shutil.which("code") or shutil.which("code.cmd") or ""), "available": bool(vscode_exe or shutil.which("code") or shutil.which("code.cmd")), "category": "Development"},
                {"id": "browser", "name": "Web Browser", "aliases": ["browser", "web browser", "internet browser", "default browser"], "command": "__browser__", "available": True, "category": "Internet"},
            ]
            for browser_id, browser_name, aliases, paths in (
                ("chrome", "Google Chrome", ["chrome", "google chrome"], [os.path.join(pf, r"Google\Chrome\Application\chrome.exe"), os.path.join(pf86, r"Google\Chrome\Application\chrome.exe"), os.path.join(local, r"Google\Chrome\Application\chrome.exe")]),
                ("edge", "Microsoft Edge", ["edge", "microsoft edge"], [os.path.join(pf86, r"Microsoft\Edge\Application\msedge.exe"), os.path.join(pf, r"Microsoft\Edge\Application\msedge.exe")]),
                ("firefox", "Mozilla Firefox", ["firefox", "mozilla firefox"], [os.path.join(pf, r"Mozilla Firefox\firefox.exe"), os.path.join(pf86, r"Mozilla Firefox\firefox.exe")]),
            ):
                exe = self._first_executable(paths)
                if exe:
                    apps.append({"id": browser_id, "name": browser_name, "aliases": aliases, "command": exe, "available": True, "category": "Internet"})
        elif SYSTEM == "Darwin":
            apps += [
                {"id": "textedit", "name": "TextEdit", "aliases": ["textedit", "text editor", "notepad"], "command": "/System/Applications/TextEdit.app", "available": os.path.exists("/System/Applications/TextEdit.app") or os.path.exists("/Applications/TextEdit.app"), "category": "Utility"},
                {"id": "calculator", "name": "Calculator", "aliases": ["calculator", "calc"], "command": "__mac_calc__", "available": True, "category": "Utility"},
                {"id": "file_explorer", "name": "Finder", "aliases": ["finder", "file explorer", "explorer", "files", "file manager", "my files"], "command": "__mac_finder__", "available": True, "category": "System"},
                {"id": "vscode", "name": "Visual Studio Code", "aliases": ["vscode", "vs code", "visual studio code", "code", "development environment", "dev environment", "my editor"], "command": shutil.which("code") or "", "available": bool(shutil.which("code")), "category": "Development"},
                {"id": "browser", "name": "Web Browser", "aliases": ["browser", "web browser", "internet browser", "default browser", "safari"], "command": "__browser__", "available": True, "category": "Internet"},
            ]
        else:
            editor = self._first_executable(["gedit", "kate", "xed", "mousepad", "pluma", "leafpad"])
            calc = self._first_executable(["gnome-calculator", "kcalc", "mate-calc", "galculator", "qalculate-gtk"])
            files = self._first_executable(["nautilus", "dolphin", "thunar", "nemo", "caja", "pcmanfm"])
            vscode = self._first_executable(["code", "codium", "code-insiders"])
            apps += [
                {"id": "text_editor", "name": "Text Editor", "aliases": ["text editor", "notepad", "editor app", "gedit", "kate"], "command": editor or "", "available": bool(editor), "category": "Utility"},
                {"id": "calculator", "name": "Calculator", "aliases": ["calculator", "calc"], "command": calc or "", "available": bool(calc), "category": "Utility"},
                {"id": "file_explorer", "name": "File Manager", "aliases": ["file explorer", "explorer", "files", "file manager", "my files", "nautilus"], "command": files or "", "available": bool(files), "category": "System"},
                {"id": "vscode", "name": "Visual Studio Code", "aliases": ["vscode", "vs code", "visual studio code", "code", "development environment", "dev environment", "my editor"], "command": vscode or "", "available": bool(vscode), "category": "Development"},
                {"id": "browser", "name": "Web Browser", "aliases": ["browser", "web browser", "internet browser", "default browser"], "command": "__browser__", "available": True, "category": "Internet"},
            ]
            for browser_id, browser_name, aliases, cands in (
                ("chrome", "Google Chrome", ["chrome", "google chrome"], ["google-chrome", "google-chrome-stable"]),
                ("chromium", "Chromium", ["chromium"], ["chromium", "chromium-browser"]),
                ("firefox", "Mozilla Firefox", ["firefox", "mozilla firefox"], ["firefox"]),
            ):
                exe = self._first_executable(cands)
                if exe:
                    apps.append({"id": browser_id, "name": browser_name, "aliases": aliases, "command": exe, "available": True, "category": "Internet"})

        for idx, custom in enumerate(settings["automation"].get("custom_apps", [])):
            command = str(custom.get("command") or "").strip()
            name = str(custom.get("name") or f"Custom App {idx + 1}").strip()
            aliases = [str(a).lower() for a in custom.get("aliases", []) if str(a).strip()]
            aliases = list(dict.fromkeys([name.lower(), *aliases]))
            first = self._command_executable(command)
            apps.append({"id": f"custom:{idx}:{_norm(name).replace(' ', '_')}", "name": name, "aliases": aliases, "command": command, "available": bool(first), "category": "Custom"})
        return apps

    @staticmethod
    def _command_executable(command: str) -> str | None:
        if not command:
            return None
        try:
            parts = shlex.split(command, posix=(SYSTEM != "Windows"))
        except ValueError:
            parts = command.split()
        if not parts:
            return None
        raw = parts[0].strip('"')
        expanded = os.path.expandvars(os.path.expanduser(raw))
        if os.path.isfile(expanded):
            return expanded
        return shutil.which(raw)

    def resolve_app(self, target: str) -> dict[str, Any]:
        normalized = _norm(target)
        for prefix in ("the ", "my ", "app ", "application "):
            if normalized.startswith(prefix):
                normalized = normalized[len(prefix):].strip()
        for suffix in (" app", " application", " please"):
            if normalized.endswith(suffix):
                normalized = normalized[: -len(suffix)].strip()
        if not normalized:
            raise ToolError("Tell me which allowlisted application to use.")
        apps = self.available_apps()
        for app in apps:
            if normalized == app["id"].lower() or normalized == _norm(app["name"]):
                return app
        for app in apps:
            if normalized in [_norm(a) for a in app["aliases"]]:
                return app
        # Gentle fuzzy match for phrases like "open the calculator for me".
        for app in apps:
            for alias in app["aliases"]:
                alias_norm = _norm(alias)
                if len(alias_norm) >= 4 and re.search(rf"\b{re.escape(alias_norm)}\b", normalized):
                    return app
        available_names = ", ".join(sorted({app["name"] for app in apps if app["available"]}))
        raise ToolError(
            f"'{target}' is not in the allowlisted applications. "
            + (f"Available apps: {available_names}. " if available_names else "No allowlisted apps are installed yet. ")
            + "Add custom apps in Automation or Settings."
        )

    # ------------------------------------------------------------------
    # Launch helpers
    # ------------------------------------------------------------------
    def _spawn(self, argv: list[str], cwd: str | None = None) -> None:
        kwargs: dict[str, Any] = {"stdin": subprocess.DEVNULL, "stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL, "cwd": cwd}
        if SYSTEM == "Windows":
            kwargs["creationflags"] = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
        else:
            kwargs["start_new_session"] = True
        subprocess.Popen(argv, **kwargs)

    def _launch_command(self, executable: str, args: list[str] | None = None, cwd: str | None = None) -> None:
        args = args or []
        lower = executable.lower()
        if SYSTEM == "Windows" and lower.endswith((".cmd", ".bat")):
            # Run batch wrappers through cmd.exe with one safely quoted argument string.
            safe_args = []
            for arg in args:
                if any(ch in arg for ch in '&|<>^"\r\n'):
                    raise ToolError("Arguments contain characters that are not allowed for batch launchers.")
                safe_args.append(f'"{arg}"' if " " in arg else arg)
            cmdline = f'"{executable}"' + ((" " + " ".join(safe_args)) if safe_args else "")
            self._spawn(["cmd.exe", "/c", cmdline], cwd=cwd)
            return
        self._spawn([executable, *args], cwd=cwd)

    async def _open_website_sync(self, url: str) -> bool:
        import webbrowser

        return await asyncio.to_thread(webbrowser.open, url)

    # ------------------------------------------------------------------
    # Tool implementations
    # ------------------------------------------------------------------
    def preflight(self, tool: str, params: dict[str, Any]) -> None:
        """Reject forbidden or invalid targets before asking the user for approval."""
        params = params or {}
        if tool in {"delete_file", "run_script"}:
            path = self.resolve_allowed_path(str(params.get("path") or ""), must_exist=True, kind="file")
            if tool == "delete_file":
                for root in self.allowed_roots():
                    if _normcase_path(path) == _normcase_path(root):
                        raise ToolError("Refusing to delete an allowed root folder.")
            elif path.suffix.lower() not in SCRIPT_EXTENSIONS:
                raise ToolError("Allowed script types: .py, .ps1, .sh, .bat, .cmd")
        elif tool == "open_application" and params.get("path"):
            self.resolve_allowed_path(str(params["path"]), must_exist=True)

    async def execute(self, tool: str, params: dict[str, Any]) -> dict[str, Any]:
        if tool not in TOOLS_BY_NAME:
            raise ToolError(f"Unknown tool: {tool}")
        handler = getattr(self, f"_tool_{tool}", None)
        if handler is None:
            raise ToolError(f"Tool '{tool}' is not implemented")
        return await handler(params or {})

    async def _tool_open_application(self, params: dict[str, Any]) -> dict[str, Any]:
        app = self.resolve_app(str(params.get("app") or ""))
        if not app["available"]:
            raise ToolError(f"{app['name']} is not installed or could not be found on this computer.")
        target_raw = clean_text(params.get("path"), 1000)
        target: Path | None = None
        if target_raw:
            target = self.resolve_allowed_path(target_raw, must_exist=True)
        app_id = app["id"]
        command = app["command"]
        try:
            if command == "__browser__":
                url = target.as_uri() if target and target.is_file() else "https://www.google.com"
                ok = await self._open_website_sync(url)
                if not ok:
                    raise ToolError("Could not launch a web browser on this computer.")
            elif command == "__mac_calc__":
                self._spawn(["open", "-a", "Calculator"])
            elif command == "__mac_finder__":
                self._spawn(["open", str(target) if target else str(Path.home())])
            elif app_id == "file_explorer" and SYSTEM == "Windows":
                self._spawn(["explorer.exe", str(target) if target else str(Path.home())])
            elif app_id == "file_explorer":
                self._launch_command(command, [str(target)] if target else [str(Path.home())])
            elif app_id == "vscode":
                self._launch_command(command, [str(target)] if target else [])
            elif app_id == "calculator" and SYSTEM == "Linux" and command:
                self._launch_command(command)
            else:
                args = [str(target)] if target else []
                if app_id.startswith("custom:"):
                    try:
                        base_parts = shlex.split(command, posix=(SYSTEM != "Windows"))
                    except ValueError as exc:
                        raise ToolError(f"Custom app command is not valid: {exc}") from exc
                    self._launch_command(base_parts[0], base_parts[1:] + args)
                else:
                    self._launch_command(command, args)
        except ToolError:
            raise
        except Exception as exc:  # noqa: BLE001
            raise ToolError(f"Could not open {app['name']}: {exc}") from exc
        return {"app": app["name"], "app_id": app_id, "path": str(target) if target else None, "message": f"Opened {app['name']}" + (f" with {target.name}" if target else "") + "."}

    async def _tool_close_application(self, params: dict[str, Any]) -> dict[str, Any]:
        app = self.resolve_app(str(params.get("app") or ""))
        if psutil is None:
            raise ToolError("psutil is required to close applications.")
        needles = {_norm(app["name"])}
        aliases = {_norm(a) for a in app["aliases"] if len(_norm(a)) >= 4}
        command_base = os.path.splitext(os.path.basename(app["command"].replace("__browser__", "browser")))[0].lower()
        if command_base and command_base not in {"open", "code", "cmd", "sh"}:
            needles.add(command_base)
        closed: list[dict[str, Any]] = []
        denied: list[str] = []
        for proc in psutil.process_iter(["pid", "name"]):
            try:
                name = (proc.info.get("name") or "")
                stem = os.path.splitext(name)[0].lower()
                norm_name = _norm(stem)
                if proc.pid == os.getpid() or norm_name in {"python", "python3", "node", "explorer", "explorer.exe"}:
                    continue
                if norm_name in needles or stem in needles or (app["id"] in {"calculator"} and "calc" in norm_name) or (app["id"] == "notepad" and "notepad" in norm_name):
                    proc.terminate()
                    closed.append({"pid": proc.pid, "name": name})
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                if "AccessDenied" in type(proc).__name__:
                    denied.append(str(proc.pid))
            except Exception:  # noqa: BLE001
                continue
        if not closed:
            return {"app": app["name"], "closed": [], "message": f"{app['name']} is not running."}
        if psutil is not None:
            await asyncio.sleep(0.6)
            for item in closed:
                try:
                    proc = psutil.Process(item["pid"])
                    if proc.is_running():
                        proc.kill()
                except Exception:  # noqa: BLE001
                    pass
        return {"app": app["name"], "closed": closed, "message": f"Closed {app['name']} ({len(closed)} process{'es' if len(closed) != 1 else ''})."}

    async def _tool_open_website(self, params: dict[str, Any]) -> dict[str, Any]:
        url = build_website_url(str(params.get("url") or ""))
        ok = await self._open_website_sync(url)
        if not ok:
            raise ToolError("Could not launch a web browser on this computer. Install a default browser or start one manually.")
        return {"url": url, "message": f"Opened {url} in the default browser."}

    def _search_roots(self, root_raw: str | None) -> list[tuple[Path, bool]]:
        if root_raw:
            root = self.resolve_allowed_path(root_raw, must_exist=True, kind="dir")
            return [(root, True)]
        roots = [(r, False) for r in self.allowed_roots()]
        return roots

    async def _tool_search_files(self, params: dict[str, Any]) -> dict[str, Any]:
        query = _norm(str(params.get("query") or ""))
        if not query:
            raise ToolError("Tell me what file name to search for.")
        try:
            limit = max(1, min(50, int(float(params.get("limit") or 10))))
        except (TypeError, ValueError):
            limit = 10
        roots = self._search_roots(clean_text(params.get("root"), 1000) or None)
        existing = [r for r, _ in roots if r.exists() and r.is_dir()]
        if not existing:
            raise ToolError("None of the allowed folders exist on this computer. Add an existing folder in Automation or Settings.")
        tokens = word_tokens(query)

        def do_search() -> list[dict[str, Any]]:
            matches: list[dict[str, Any]] = []
            scanned = 0
            started = time.monotonic()
            for root in existing:
                for current, dirs, files in os.walk(root):
                    dirs[:] = [d for d in dirs if d not in SKIP_DIR_NAMES and not d.startswith(".")][:40]
                    scanned += len(files) + len(dirs)
                    for name in files + dirs:
                        if scanned > 12000 or time.monotonic() - started > 3.5:
                            break
                        name_l = name.lower()
                        if query in name_l or (len(tokens) > 1 and all(t in name_l for t in tokens)):
                            full = Path(current) / name
                            try:
                                stat = full.stat()
                            except OSError:
                                continue
                            matches.append(
                                {
                                    "name": name,
                                    "path": str(full),
                                    "is_dir": full.is_dir(),
                                    "size_bytes": int(stat.st_size),
                                    "modified_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(stat.st_mtime)),
                                    "_mtime": stat.st_mtime,
                                }
                            )
                    if scanned > 12000 or time.monotonic() - started > 3.5:
                        break
            matches.sort(key=lambda m: m["_mtime"], reverse=True)
            for m in matches:
                m.pop("_mtime", None)
            return matches[:limit]

        matches = await asyncio.to_thread(do_search)
        return {"query": query, "matches": matches, "count": len(matches), "message": f"Found {len(matches)} match{'es' if len(matches) != 1 else ''} for '{query}'."}

    async def _tool_recent_project(self, params: dict[str, Any]) -> dict[str, Any]:
        roots = self._search_roots(clean_text(params.get("root"), 1000) or None)
        existing = [r for r, _ in roots if r.exists() and r.is_dir()]
        if not existing:
            raise ToolError("None of the allowed folders exist on this computer. Add an existing folder in Automation or Settings.")

        def find_project() -> dict[str, Any] | None:
            best: dict[str, Any] | None = None
            started = time.monotonic()
            for root in existing:
                base_depth = len(root.parts)
                for current, dirs, files in os.walk(root):
                    dirs[:] = [d for d in dirs if d not in SKIP_DIR_NAMES and not d.startswith(".")][:40]
                    if len(Path(current).parts) - base_depth >= 4:
                        dirs[:] = []
                    if time.monotonic() - started > 4.0:
                        break
                    markers = [m for m in PROJECT_MARKERS if m in files or (m == ".git" and m in dirs)]
                    if not markers:
                        continue
                    try:
                        newest = max((Path(current) / m).stat().st_mtime for m in markers if (Path(current) / m).exists())
                    except OSError:
                        newest = 0.0
                    try:
                        newest = max(newest, (Path(current) / ".git").stat().st_mtime if (Path(current) / ".git").exists() else 0.0)
                    except OSError:
                        pass
                    if newest <= 0:
                        newest = Path(current).stat().st_mtime
                    if best is None or newest > best["_mtime"]:
                        best = {
                            "name": Path(current).name,
                            "path": str(Path(current)),
                            "markers": markers,
                            "modified_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(newest)),
                            "_mtime": newest,
                        }
            if best:
                best.pop("_mtime", None)
            return best

        project = await asyncio.to_thread(find_project)
        if not project:
            raise ToolError("I could not find a project folder inside the allowed folders. Add your projects folder in Automation or Settings.")
        project["message"] = f"Most recently modified project: {project['name']} ({project['path']})."
        return project

    async def _tool_read_document(self, params: dict[str, Any]) -> dict[str, Any]:
        path = self.resolve_allowed_path(str(params.get("path") or ""), must_exist=True, kind="file")
        suffix = path.suffix.lower()
        try:
            size = path.stat().st_size
        except OSError as exc:
            raise ToolError(f"Could not read {path.name}: {exc}") from exc
        if size > 25 * 1024 * 1024:
            raise ToolError("That document is larger than 25 MB. Choose a smaller file.")
        max_chars = 16000
        truncated = False
        content = ""
        try:
            if suffix == ".pdf":
                try:
                    from pypdf import PdfReader  # type: ignore

                    reader = PdfReader(str(path))
                    pages = []
                    for page in reader.pages[:40]:
                        pages.append(page.extract_text() or "")
                    content = "\n\n".join(pages)
                except ImportError as exc:
                    raise ToolError("PDF reading needs the optional pypdf package. Run: pip install pypdf") from exc
            elif suffix == ".docx":
                with zipfile.ZipFile(path) as zf:
                    xml_bytes = zf.read("word/document.xml")
                root = ElementTree.fromstring(xml_bytes)
                ns = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
                paragraphs = []
                for para in root.iter(ns + "p"):
                    texts = [node.text or "" for node in para.iter(ns + "t")]
                    if texts:
                        paragraphs.append("".join(texts))
                content = "\n".join(paragraphs)
            elif suffix in TEXT_EXTENSIONS or suffix == "":
                raw = path.read_bytes()
                content = raw.decode("utf-8", errors="replace")
            else:
                raise ToolError(
                    f"Unsupported document type '{suffix or 'unknown'}'. Supported: text, Markdown, code, CSV, JSON, PDF, and DOCX."
                )
        except ToolError:
            raise
        except Exception as exc:  # noqa: BLE001
            raise ToolError(f"Could not read {path.name}: {exc}") from exc
        content = content.replace("\x00", "").strip()
        if len(content) > max_chars:
            content = content[:max_chars]
            truncated = True
        return {"path": str(path), "name": path.name, "content": content, "chars": len(content), "truncated": truncated, "message": f"Read {path.name} ({len(content)} characters{' (truncated)' if truncated else ''})."}

    async def _tool_system_info(self, params: dict[str, Any]) -> dict[str, Any]:
        info = self.system_info_provider()
        return {**info, "message": self.format_system_info(info)}

    @staticmethod
    def format_system_info(info: dict[str, Any]) -> str:
        mem = info.get("memory", {})
        disk = info.get("disk", {})
        cpu = info.get("cpu", {})
        parts = [
            f"CPU {float(cpu.get('percent', 0)):.0f}% ({cpu.get('count', '?')} cores)",
            f"memory {float(mem.get('percent', 0)):.0f}% used ({mem.get('used_mb', 0):.0f} of {mem.get('total_mb', 0):.0f} MB)",
            f"disk {float(disk.get('percent', 0)):.0f}% used",
        ]
        battery = info.get("battery")
        if battery:
            parts.append(f"battery {float(battery.get('percent', 0)):.0f}%{' (plugged in)' if battery.get('power_plugged') else ''}")
        return "System status: " + ", ".join(parts) + "."

    async def _tool_list_running_apps(self, params: dict[str, Any]) -> dict[str, Any]:
        if psutil is None:
            raise ToolError("psutil is not available")
        names: set[str] = set()
        for proc in psutil.process_iter(["name"]):
            try:
                name = (proc.info.get("name") or "").strip()
                if name and name.lower() not in {"python", "python.exe", "python3", "node", "node.exe", "conhost.exe", "svchost.exe"}:
                    names.add(os.path.splitext(name)[0] if name.lower().endswith(".exe") else name)
            except Exception:  # noqa: BLE001
                continue
        apps = sorted(names, key=str.lower)[:40]
        return {"apps": apps, "count": len(apps), "message": ("Running applications: " + ", ".join(apps) + ".") if apps else "No user applications are running."}

    async def _tool_create_note(self, params: dict[str, Any]) -> dict[str, Any]:
        title = clean_text(params.get("title"), 200)
        content = clean_text(params.get("content"), 20000)
        if not title:
            raise ToolError("A note title is required.")
        note = self.memory.add_note(title, content)
        return {**note, "message": f"Created note '{note['title']}'."}

    async def _tool_remember(self, params: dict[str, Any]) -> dict[str, Any]:
        settings = self.settings.get()
        if not settings["privacy"].get("memory_enabled", True):
            raise ToolError("Memory is disabled in Privacy settings. Enable it before saving memories.")
        content = clean_text(params.get("content"), 4000)
        if not content:
            raise ToolError("Memory content is required.")
        if re.search(r"\b(password|passcode|api[-_ ]?key|secret|credit card|cvv|ssn|bank account)\b", content, re.I):
            raise ToolError("I will not store passwords, API keys, or financial secrets in memory.")
        kind = "preference" if re.match(r"^(i (prefer|like|love)|my (favorite|favourite))", content, re.I) else "fact"
        mem = self.memory.add_memory(content, kind=kind, tags=[], source="assistant")
        return {**mem, "message": "Saved to local memory."}

    async def _tool_wait(self, params: dict[str, Any]) -> dict[str, Any]:
        try:
            seconds = float(params.get("seconds", 2))
        except (TypeError, ValueError):
            raise ToolError("Wait time must be a number of seconds.")
        seconds = max(0.0, min(seconds, 300.0))
        await asyncio.sleep(seconds)
        return {"seconds": seconds, "message": f"Waited {seconds:g} second{'s' if seconds != 1 else ''}."}

    async def _tool_type_text(self, params: dict[str, Any]) -> dict[str, Any]:
        text = str(params.get("text") or "")
        if not text:
            raise ToolError("Text to type is required.")
        try:
            import pyautogui  # type: ignore
        except Exception as exc:  # noqa: BLE001
            raise ToolError(
                "Typing into other apps needs the optional PyAutoGUI package (pip install pyautogui) on a desktop session."
            ) from exc

        def do_type() -> None:
            pyautogui.write(text, interval=0.01)

        try:
            await asyncio.to_thread(do_type)
        except Exception as exc:  # noqa: BLE001
            raise ToolError(f"Could not type text: {exc}") from exc
        return {"typed_chars": len(text), "message": f"Typed {len(text)} characters into the active window."}

    async def _tool_run_script(self, params: dict[str, Any]) -> dict[str, Any]:
        path = self.resolve_allowed_path(str(params.get("path") or ""), must_exist=True, kind="file")
        suffix = path.suffix.lower()
        if suffix not in SCRIPT_EXTENSIONS:
            raise ToolError("Allowed script types: .py, .ps1, .sh, .bat, .cmd")
        try:
            args = shlex.split(str(params.get("args") or ""), posix=(SYSTEM != "Windows"))
        except ValueError as exc:
            raise ToolError(f"Could not parse script arguments: {exc}") from exc
        if suffix == ".py":
            argv = [sys.executable, str(path), *args]
        elif suffix == ".ps1":
            if SYSTEM != "Windows":
                raise ToolError("PowerShell scripts can only run on Windows.")
            exe = shutil.which("powershell") or shutil.which("pwsh")
            if not exe:
                raise ToolError("PowerShell was not found.")
            argv = [exe, "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File", str(path), *args]
        elif suffix in {".bat", ".cmd"}:
            if SYSTEM != "Windows":
                raise ToolError("Batch scripts can only run on Windows.")
            argv = ["cmd.exe", "/c", str(path), *args]
        else:
            if SYSTEM == "Windows":
                raise ToolError("Shell scripts can only run on Linux or macOS.")
            argv = ["/bin/sh", str(path), *args]
        try:
            proc = await asyncio.create_subprocess_exec(
                *argv,
                stdin=asyncio.subprocess.DEVNULL,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
                cwd=str(path.parent),
            )
            try:
                stdout_b, stderr_b = await asyncio.wait_for(proc.communicate(), timeout=60.0)
            except asyncio.TimeoutError:
                proc.kill()
                await proc.wait()
                raise ToolError("Script timed out after 60 seconds and was stopped.")
        except ToolError:
            raise
        except Exception as exc:  # noqa: BLE001
            raise ToolError(f"Could not run script: {exc}") from exc
        stdout = (stdout_b or b"").decode("utf-8", errors="replace")[:4000]
        stderr = (stderr_b or b"").decode("utf-8", errors="replace")[:4000]
        code = int(proc.returncode or 0)
        if code != 0:
            raise ToolError(f"Script exited with code {code}." + (f" Error output: {stderr.strip()[:500]}" if stderr.strip() else ""))
        return {"returncode": code, "stdout": stdout.strip(), "stderr": stderr.strip(), "path": str(path), "message": f"Ran {path.name} successfully." + (f" Output: {stdout.strip()[:500]}" if stdout.strip() else "")}

    async def _tool_delete_file(self, params: dict[str, Any]) -> dict[str, Any]:
        path = self.resolve_allowed_path(str(params.get("path") or ""), must_exist=True, kind="file")
        for root in self.allowed_roots():
            if _normcase_path(path) == _normcase_path(root):
                raise ToolError("Refusing to delete an allowed root folder.")
        try:
            path.unlink()
        except OSError as exc:
            raise ToolError(f"Could not delete {path.name}: {exc}") from exc
        return {"path": str(path), "deleted": True, "message": f"Deleted {path.name}."}
