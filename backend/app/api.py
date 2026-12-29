"""REST and WebSocket routes for JARVIS."""

from __future__ import annotations

import asyncio
import logging
import os
from pathlib import Path
from typing import Any

import psutil
from fastapi import APIRouter, Body, File, Form, HTTPException, Query, Request, Response, UploadFile, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from pydantic import BaseModel, Field

from . import __version__
from .config import SNAPSHOT_DIR, TTS_DIR
from .security import tokens_equal
from .services.ai.providers import ProviderError
from .services.assistant import AssistantService
from .services.automation.tools import TOOL_SPECS, ToolError
from .services.devices import PairingError
from .services.search_service import SearchError
from .services.startup import apply_startup_setting
from .services.vision.service import VisionError
from .settings_defaults import SettingsError
from .utils import clean_text, parse_iso

logger = logging.getLogger("jarvis.api")
router = APIRouter(prefix="/api")


# ---------------------------------------------------------------------------
# Request models
# ---------------------------------------------------------------------------
class ChatIn(BaseModel):
    message: str = Field(min_length=1, max_length=8000)
    conversation_id: str | None = None
    speak: bool = False


class TitleIn(BaseModel):
    title: str | None = None


class MemoryIn(BaseModel):
    content: str = Field(min_length=1, max_length=4000)
    kind: str = "fact"
    tags: list[str] = []


class MemoryUpdateIn(BaseModel):
    content: str | None = None
    kind: str | None = None
    tags: list[str] | str | None = None


class ExtractIn(BaseModel):
    conversation_id: str | None = None


class NoteIn(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    content: str = ""


class NoteUpdateIn(BaseModel):
    title: str | None = None
    content: str | None = None


class VisionStartIn(BaseModel):
    device_index: int | None = None
    browser_mode: bool = False


class SpeakIn(BaseModel):
    text: str = Field(min_length=1, max_length=5000)


class ApiKeyIn(BaseModel):
    provider: str
    api_key: str = ""


class ProviderIn(BaseModel):
    provider: str | None = None


class WorkflowStepIn(BaseModel):
    tool: str
    params: dict[str, Any] = {}
    label: str | None = None


class WorkflowIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    description: str = ""
    steps: list[dict[str, Any]]
    enabled: bool = True


class WorkflowUpdateIn(BaseModel):
    name: str | None = None
    description: str | None = None
    steps: list[dict[str, Any]] | None = None
    enabled: bool | None = None


class NotificationIn(BaseModel):
    title: str = Field(min_length=1, max_length=160)
    message: str = Field(min_length=1, max_length=1000)
    category: str = "system"
    level: str = "info"
    spoken: bool = False


class ReminderIn(BaseModel):
    title: str = Field(min_length=1, max_length=300)
    due_at: str


class ReminderUpdateIn(BaseModel):
    title: str | None = None
    due_at: str | None = None
    completed: bool | None = None


class SearchIn(BaseModel):
    query: str = Field(min_length=1, max_length=400)
    limit: int = 5


class PairIn(BaseModel):
    code: str = Field(min_length=1, max_length=20)
    name: str = "Companion device"


def ctx_of(request: Request) -> Any:
    return request.app.state.ctx


def is_local_request(request: Request) -> bool:
    host = (request.client.host if request.client else "") or ""
    host = host.replace("::ffff:", "")
    return host in {"127.0.0.1", "::1", "localhost", "testclient"} or host.startswith("127.")


# ---------------------------------------------------------------------------
# System
# ---------------------------------------------------------------------------
@router.get("/health")
async def health(request: Request) -> dict[str, Any]:
    import platform

    ctx = ctx_of(request)
    return {
        "ok": True,
        "version": __version__,
        "platform": platform.system(),
        "emergency_stop": ctx.executor.emergency_active,
    }


@router.get("/bootstrap")
async def bootstrap(request: Request) -> dict[str, Any]:
    return await ctx_of(request).build_bootstrap()


# ---------------------------------------------------------------------------
# Settings & AI
# ---------------------------------------------------------------------------
def _ai_config_changed(old: dict[str, Any], new: dict[str, Any]) -> bool:
    for section in ("routing_mode", "preferred_provider", "allow_fallback"):
        if old["ai"].get(section) != new["ai"].get(section):
            return True
    for provider in ("gemini", "groq", "ollama"):
        for key in ("enabled", "model", "base_url"):
            if old["ai"][provider].get(key) != new["ai"][provider].get(key):
                return True
    return False


@router.get("/settings")
async def get_settings(request: Request) -> dict[str, Any]:
    return {"settings": ctx_of(request).settings.public()}


@router.put("/settings")
async def put_settings(request: Request, payload: dict[str, Any] = Body(...)) -> dict[str, Any]:
    ctx = ctx_of(request)
    try:
        new_settings, old_settings = ctx.settings.update(payload)
    except SettingsError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=400, detail=f"Could not save settings: {exc}") from exc

    if _ai_config_changed(old_settings, new_settings):
        ctx.providers.invalidate()
    if old_settings["camera"] != new_settings["camera"]:
        ctx.vision.apply_settings()
    if old_settings["startup"].get("launch_on_startup") != new_settings["startup"].get("launch_on_startup"):
        applied, message = await asyncio.to_thread(apply_startup_setting, bool(new_settings["startup"]["launch_on_startup"]))
        logger.info("Startup setting: %s", message)
    providers = await ctx.providers.summary(refresh=False)
    ctx.hub.publish("settings", {"settings": ctx.settings.public(), "providers": providers})
    return {"settings": ctx.settings.public(), "providers": providers}


