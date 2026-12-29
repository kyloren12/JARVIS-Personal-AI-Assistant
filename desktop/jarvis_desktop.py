"""JARVIS desktop shell.

Starts the local FastAPI backend (unless one is already running on the port) and opens
the dashboard in a native WebView window through pywebview. On Windows this uses the
preinstalled Edge WebView2 runtime. If pywebview is not installed, the shell falls back
to the default web browser.

Usage:
    python desktop/jarvis_desktop.py
    python desktop/jarvis_desktop.py --port 8000
    python desktop/jarvis_desktop.py --browser
"""

from __future__ import annotations

import argparse
import json
import os
import platform
import socket
import sys
import threading
import time
import urllib.error
import urllib.request
import webbrowser
from pathlib import Path

APP_NAME = "JARVIS"


def _prepare_import_path() -> None:
    if getattr(sys, "frozen", False):
        return
    backend = Path(__file__).resolve().parents[1] / "backend"
    if str(backend) not in sys.path:
        sys.path.insert(0, str(backend))


def backend_healthy(port: int, timeout: float = 0.8) -> bool:
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/health", timeout=timeout) as response:
            data = json.loads(response.read().decode("utf-8"))
        return bool(data.get("ok"))
    except (urllib.error.URLError, TimeoutError, OSError, ValueError):
        return False


def wait_until_healthy(port: int, timeout: float = 30.0) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if backend_healthy(port):
            return True
        time.sleep(0.15)
    return False


def port_in_use(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.settimeout(0.5)
        return sock.connect_ex(("127.0.0.1", port)) == 0


def fetch_settings(port: int) -> dict:
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/settings", timeout=2.0) as response:
            payload = json.loads(response.read().decode("utf-8"))
        settings = payload.get("settings")
        return settings if isinstance(settings, dict) else {}
    except (urllib.error.URLError, TimeoutError, OSError, ValueError):
        return {}


def start_backend(host: str, port: int):
    """Run uvicorn in a daemon thread so the GUI can own the main thread."""
    import uvicorn

    from app.main import app as fastapi_app

    config = uvicorn.Config(fastapi_app, host=host, port=port, log_level="info", access_log=False)
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, name="jarvis-backend", daemon=True)
    thread.start()
    return server, thread


def open_browser_fallback(url: str) -> int:
    print("pywebview is not installed. Install the desktop extra with:")
    print("    pip install -r backend/requirements-desktop.txt")
    print("Opening JARVIS in your default browser instead.")
    if not webbrowser.open(url):
        print(f"Could not open a browser automatically. Open {url} manually.")
        return 1
    print("Press Ctrl+C to stop JARVIS.")
    try:
        while True:
            time.sleep(0.5)
    except KeyboardInterrupt:
        return 0


def run(args: argparse.Namespace) -> int:
    _prepare_import_path()
    host = args.host
    port = args.port
    url = f"http://127.0.0.1:{port}/"
    server = None

    if backend_healthy(port):
        print(f"[JARVIS] Reusing the backend already running on port {port}.")
    else:
        if port_in_use(port):
            print(f"[JARVIS] Port {port} is used by another application. Choose a different port with --port.", file=sys.stderr)
            return 1
        print(f"[JARVIS] Starting local backend on {host}:{port} ...")
        try:
            server, thread = start_backend(host, port)
        except Exception as exc:  # noqa: BLE001
            print(f"[JARVIS] Could not start the backend: {exc}", file=sys.stderr)
            return 1
        if not wait_until_healthy(port, timeout=30.0):
            if server is not None:
                server.should_exit = True
            print("[JARVIS] The backend did not become ready. Check that Python dependencies are installed.", file=sys.stderr)
            return 1

    try:
        settings = fetch_settings(port)
        start_minimized = bool(settings.get("startup", {}).get("start_minimized"))
        fullscreen = bool(settings.get("appearance", {}).get("fullscreen_default"))

        if args.browser:
            return open_browser_fallback(url)

        try:
            import webview  # type: ignore[import-not-found]
        except ImportError:
            return open_browser_fallback(url)

        webview.create_window(
            APP_NAME,
            url,
            width=1440,
            height=920,
            min_size=(980, 640),
            background_color="#05080f",
            minimized=start_minimized,
            fullscreen=fullscreen,
            text_select=True,
        )
        webview.start()
        return 0
    finally:
        if server is not None:
            server.should_exit = True


def _set_windows_app_id() -> None:
    if platform.system() != "Windows":
        return
    try:
        import ctypes

        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("Jarvis.PersonalAssistant.Desktop")
    except Exception:  # noqa: BLE001 - cosmetic only
        pass


def main() -> None:
    parser = argparse.ArgumentParser(description="Launch the JARVIS desktop application.")
    parser.add_argument("--host", default=os.environ.get("JARVIS_HOST", "127.0.0.1"))
    parser.add_argument("--port", type=int, default=int(os.environ.get("JARVIS_PORT", "8000")))
    parser.add_argument("--browser", action="store_true", help="Use the default browser instead of a native window")
    args = parser.parse_args()
    _set_windows_app_id()
    raise SystemExit(run(args))


if __name__ == "__main__":
    main()
