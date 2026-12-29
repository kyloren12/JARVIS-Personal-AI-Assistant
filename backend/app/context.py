"""Application service container (composition root)."""

from __future__ import annotations

import asyncio
from typing import Any

from .config import DB_PATH, MODEL_DIR, SECRET_KEY_PATH, SNAPSHOT_DIR
from .database import Database
from .utils import now_iso
from .events import EventHub
from .security import SecretVault
from .services.ai.manager import ProviderManager
from .services.assistant import AssistantService
from .services.automation.executor import AutomationExecutor
from .services.automation.tools import ToolBox
from .services.devices import DeviceService
from .services.memory_service import MemoryService
from .services.notification_service import NotificationService
from .services.reminder_service import ReminderService
from .services.search_service import SearchService
from .services.settings_service import SettingsService
from .services.system_monitor import SystemMonitor
from .services.voice_service import VoiceService


class AppContext:
    def __init__(self) -> None:
        self.db = Database(DB_PATH)
        self.db.initialize()
        self.vault = SecretVault(SECRET_KEY_PATH)
        self.settings = SettingsService(self.db, self.vault)
        self.settings.ensure_loaded()
        self.hub = EventHub()
        self.devices = DeviceService(self.db)

        self.memory = MemoryService(self.db)
        self.notifications = NotificationService(self.db, self.hub, self.settings)
        self.reminders = ReminderService(self.db, self.notifications, self.hub)
        self.voice = VoiceService(self.settings)
        self.providers = ProviderManager(self.settings, self.db, self.hub, self.notifications)
        self.search = SearchService()

        # Vision needs notifications + settings; SystemMonitor then gets vision.
        from .services.vision.service import VisionService

        self.vision = VisionService(self.settings, self.notifications, self.hub, MODEL_DIR, SNAPSHOT_DIR)
        self.system_monitor = SystemMonitor(self.settings, self.hub, self.notifications, self.vision)
        self.vision.resource_provider = self.system_monitor.latest

        self.tools = ToolBox(self.db, self.settings, self.memory, self.system_monitor.get_info)
        self.executor = AutomationExecutor(self.db, self.settings, self.hub, self.notifications, self.tools)
        self.executor.recover_interrupted()
        self.assistant = AssistantService(
            db=self.db,
            settings_service=self.settings,
            hub=self.hub,
            memory=self.memory,
            notifications=self.notifications,
            reminders=self.reminders,
            vision=self.vision,
            voice=self.voice,
            search=self.search,
            providers=self.providers,
            tools=self.tools,
            executor=self.executor,
            system_monitor=self.system_monitor,
        )
        self.stop_event = asyncio.Event()
        import threading

        self.thread_stop = threading.Event()
        self.background_tasks: list[asyncio.Task[Any]] = []

    async def build_bootstrap(self) -> dict[str, Any]:
        import platform as _platform

        from . import __version__

        settings_public = self.settings.public()
        providers = await self.providers.summary(refresh=False)
        resources = self.system_monitor.latest() or self.system_monitor.sample_resources()
        vision_status = self.vision.status()
        notifications = self.notifications.list_notifications(limit=30)
        conversations = self.memory.list_conversations(limit=50)
        active_conversation = self.memory.latest_conversation()
        tasks = self.executor.list_tasks(active=None, limit=30)
        events = self.notifications.list_events(limit=30)
        approvals = self.executor.list_approvals(status="pending")
        workflows = self.executor.list_workflows()
        history = self.executor.list_history(limit=30)
        reminders = self.reminders.list()
        usage = self.providers.get_usage_summary(7)
        devices = self.devices.status(bool(settings_public["remote"].get("enabled")))
        vision_cap = self.vision.capabilities()
        voice_status = self.voice.status()
        capabilities = {
            "camera": {"cv2": vision_cap["cv2"], "devices": vision_cap["devices"]},
            "voice": {
                "browser_stt": True,
                "browser_tts": True,
                "whisper_available": voice_status["stt"]["whisper"],
                "system_tts_available": voice_status["tts"]["system"],
                "system_tts_reason": voice_status["tts"].get("system_reason") or "",
            },
            "vision": {"detector": vision_cap["detector"], "hands": vision_cap["hands"]},
            "automation": self.system_monitor.capabilities(),
        }
        return {
            "now": now_iso(),
            "version": __version__,
            "platform": {
                "system": _platform.system(),
                "release": _platform.release(),
                "machine": _platform.machine(),
                "hostname": _platform.node(),
                "python": _platform.python_version(),
            },
            "settings": settings_public,
            "providers": providers,
            "resources": resources,
            "vision": vision_status,
            "conversations": conversations,
            "active_conversation": active_conversation,
            "tasks": tasks,
            "events": events,
            "notifications": notifications["items"],
            "unread_notifications": notifications["unread_count"],
            "approvals": approvals,
            "workflows": workflows,
            "action_history": history,
            "reminders": reminders,
            "usage": usage,
            "devices": devices,
            "emergency_stop": self.executor.emergency_active,
            "capabilities": capabilities,
        }

    async def shutdown(self) -> None:
        self.stop_event.set()
        self.thread_stop.set()
        for task in self.background_tasks:
            task.cancel()
        for task in self.background_tasks:
            try:
                await task
            except (asyncio.CancelledError, Exception):  # noqa: BLE001
                pass
        try:
            if self.vision.status().get("running"):
                await asyncio.to_thread(self.vision.stop)
        except Exception:  # noqa: BLE001
            pass
        try:
            await self.providers.close()
        except Exception:  # noqa: BLE001
            pass
        try:
            await self.search.close()
        except Exception:  # noqa: BLE001
            pass