@router.put("/settings/api-key")
async def put_api_key(request: Request, body: ApiKeyIn) -> dict[str, Any]:
    ctx = ctx_of(request)
    try:
        ctx.settings.set_api_key(body.provider, body.api_key)
    except SettingsError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    ctx.providers.invalidate(body.provider)
    providers = await ctx.providers.summary(refresh=False)
    ctx.hub.publish("settings", {"settings": ctx.settings.public(), "providers": providers})
    return {"providers": providers}


@router.post("/ai/test")
async def ai_test(request: Request, body: ProviderIn) -> dict[str, Any]:
    ctx = ctx_of(request)
    if not body.provider:
        raise HTTPException(status_code=422, detail="A provider is required")
    result = await ctx.providers.test_provider(body.provider)
    return result


@router.post("/ai/models")
async def ai_models(request: Request, body: ProviderIn = Body(default=ProviderIn())) -> dict[str, Any]:
    ctx = ctx_of(request)
    try:
        providers = await ctx.providers.refresh_models(body.provider)
    except ProviderError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    ctx.hub.publish("settings", {"settings": ctx.settings.public(), "providers": providers})
    return {"providers": providers}


@router.get("/ai/providers")
async def ai_providers(request: Request) -> dict[str, Any]:
    return await ctx_of(request).providers.summary(refresh=False)


@router.get("/ai/usage")
async def ai_usage(request: Request, days: int = Query(default=7, ge=1, le=90)) -> dict[str, Any]:
    return ctx_of(request).providers.get_usage_summary(days)


@router.get("/routing/info")
async def routing_info() -> dict[str, Any]:
    return AssistantService.routing_info()


# ---------------------------------------------------------------------------
# Chat & conversations
# ---------------------------------------------------------------------------
@router.post("/chat")
async def chat(request: Request, body: ChatIn) -> dict[str, Any]:
    ctx = ctx_of(request)
    try:
        return await ctx.assistant.chat(body.message, body.conversation_id)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.get("/conversations")
async def list_conversations(request: Request) -> dict[str, Any]:
    return {"items": ctx_of(request).memory.list_conversations()}


@router.post("/conversations")
async def create_conversation(request: Request, body: TitleIn = Body(default=TitleIn())) -> dict[str, Any]:
    ctx = ctx_of(request)
    conv = ctx.memory.create_conversation(body.title)
    # Keep an empty conversation from showing as the newest active one? It is fine once messaged.
    return conv


@router.get("/conversations/{conversation_id}")
async def get_conversation(request: Request, conversation_id: str) -> dict[str, Any]:
    conv = ctx_of(request).memory.get_conversation(conversation_id, with_messages=True)
    if not conv:
        raise HTTPException(status_code=404, detail="Conversation not found")
    return conv


@router.put("/conversations/{conversation_id}")
async def update_conversation(request: Request, conversation_id: str, body: TitleIn) -> dict[str, Any]:
    conv = ctx_of(request).memory.update_conversation(conversation_id, body.title or "Conversation")
    if not conv:
        raise HTTPException(status_code=404, detail="Conversation not found")
    return conv


@router.delete("/conversations/{conversation_id}")
async def delete_conversation(request: Request, conversation_id: str) -> dict[str, Any]:
    if not ctx_of(request).memory.delete_conversation(conversation_id):
        raise HTTPException(status_code=404, detail="Conversation not found")
    return {"ok": True}


