"""Resource monitoring, OS idle detection, and sleep/resume handling."""

from __future__ import annotations

import asyncio
import importlib.util
import logging
import os
import platform
import shutil
import socket
import subprocess
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import psutil

from ..config import SNAPSHOT_DIR
from ..utils import now_iso

logger = logging.getLogger("jarvis.system")


def _cpu_model() -> str:
    try:
        if platform.system() == "Linux":
            with open("/proc/cpuinfo", "r", encoding="utf-8", errors="ignore") as handle:
                for line in handle:
                    if line.lower().startswith("model name"):
                        return line.split(":", 1)[1].strip()
        elif platform.system() == "Darwin":
            out = subprocess.run(["sysctl", "-n", "machdep.cpu.brand_string"], capture_output=True, text=True, timeout=2)
            if out.returncode == 0 and out.stdout.strip():
                return out.stdout.strip()
        elif platform.system() == "Windows":
            return os.environ.get("PROCESSOR_IDENTIFIER") or platform.processor() or "CPU"
    except Exception:  # noqa: BLE001
        pass
    return platform.processor() or "CPU"


class SystemMonitor:
    def __init__(self, settings_service: Any, hub: Any, notifications: Any, vision: Any):
        self.settings = settings_service
        self.hub = hub
        self.notifications = notifications
        self.vision = vision
        self._proc = psutil.Process()
        self._cpu_model = _cpu_model()
        self._last_activity = time.monotonic()
        self._idle_paused = False
        self._last_prune = 0.0
        self._last_resume_event = 0.0
        self._latest: dict[str, Any] | None = None
        # Prime cpu counters so the first sample is meaningful.
        try:
            psutil.cpu_percent(interval=None)
            self._proc.cpu_percent(interval=None)
        except Exception:  # noqa: BLE001
            pass
        self._power_thread: threading.Thread | None = None

    # ------------------------------------------------------------------
    # Activity / idle tracking
    # ------------------------------------------------------------------
    def mark_activity(self) -> None:
        self._last_activity = time.monotonic()

    @staticmethod
    def _os_idle_seconds() -> float | None:
        """Return OS-level idle seconds where available, else None."""
        system = platform.system()
        if system == "Windows":
            try:
                import ctypes
                from ctypes import wintypes

                class LASTINPUTINFO(ctypes.Structure):
                    _fields_ = [("cbSize", wintypes.UINT), ("dwTime", wintypes.DWORD)]

                info = LASTINPUTINFO()
                info.cbSize = ctypes.sizeof(LASTINPUTINFO)
                if ctypes.windll.user32.GetLastInputInfo(ctypes.byref(info)):
                    tick = ctypes.windll.kernel32.GetTickCount()
                    elapsed_ms = (int(tick) - int(info.dwTime)) & 0xFFFFFFFF
                    return max(0.0, elapsed_ms / 1000.0)
            except Exception:  # noqa: BLE001
                return None
            return None
        if system == "Linux" and os.environ.get("DISPLAY"):
            exe = shutil.which("xprintidle")
            if exe:
                try:
                    out = subprocess.run([exe], capture_output=True, text=True, timeout=1)
                    if out.returncode == 0:
                        return max(0.0, float(out.stdout.strip()) / 1000.0)
                except Exception:  # noqa: BLE001
                    return None
        return None

    def idle_seconds(self) -> float:
        os_idle = self._os_idle_seconds()
        if os_idle is not None:
            return os_idle
        return max(0.0, time.monotonic() - self._last_activity)

    # ------------------------------------------------------------------
    # Samples and system info
    # ------------------------------------------------------------------
    def sample_resources(self) -> dict[str, Any]:
        settings = self.settings.get()
        try:
            cpu = float(psutil.cpu_percent(interval=None))
        except Exception:  # noqa: BLE001
            cpu = 0.0
        try:
            vm = psutil.virtual_memory()
            memory_percent = float(vm.percent)
            memory_used_mb = round(vm.used / (1024 * 1024), 1)
            memory_total_mb = round(vm.total / (1024 * 1024), 1)
        except Exception:  # noqa: BLE001
            memory_percent, memory_used_mb, memory_total_mb = 0.0, 0.0, 0.0
        try:
            proc_cpu = float(self._proc.cpu_percent(interval=None))
            proc_mem = round(self._proc.memory_info().rss / (1024 * 1024), 1)
        except Exception:  # noqa: BLE001
            proc_cpu, proc_mem = 0.0, 0.0
        idle_seconds = round(self.idle_seconds(), 1)
        camera_cfg = settings["camera"]
        threshold = float(camera_cfg.get("idle_seconds", 120) or 120)
        idle = idle_seconds >= threshold
        sample = {
            "cpu_percent": round(cpu, 1),
            "memory_percent": round(memory_percent, 1),
            "memory_used_mb": memory_used_mb,
            "memory_total_mb": memory_total_mb,
            "cpu_count": int(psutil.cpu_count(logical=True) or os.cpu_count() or 1),
            "process_cpu_percent": round(proc_cpu, 1),
            "process_memory_mb": proc_mem,
            "idle_seconds": idle_seconds,
            "idle": idle,
            "low_power": bool(settings["resources"].get("low_power_mode")),
            "sampled_at": now_iso(),
        }
        self._latest = sample
        self._handle_idle_policy(idle, camera_cfg)
        return sample

    def _handle_idle_policy(self, idle: bool, camera_cfg: dict[str, Any]) -> None:
        if not camera_cfg.get("pause_when_idle", True):
            self._idle_paused = False
            return
        try:
            status = self.vision.status()
            if idle and status.get("running") and not status.get("paused") and not self._idle_paused:
                self._idle_paused = True
                self.vision.pause("Computer is idle")
            elif not idle and self._idle_paused:
                self._idle_paused = False
                st = self.vision.status()
                if st.get("paused") and "idle" in str(st.get("pause_reason") or "").lower():
                    self.vision.resume("Activity detected")
        except Exception:  # noqa: BLE001
            logger.exception("Idle policy handling failed")

    def latest(self) -> dict[str, Any] | None:
        return self._latest

    def get_info(self) -> dict[str, Any]:
        try:
            vm = psutil.virtual_memory()
            memory = {
                "total_mb": round(vm.total / (1024 * 1024), 1),
                "used_mb": round(vm.used / (1024 * 1024), 1),
                "percent": round(float(vm.percent), 1),
            }
        except Exception:  # noqa: BLE001
            memory = {"total_mb": 0.0, "used_mb": 0.0, "percent": 0.0}
        try:
            root = (os.environ.get("SystemDrive", "C:") + "\\") if platform.system() == "Windows" else "/"
            du = psutil.disk_usage(root)
            disk = {
                "total_gb": round(du.total / (1024**3), 1),
                "used_gb": round(du.used / (1024**3), 1),
                "percent": round(float(du.percent), 1),
            }
        except Exception:  # noqa: BLE001
            disk = {"total_gb": 0.0, "used_gb": 0.0, "percent": 0.0}
        battery = None
        try:
            bat = psutil.sensors_battery()
            if bat is not None:
                battery = {"percent": round(float(bat.percent), 1), "power_plugged": bool(bat.power_plugged)}
        except Exception:  # noqa: BLE001
            battery = None
        try:
            boot = datetime.fromtimestamp(psutil.boot_time(), timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")
        except Exception:  # noqa: BLE001
            boot = now_iso()
        try:
            create = float(self._proc.create_time())
            uptime = max(0.0, time.time() - create)
            pcpu = float(self._proc.cpu_percent(interval=None))
            pmem = round(self._proc.memory_info().rss / (1024 * 1024), 1)
        except Exception:  # noqa: BLE001
            uptime, pcpu, pmem = 0.0, 0.0, 0.0
        try:
            cpu_percent = float(psutil.cpu_percent(interval=None))
        except Exception:  # noqa: BLE001
            cpu_percent = 0.0
        return {
            "platform": {
                "system": platform.system(),
                "release": platform.release(),
                "version": platform.version(),
                "machine": platform.machine(),
                "hostname": socket.gethostname(),
                "user": os.environ.get("USERNAME") or os.environ.get("USER") or "user",
            },
            "cpu": {
                "count": int(psutil.cpu_count(logical=True) or os.cpu_count() or 1),
                "percent": round(cpu_percent, 1),
                "model": self._cpu_model,
            },
            "memory": memory,
            "disk": disk,
            "boot_time": boot,
            "battery": battery,
            "process": {
                "pid": os.getpid(),
                "cpu_percent": round(pcpu, 1),
                "memory_mb": pmem,
                "uptime_seconds": round(uptime, 1),
            },
        }

    def capabilities(self) -> dict[str, Any]:
        return {
            "platform": platform.system(),
            "pyautogui": importlib.util.find_spec("pyautogui") is not None,
            "pywinauto": importlib.util.find_spec("pywinauto") is not None,
        }

    # ------------------------------------------------------------------
    # System events
    # ------------------------------------------------------------------
    def _record_system_event(self, event_type: str, message: str, level: str = "info") -> None:
        try:
            self.notifications.record_event(event_type, message, level, {})
        except Exception:  # noqa: BLE001
            logger.exception("Failed to record system event")

    def _on_suspend(self) -> None:
        self._idle_paused = False
        try:
            self.vision.pause("Computer is suspended")
        except Exception:  # noqa: BLE001
            pass
        self._record_system_event("system_suspend", "Computer is suspending. Camera and heavy services paused.", "info")

    def _on_resume(self) -> None:
        now = time.monotonic()
        if now - self._last_resume_event < 3.0:
            return
        self._last_resume_event = now
        self._idle_paused = False
        self.mark_activity()
        try:
            self.vision.handle_resume()
        except Exception:  # noqa: BLE001
            logger.exception("Failed to resume vision after sleep")
        self._record_system_event("system_resumed", "Computer resumed from sleep. Services restored.", "info")

    def _windows_power_listener(self, stop_event: threading.Event) -> None:
        """Listen for WM_POWERBROADCAST so services pause before sleep and resume after wake."""
        try:
            import ctypes
            from ctypes import wintypes

            user32 = ctypes.windll.user32
            kernel32 = ctypes.windll.kernel32
            LRESULT = ctypes.c_ssize_t
            WNDPROC = ctypes.WINFUNCTYPE(LRESULT, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)

            class WNDCLASSW(ctypes.Structure):
                _fields_ = [
                    ("style", wintypes.UINT),
                    ("lpfnWndProc", WNDPROC),
                    ("cbClsExtra", ctypes.c_int),
                    ("cbWndExtra", ctypes.c_int),
                    ("hInstance", wintypes.HINSTANCE),
                    ("hIcon", wintypes.HICON),
                    ("hCursor", wintypes.HANDLE),
                    ("hbrBackground", wintypes.HBRUSH),
                    ("lpszMenuName", wintypes.LPCWSTR),
                    ("lpszClassName", wintypes.LPCWSTR),
                ]

            monitor = self

            def wndproc(hwnd: int, msg: int, wparam: int, lparam: int) -> int:
                if msg == 0x218:  # WM_POWERBROADCAST
                    if wparam == 0x4:  # PBT_APMSUSPEND
                        monitor._on_suspend()
                    elif wparam in (0x7, 0x12, 0x18):  # RESUME / RESUMEAUTOMATIC / RESUMESUSPEND
                        monitor._on_resume()
                    return 1
                if msg == 0x2:  # WM_DESTROY
                    user32.PostQuitMessage(0)
                    return 0
                return user32.DefWindowProcW(hwnd, msg, wparam, lparam)

            callback = WNDPROC(wndproc)
            wc = WNDCLASSW()
            wc.lpfnWndProc = callback
            wc.hInstance = kernel32.GetModuleHandleW(None)
            wc.lpszClassName = "JarvisPowerListenerWindow"
            user32.RegisterClassW(ctypes.byref(wc))
            hwnd = user32.CreateWindowExW(0, "JarvisPowerListenerWindow", "JARVIS", 0, 0, 0, 0, 0, None, None, wc.hInstance, None)
            if not hwnd:
                return
            msg = wintypes.MSG()
            while not stop_event.is_set():
                ret = user32.GetMessageW(ctypes.byref(msg), None, 0, 0)
                if ret <= 0:
                    break
                user32.TranslateMessage(ctypes.byref(msg))
                user32.DispatchMessageW(ctypes.byref(msg))
            # Keep callback referenced until the loop exits.
            _ = callback
        except Exception:  # noqa: BLE001 - keep the app running without the listener
            logger.info("Windows power broadcast listener is unavailable", exc_info=True)

    def start_power_listener(self, stop_event: threading.Event) -> None:
        if platform.system() != "Windows":
            return
        if self._power_thread is not None and self._power_thread.is_alive():
            return
        self._power_thread = threading.Thread(
            target=self._windows_power_listener, args=(stop_event,), name="jarvis-power", daemon=True
        )
        self._power_thread.start()

    # ------------------------------------------------------------------
    # Background loop
    # ------------------------------------------------------------------
    def _prune(self) -> None:
        now = time.time()
        if now - self._last_prune < 3600:
            return
        self._last_prune = now
        try:
            settings = self.settings.get()
            retain_days = int(settings["privacy"].get("retain_days", 30) or 30)
            self.notifications.prune(retain_days)
            cutoff = now - retain_days * 86400
            for path in Path(SNAPSHOT_DIR).glob("*.jpg"):
                try:
                    if path.stat().st_mtime < cutoff:
                        path.unlink(missing_ok=True)
                except OSError:
                    continue
        except Exception:  # noqa: BLE001
            logger.exception("Retention cleanup failed")

    async def _detect_resume_gap(self) -> None:
        # Monotonic time stops during sleep while wall time keeps moving.
        state = getattr(self, "_gap_state", None)
        now_wall, now_mono = time.time(), time.monotonic()
        if state is not None:
            wall_delta = now_wall - state[0]
            mono_delta = now_mono - state[1]
            if wall_delta - mono_delta > 5.0:
                self._on_resume()
        self._gap_state = (now_wall, now_mono)

    async def run(self, stop_event: asyncio.Event) -> None:
        await self._detect_resume_gap()
        while not stop_event.is_set():
            try:
                await self._detect_resume_gap()
                sample = await asyncio.to_thread(self.sample_resources)
                self.hub.publish("resources", sample)
                await asyncio.to_thread(self._prune)
                low_power = bool(self.settings.get()["resources"].get("low_power_mode"))
                interval = 4.0 if low_power else 2.0
            except Exception:  # noqa: BLE001 - keep monitor alive
                logger.exception("Resource monitoring failed")
                interval = 3.0
            try:
                await asyncio.wait_for(stop_event.wait(), timeout=interval)
            except asyncio.TimeoutError:
                pass