# ---------------------------------------------------------------------------
# Memory, notes
# ---------------------------------------------------------------------------
@router.get("/memories")
async def list_memories(request: Request, q: str | None = None, kind: str | None = None) -> dict[str, Any]:
    return {"items": ctx_of(request).memory.list_memories(q=q, kind=kind)}


@router.post("/memories")
async def create_memory(request: Request, body: MemoryIn) -> dict[str, Any]:
    try:
        return ctx_of(request).memory.add_memory(body.content, kind=body.kind, tags=body.tags, source="user")
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.post("/memories/extract")
async def extract_memories(request: Request, body: ExtractIn | None = Body(default=None)) -> dict[str, Any]:
    ctx = ctx_of(request)
    settings = ctx.settings.get()
    if not settings["privacy"].get("memory_enabled", True):
        raise HTTPException(status_code=400, detail="Memory is disabled in Privacy settings. Enable it before extracting memories.")
    try:
        return await ctx.memory.extract_memories(body.conversation_id if body else None, provider_manager=ctx.providers, use_ai=True)
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=500, detail=f"Memory extraction failed: {exc}") from exc


@router.put("/memories/{memory_id}")
async def update_memory(request: Request, memory_id: int, body: MemoryUpdateIn) -> dict[str, Any]:
    patch = body.model_dump(exclude_unset=True)
    memory = ctx_of(request).memory.update_memory(memory_id, patch)
    if not memory:
        raise HTTPException(status_code=404, detail="Memory not found")
    return memory


@router.delete("/memories/{memory_id}")
async def delete_memory(request: Request, memory_id: int) -> dict[str, Any]:
    if not ctx_of(request).memory.delete_memory(memory_id):
        raise HTTPException(status_code=404, detail="Memory not found")
    return {"ok": True}


@router.get("/notes")
async def list_notes(request: Request, q: str | None = None) -> dict[str, Any]:
    return {"items": ctx_of(request).memory.list_notes(q)}


@router.post("/notes")
async def create_note(request: Request, body: NoteIn) -> dict[str, Any]:
    return ctx_of(request).memory.add_note(body.title, body.content)


@router.put("/notes/{note_id}")
async def update_note(request: Request, note_id: int, body: NoteUpdateIn) -> dict[str, Any]:
    note = ctx_of(request).memory.update_note(note_id, body.model_dump(exclude_unset=True))
    if not note:
        raise HTTPException(status_code=404, detail="Note not found")
    return note


@router.delete("/notes/{note_id}")
async def delete_note(request: Request, note_id: int) -> dict[str, Any]:
    if not ctx_of(request).memory.delete_note(note_id):
        raise HTTPException(status_code=404, detail="Note not found")
    return {"ok": True}


# ---------------------------------------------------------------------------
# Vision / environment
# ---------------------------------------------------------------------------
@router.get("/vision/status")
async def vision_status(request: Request) -> dict[str, Any]:
    return ctx_of(request).vision.status()


@router.get("/vision/stream")
async def vision_stream(request: Request) -> StreamingResponse:
    ctx = ctx_of(request)
    running, error = ctx.vision.stream_info()
    if not running:
        raise HTTPException(status_code=503, detail=error or "The backend camera is not running. Start it first.")

    async def generate() -> Any:
        ctx.vision.register_stream_client()
        last_seq = -1
        try:
            while True:
                still_running, _ = ctx.vision.stream_info()
                if not still_running:
                    break
                seq, jpeg = ctx.vision.frame_sequence()
                if jpeg and seq != last_seq:
                    last_seq = seq
                    header = (
                        b"--frame\r\nContent-Type: image/jpeg\r\n"
                        + f"Content-Length: {len(jpeg)}\r\n\r\n".encode("ascii")
                    )
                    yield header + jpeg + b"\r\n"
                await asyncio.sleep(0.04)
        except asyncio.CancelledError:
            raise
        finally:
            ctx.vision.unregister_stream_client()

    return StreamingResponse(
        generate(),
        media_type="multipart/x-mixed-replace; boundary=frame",
        headers={"Cache-Control": "no-cache, no-store, must-revalidate", "Pragma": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.get("/vision/snapshot")
async def vision_snapshot(request: Request) -> Response:
    ctx = ctx_of(request)
    jpeg = ctx.vision.latest_frame(annotated=True)
    if not jpeg:
        raise HTTPException(status_code=404, detail="No camera frame is available yet.")
    return Response(content=jpeg, media_type="image/jpeg", headers={"Cache-Control": "no-store"})


@router.post("/vision/start")
async def vision_start(request: Request, body: VisionStartIn | None = Body(default=None)) -> dict[str, Any]:
    ctx = ctx_of(request)
    opts = body or VisionStartIn()
    try:
        if opts.browser_mode:
            return await asyncio.to_thread(ctx.vision.start_browser_session)
        return await asyncio.to_thread(ctx.vision.start_backend, opts.device_index)
    except VisionError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=500, detail=f"Could not start the camera: {exc}") from exc


@router.post("/vision/stop")
async def vision_stop(request: Request) -> dict[str, Any]:
    try:
        return await asyncio.to_thread(ctx_of(request).vision.stop)
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=500, detail=f"Could not stop the camera: {exc}") from exc


@router.post("/vision/analyze-frame")
async def vision_analyze_frame(
    request: Request,
    file: UploadFile = File(...),
    browser_mode: str | None = Form(default=None),
    device_index: int | None = Form(default=None),
) -> dict[str, Any]:
    ctx = ctx_of(request)
    try:
        data = await file.read()
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=400, detail=f"Could not read the frame: {exc}") from exc
    try:
        return await ctx.vision.analyze_browser_frame(data, file.filename or "frame.jpg")
    except VisionError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc


@router.get("/vision/events")
async def vision_events(request: Request, limit: int = Query(default=50, ge=1, le=200)) -> dict[str, Any]:
    return {"items": ctx_of(request).notifications.list_events(limit=limit, vision_only=True)}


@router.post("/vision/save-snapshot")
async def vision_save_snapshot(request: Request) -> dict[str, Any]:
    try:
        path = await asyncio.to_thread(ctx_of(request).vision.save_snapshot)
    except VisionError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc
    return {"ok": True, "path": path}


# ---------------------------------------------------------------------------
# Voice
# ---------------------------------------------------------------------------
@router.get("/voice/status")
async def voice_status(request: Request) -> dict[str, Any]:
    return ctx_of(request).voice.status()


@router.post("/voice/transcribe")
async def voice_transcribe(request: Request, file: UploadFile = File(...)) -> dict[str, Any]:
    ctx = ctx_of(request)
    data = await file.read()
    try:
        return await ctx.voice.transcribe(data, file.filename or "audio.webm")
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@router.post("/voice/speak")
async def voice_speak(request: Request, body: SpeakIn) -> dict[str, Any]:
    ctx = ctx_of(request)
    try:
        return await ctx.voice.speak(body.text)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@router.get("/voice/audio/{filename}")
async def voice_audio(request: Request, filename: str) -> FileResponse:
    # Only serve generated speech files from the dedicated folder.
    safe_name = Path(filename).name
    if safe_name != filename or not safe_name.startswith("speech-") or not safe_name.endswith(".wav"):
        raise HTTPException(status_code=404, detail="Audio file not found")
    path = (TTS_DIR / safe_name).resolve()
    if path.parent != TTS_DIR.resolve() or not path.exists():
        raise HTTPException(status_code=404, detail="Audio file not found")
    return FileResponse(path, media_type="audio/wav", filename=safe_name)


# ---------------------------------------------------------------------------
# Computer & automation
# ---------------------------------------------------------------------------
def _running_apps() -> list[dict[str, Any]]:
    apps: list[dict[str, Any]] = []
    for proc in psutil.process_iter(["pid", "name"]):
        try:
            name = (proc.info.get("name") or "").strip()
            if not name:
                continue
            memory_mb = round(proc.memory_info().rss / (1024 * 1024), 1)
            apps.append(
                {
                    "pid": int(proc.info["pid"]),
                    "name": name,
                    "cpu_percent": 0.0,
                    "memory_mb": memory_mb,
                }
            )
        except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess, OSError):
            continue
        except Exception:  # noqa: BLE001
            continue
    apps.sort(key=lambda item: item["memory_mb"], reverse=True)
    return apps[:40]


@router.get("/computer/info")
async def computer_info(request: Request) -> dict[str, Any]:
    return await asyncio.to_thread(ctx_of(request).system_monitor.get_info)


@router.get("/computer/apps")
async def computer_apps(request: Request) -> dict[str, Any]:
    ctx = ctx_of(request)
    running = await asyncio.to_thread(_running_apps)
    available = await asyncio.to_thread(ctx.tools.available_apps)
    return {"running": running, "available": available}


@router.get("/automation/tools")
async def automation_tools() -> dict[str, Any]:
    return {"items": TOOL_SPECS}


@router.get("/automation/history")
async def automation_history(request: Request, limit: int = Query(default=100, ge=1, le=500)) -> dict[str, Any]:
    return {"items": ctx_of(request).executor.list_history(limit)}


@router.get("/tasks")
async def list_tasks(
    request: Request,
    active: bool | None = None,
    limit: int = Query(default=50, ge=1, le=200),
) -> dict[str, Any]:
    return {"items": ctx_of(request).executor.list_tasks(active=active, limit=limit)}


@router.post("/tasks/{task_id}/cancel")
async def cancel_task(request: Request, task_id: str) -> dict[str, Any]:
    task = ctx_of(request).executor.cancel_task(task_id)
    if not task:
        raise HTTPException(status_code=404, detail="Task not found")
    return task


@router.get("/approvals")
async def list_approvals(request: Request, status: str | None = Query(default="pending")) -> dict[str, Any]:
    wanted = None if status in (None, "", "all") else status
    return {"items": ctx_of(request).executor.list_approvals(status=wanted)}


@router.post("/approvals/{approval_id}/approve")
async def approve(request: Request, approval_id: str) -> dict[str, Any]:
    try:
        approval = ctx_of(request).executor.approve(approval_id)
    except ToolError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    if not approval:
        raise HTTPException(status_code=404, detail="Approval not found")
    return approval


@router.post("/approvals/{approval_id}/reject")
async def reject(request: Request, approval_id: str) -> dict[str, Any]:
    try:
        approval = ctx_of(request).executor.reject(approval_id)
    except ToolError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    if not approval:
        raise HTTPException(status_code=404, detail="Approval not found")
    return approval


@router.get("/workflows")
async def list_workflows(request: Request) -> dict[str, Any]:
    return {"items": ctx_of(request).executor.list_workflows()}


@router.post("/workflows")
async def create_workflow(request: Request, body: WorkflowIn) -> dict[str, Any]:
    try:
        return ctx_of(request).executor.create_workflow(body.name, body.steps, body.description, body.enabled)
    except ToolError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.put("/workflows/{workflow_id}")
async def update_workflow(request: Request, workflow_id: str, body: WorkflowUpdateIn) -> dict[str, Any]:
    patch = body.model_dump(exclude_unset=True)
    # Avoid wiping fields with explicit null values.
    patch = {k: v for k, v in patch.items() if v is not None}
    try:
        workflow = ctx_of(request).executor.update_workflow(workflow_id, patch)
    except ToolError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if not workflow:
        raise HTTPException(status_code=404, detail="Workflow not found")
    return workflow


@router.delete("/workflows/{workflow_id}")
async def delete_workflow(request: Request, workflow_id: str) -> dict[str, Any]:
    if not ctx_of(request).executor.delete_workflow(workflow_id):
        raise HTTPException(status_code=404, detail="Workflow not found")
    return {"ok": True}


@router.post("/workflows/{workflow_id}/run")
async def run_workflow(request: Request, workflow_id: str) -> dict[str, Any]:
    ctx = ctx_of(request)
    workflow = ctx.executor.get_workflow(workflow_id)
    if not workflow:
        raise HTTPException(status_code=404, detail="Workflow not found")
    if not workflow["enabled"]:
        raise HTTPException(status_code=409, detail="This workflow is disabled. Enable it before running.")
    from .utils import new_id

    try:
        outcome = await ctx.executor.execute_plan(workflow["name"], workflow["steps"], kind="workflow", workflow_run_id=new_id())
    except ToolError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    task = outcome.get("task") or {}
    approval = outcome.get("approval")
    return {
        "task_id": task.get("id"),
        "reply": outcome.get("reply", ""),
        "approval_id": approval["id"] if approval else None,
        "status": outcome.get("status"),
    }


@router.post("/automation/stop")
async def automation_stop(request: Request) -> dict[str, Any]:
    ctx = ctx_of(request)
    result = ctx.executor.emergency_stop()
    return {
        "ok": True,
        "message": "Emergency stop active. Pending approvals were rejected and tasks were cancelled.",
        "emergency_stop": True,
        "tasks_cancelled": result.get("tasks_cancelled", 0),
        "approvals_rejected": result.get("approvals_rejected", 0),
    }


@router.post("/automation/clear-stop")
async def automation_clear_stop(request: Request) -> dict[str, Any]:
    ctx_of(request).executor.clear_emergency_stop()
    return {"ok": True, "emergency_stop": False}


@router.get("/events")
async def list_events(
    request: Request,
    limit: int = Query(default=50, ge=1, le=500),
    type: str | None = None,
) -> dict[str, Any]:
    return {"items": ctx_of(request).notifications.list_events(limit=limit, event_type=type)}


@router.get("/notifications")
async def list_notifications(
    request: Request,
    unread_only: bool = False,
    limit: int = Query(default=50, ge=1, le=200),
) -> dict[str, Any]:
    return ctx_of(request).notifications.list_notifications(unread_only=unread_only, limit=limit)


@router.post("/notifications")
async def create_notification(request: Request, body: NotificationIn) -> dict[str, Any]:
    notification = ctx_of(request).notifications.notify(
        body.title, body.message, category=body.category, level=body.level, spoken=body.spoken
    )
    if notification is None:
        raise HTTPException(status_code=500, detail="Notification could not be created")
    return notification


@router.post("/notifications/read-all")
async def notifications_read_all(request: Request) -> dict[str, Any]:
    ctx_of(request).notifications.mark_all_read()
    return {"ok": True}


@router.post("/notifications/{notification_id}/read")
async def notification_read(request: Request, notification_id: int) -> dict[str, Any]:
    notification = ctx_of(request).notifications.mark_read(notification_id)
    if not notification:
        raise HTTPException(status_code=404, detail="Notification not found")
    return notification


@router.delete("/notifications/{notification_id}")
async def notification_delete(request: Request, notification_id: int) -> dict[str, Any]:
    if not ctx_of(request).notifications.delete_notification(notification_id):
        raise HTTPException(status_code=404, detail="Notification not found")
    return {"ok": True}


@router.get("/reminders")
async def list_reminders(request: Request) -> dict[str, Any]:
    return {"items": ctx_of(request).reminders.list()}


@router.post("/reminders")
async def create_reminder(request: Request, body: ReminderIn) -> dict[str, Any]:
    try:
        return ctx_of(request).reminders.create(body.title, body.due_at)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.put("/reminders/{reminder_id}")
async def update_reminder(request: Request, reminder_id: int, body: ReminderUpdateIn) -> dict[str, Any]:
    try:
        reminder = ctx_of(request).reminders.update(reminder_id, body.model_dump(exclude_unset=True))
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    if not reminder:
        raise HTTPException(status_code=404, detail="Reminder not found")
    return reminder


@router.delete("/reminders/{reminder_id}")
async def delete_reminder(request: Request, reminder_id: int) -> dict[str, Any]:
    if not ctx_of(request).reminders.delete(reminder_id):
        raise HTTPException(status_code=404, detail="Reminder not found")
    return {"ok": True}


@router.post("/search/web")
async def search_web(request: Request, body: SearchIn) -> dict[str, Any]:
    try:
        return await ctx_of(request).search.search(body.query, body.limit)
    except SearchError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


@router.get("/system/resources")
async def system_resources(request: Request) -> dict[str, Any]:
    ctx = ctx_of(request)
    return ctx.system_monitor.latest() or await asyncio.to_thread(ctx.system_monitor.sample_resources)


# ---------------------------------------------------------------------------
# Remote / companion devices
# ---------------------------------------------------------------------------
@router.get("/devices")
async def list_devices(request: Request) -> dict[str, Any]:
    ctx = ctx_of(request)
    return ctx.devices.status(bool(ctx.settings.get()["remote"].get("enabled")))


@router.post("/devices/pairing/start")
async def pairing_start(request: Request) -> dict[str, Any]:
    if not is_local_request(request):
        raise HTTPException(status_code=403, detail="Pairing codes can only be created on the JARVIS computer.")
    ctx = ctx_of(request)
    try:
        result = await asyncio.to_thread(ctx.devices.start_pairing)
    except PairingError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    ctx.hub.publish("devices", ctx.devices.status(bool(ctx.settings.get()["remote"].get("enabled"))))
    return result


@router.post("/devices/pair")
async def pair_device(request: Request, body: PairIn) -> dict[str, Any]:
    ctx = ctx_of(request)
    try:
        result = await asyncio.to_thread(ctx.devices.pair, body.code, body.name)
    except PairingError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return result


@router.delete("/devices/{device_id}")
async def revoke_device(request: Request, device_id: str) -> dict[str, Any]:
    ctx = ctx_of(request)
    if not ctx.devices.revoke(device_id):
        raise HTTPException(status_code=404, detail="Device not found")
    return {"ok": True}
