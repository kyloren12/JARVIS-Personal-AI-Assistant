# JARVIS API Contract (backend ↔ frontend)

Backend base URL: same origin, REST under `/api`, WebSocket at `/ws`.
All JSON unless noted. Errors use `{ "detail": "message" }` with HTTP 4xx/5xx.
All timestamps are ISO-8601 strings.

Frontend dev server (Vite) proxies `/api` and `/ws` to `http://127.0.0.1:8000`.
In production FastAPI serves the built frontend at `/`.

## WebSocket `/ws`

Server pushes JSON frames `{ "type": string, "data": any }`:

- `hello` — data is the bootstrap payload (see `GET /api/bootstrap`).
- `event` — data is an Event (environmental/system/action event).
- `notification` — data is a Notification.
- `resources` — data is a ResourceSample.
- `vision` — data is a VisionStatus.
- `task` — data is a Task (on task create/update).
- `approval` — data is an Approval (on create/decision).
- `settings` — data is `{ settings: PublicSettings, providers: ProviderSummary }`.
- `speak` — data is `{ text: string, category?: string }` (frontend speaks if spoken notifications/voice enabled).
- `stop` — data is `{ active: boolean }` (emergency stop state changed).

Client may send `{ "type": "ping" }`; server replies `{ "type": "pong", "data": {} }`.

If remote access is enabled, a non-loopback WebSocket client must pass `?token=<device token>`.

## Core payloads

### PublicSettings

```jsonc
{
  "general": { "assistant_name": "JARVIS", "user_name": "Sir" },
  "camera": {
    "device_index": 0, "width": 640, "height": 480, "fps": 8,
    "mode": "on_demand",                  // "on_demand" | "continuous"
    "motion_sensitivity": 35,             // 1..100 (higher = more sensitive)
    "min_motion_area": 500,               // pixels
    "zones": [{ "name": "Desk", "x": 0, "y": 0, "w": 640, "h": 480 }],
    "pause_when_idle": true, "idle_seconds": 120,
    "detect_objects": true, "detect_hands": true,
    "gesture_commands": { "open_palm": "pause_listening", "thumbs_up": "confirm_action", "fist": "stop_interaction", "pointing": "identify_object" }
  },
  "voice": {
    "push_to_talk": true, "wake_word_enabled": false, "wake_word": "jarvis",
    "language": "en-US", "rate": 1.0, "volume": 0.9,
    "tts_provider": "browser",            // "browser" | "system"
    "stt_provider": "browser",            // "browser" | "whisper"
    "whisper_model": "base",
    "spoken_notifications": false
  },
  "ai": {
    "routing_mode": "auto",               // "auto" | "local_only" | "prefer_provider"
    "preferred_provider": "groq",         // "gemini" | "groq" | "ollama"
    "allow_fallback": true,
    "gemini": { "enabled": true, "model": "gemini-3.5-flash-lite", "has_api_key": false, "api_key_hint": "" },
    "groq":   { "enabled": true, "model": "llama-3.3-70b-versatile", "has_api_key": false, "api_key_hint": "" },
    "ollama": { "enabled": true, "base_url": "http://127.0.0.1:11434", "model": "llama3.2:3b", "has_api_key": false, "api_key_hint": "" }
  },
  "permissions": {
    "open_application": "automatic",     // "automatic" | "confirm" | "blocked"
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
    "irreversible_operation": "confirm"
  },
  "automation": {
    "allowed_roots": ["~/Desktop", "~/Documents", "~/Downloads", "~/Projects"],
    "custom_apps": []                    // [{ "name": "My App", "command": "C:\\path\\app.exe", "aliases": ["myapp"] }]
  },
  "privacy": {
    "memory_enabled": true, "auto_extract_memory": false,
    "save_snapshots": false, "retain_days": 30, "cloud_scene_analysis": false
  },
  "notifications": {
    "quiet_hours_enabled": false, "quiet_start": "22:00", "quiet_end": "07:00",
    "motion": false, "tasks": true, "system": true
  },
  "startup": { "launch_on_startup": false, "start_minimized": false },
  "appearance": { "fullscreen_default": false, "reduced_motion": false },
  "resources": { "cpu_limit_percent": 60, "low_power_mode": false },
  "remote": { "enabled": false }
}
```

API keys are NEVER returned. Only `has_api_key` and a masked `api_key_hint` (for example `••••abcd`).

### VisionStatus

```jsonc
{
  "running": false, "source": "none",    // "none" | "backend" | "browser"
  "mode": "on_demand", "device_index": 0,
  "fps": 0.0, "width": 0, "height": 0,
  "paused": false, "pause_reason": null,
  "cameras": [{ "index": 0, "name": "Camera 0" }],
  "last_error": null,
  "motion": {
    "detected": false, "score": 0.0,
    "boxes": [{ "x": 0, "y": 0, "w": 0, "h": 0, "area": 0 }],
    "direction": null, "speed": null,     // speed in px/s
    "tracks": [{ "id": 1, "x": 0, "y": 0, "w": 0, "h": 0, "dx": 0, "dy": 0, "speed": 0, "direction": "right", "age": 1 }],
    "zones_triggered": []
  },
  "objects": [{ "label": "person", "confidence": 0.91, "box": { "x": 0, "y": 0, "w": 0, "h": 0 } }],
  "hands": {
    "available": false, "reason": "optional dependency missing", "count": 0,
    "gestures": [{ "gesture": "open_palm", "label": "Open palm", "score": 0.9, "hand": "Right" }],
    "pose": { "available": false, "reason": "optional dependency missing", "landmarks_count": 0, "head_moved": false }
  },
  "person_present": false,
  "inactivity_seconds": 0,
  "frame_size": [0, 0],
  "updated_at": null
}
```

### Other objects

- Conversation: `{ id, title, created_at, updated_at, messages?: Message[] }`
- Message: `{ id, conversation_id, role: "user"|"assistant"|"system", content, route, provider, model, meta, created_at }`
- Event: `{ id, type, level: "info"|"warning"|"error", message, data, created_at }`
- Notification: `{ id, category, title, message, level: "info"|"success"|"warning"|"error", read: boolean, created_at }`
- Task: `{ id, title, kind, status: "queued"|"running"|"waiting_approval"|"completed"|"failed"|"cancelled", progress: 0, detail, result, created_at, updated_at }`
- Approval: `{ id, action, params, risk, reason, status: "pending"|"approved"|"rejected"|"expired", task_id, workflow_run_id, created_at, decided_at, result }`
- Workflow: `{ id, name, description, steps: [{ tool, params, label? }], enabled, created_at, updated_at }`
- ActionRecord: `{ id, action, params, status: "completed"|"failed"|"denied"|"pending_approval"|"cancelled", requires_approval, result, workflow_run_id, task_id, created_at, completed_at }`
- Memory: `{ id, kind: "fact"|"preference"|"note"|"project"|"context"|"task", content, tags: string[], source, created_at, updated_at }`
- Note: `{ id, title, content, created_at, updated_at }`
- Reminder: `{ id, title, due_at, completed, notified, created_at }`
- Device: `{ id, name, created_at, last_seen_at }`
- ResourceSample: `{ cpu_percent, memory_percent, memory_used_mb, memory_total_mb, cpu_count, process_cpu_percent, process_memory_mb, idle_seconds, idle, low_power, sampled_at }`

### ProviderSummary

```jsonc
{
  "routing_mode": "auto", "preferred_provider": "groq", "allow_fallback": true,
  "providers": {
    "gemini": { "id": "gemini", "name": "Google Gemini", "enabled": true, "configured": false, "has_api_key": false, "api_key_hint": "", "model": "gemini-3.5-flash-lite", "available": false, "last_error": "No API key configured", "models": [], "setup_url": "https://aistudio.google.com/app/apikey" },
    "groq":   { "id": "groq", "name": "Groq", "enabled": true, "configured": false, "has_api_key": false, "api_key_hint": "", "model": "llama-3.3-70b-versatile", "available": false, "last_error": "No API key configured", "models": [], "setup_url": "https://console.groq.com/keys" },
    "ollama": { "id": "ollama", "name": "Ollama (local)", "enabled": true, "configured": true, "has_api_key": false, "api_key_hint": "", "model": "llama3.2:3b", "base_url": "http://127.0.0.1:11434", "available": false, "last_error": "Ollama is not reachable", "models": [], "setup_url": "https://ollama.com/download" }
  }
}
```

### UsageSummary

```jsonc
{
  "today": { "requests": 0, "tokens": 0, "errors": 0 },
  "total": { "requests": 0, "tokens": 0, "errors": 0 },
  "by_provider": [{ "provider": "groq", "requests": 0, "tokens": 0, "avg_latency_ms": 0, "errors": 0 }],
  "by_day": [{ "date": "2026-12-28", "requests": 0, "tokens": 0 }],
  "recent": [{ "id": 1, "provider": "groq", "model": "llama-3.3-70b-versatile", "prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0, "latency_ms": 0, "ok": true, "error": null, "created_at": "..." }]
}
```

## Endpoints

### System

- `GET /api/health` → `{ "ok": true, "version": "1.0.0", "platform": "Linux", "emergency_stop": false }`
- `GET /api/bootstrap` → aggregate:
  ```jsonc
  {
    "now": "...", "version": "1.0.0",
    "platform": { "system": "Windows", "release": "...", "machine": "AMD64", "hostname": "...", "python": "3.12.0" },
    "settings": { /* PublicSettings */ },
    "providers": { /* ProviderSummary */ },
    "resources": { /* ResourceSample */ },
    "vision": { /* VisionStatus */ },
    "conversations": [ /* Conversation, newest first, without messages */ ],
    "active_conversation": { /* Conversation with messages */ } | null,
    "tasks": [ /* Task, newest first, limit 30 */ ],
    "events": [ /* Event, newest first, limit 30 */ ],
    "notifications": [ /* Notification, newest first, limit 30 */ ],
    "unread_notifications": 0,
    "approvals": [ /* pending Approval */ ],
    "workflows": [ /* Workflow */ ],
    "action_history": [ /* ActionRecord, limit 30 */ ],
    "reminders": [ /* Reminder */ ],
    "usage": { /* UsageSummary */ },
    "devices": { "items": [ /* Device */ ], "remote_access_enabled": false, "pairing_active": false, "pairing_expires_at": null },
    "emergency_stop": false,
    "capabilities": {
      "camera": { "cv2": true, "devices": [ /* {index,name} */ ] },
      "voice": { "browser_stt": true, "browser_tts": true, "whisper_available": false, "system_tts_available": false, "system_tts_reason": "..." },
      "vision": { "detector": { "available": true, "model": "yolov8n.onnx", "reason": null }, "hands": { "available": false, "reason": "..." } },
      "automation": { "platform": "Linux", "pyautogui": false, "pywinauto": false }
    }
  }
  ```

### Settings

- `GET /api/settings` → `{ "settings": PublicSettings }`
- `PUT /api/settings` body: partial PublicSettings (nested objects are deep-merged) → `{ "settings": PublicSettings, "providers": ProviderSummary }`. Unknown keys are ignored. Secret fields are ignored here.
- `PUT /api/settings/api-key` body `{ "provider": "gemini"|"groq"|"ollama", "api_key": "..." }` → `{ "providers": ProviderSummary }`. An empty `api_key` clears the stored key.
- `POST /api/ai/test` body `{ "provider": "gemini"|"groq"|"ollama" }` → `{ "ok": true, "provider": "groq", "model": "...", "message": "Connection OK", "latency_ms": 412 }` (or `ok:false` + `message`).
- `POST /api/ai/models` body `{ "provider"?: "gemini"|"groq"|"ollama" }` → `{ "providers": ProviderSummary }`; fetches real model lists from providers. Returns 502 when the provider rejects the request (for example an invalid API key).
- `GET /api/ai/providers` → ProviderSummary
- `GET /api/ai/usage?days=7` → UsageSummary
- `GET /api/routing/info` → `{ "local_intents": [{ "intent": "time", "examples": ["What time is it?"], "description": "Answered locally, no API call." }], "modes": [...] }` (optional reference data for the AI page).

### Chat & conversations

- `POST /api/chat` body `{ "message": "string", "conversation_id": "optional", "speak": false }` →
  ```jsonc
  {
    "conversation_id": "uuid",
    "reply": "assistant reply text",
    "user_message": { /* Message */ },
    "assistant_message": { /* Message */ },
    "intent": "time", "route": "local",
    "provider": null, "model": null,
    "meta": { "notice": "optional text", "task_id": "optional", "approval_id": "optional" },
    "tasks": [ /* tasks created by this request, if any */ ]
  }
  ```
  `route` is one of `"local"`, `"memory"`, `"vision"`, `"automation"`, `"planning"`, `"search"`, `"cloud"`.
- `GET /api/conversations` → `{ "items": [Conversation] }` (newest first)
- `POST /api/conversations` body `{ "title"?: "New conversation" }` → Conversation
- `GET /api/conversations/{id}` → Conversation with `messages`
- `PUT /api/conversations/{id}` body `{ "title": "..." }` → Conversation
- `DELETE /api/conversations/{id}` → `{ "ok": true }`

### Memory

- `GET /api/memories?q=&kind=` → `{ "items": [Memory] }`
- `POST /api/memories` body `{ "content": "...", "kind"?: "fact", "tags"?: [] }` → Memory
- `PUT /api/memories/{id}` body partial → Memory
- `DELETE /api/memories/{id}` → `{ "ok": true }`
- `POST /api/memories/extract` body `{ "conversation_id"?: "..." }` → `{ "created": [Memory], "message": "..." }`
- `GET /api/notes?q=` → `{ "items": [Note] }`
- `POST /api/notes` body `{ "title": "...", "content": "..." }` → Note
- `PUT /api/notes/{id}` body partial → Note
- `DELETE /api/notes/{id}` → `{ "ok": true }`

### Vision / environment

- `GET /api/vision/status` → VisionStatus
- `GET /api/vision/stream` → MJPEG stream (`multipart/x-mixed-replace`) while the backend camera is running; 503 when it is not. Use as `<img src="/api/vision/stream?session=timestamp">`.
- `GET /api/vision/snapshot` → latest annotated JPEG; 404 when no frame.
- `POST /api/vision/start` body `{ "device_index"?: 0, "browser_mode"?: false }` → VisionStatus. Starts the backend OpenCV camera (or marks browser mode when `browser_mode: true`). If no physical camera exists, returns 503 with `detail`.
- `POST /api/vision/stop` → VisionStatus
- `POST /api/vision/analyze-frame` multipart form field `file` (JPEG/PNG from browser webcam); optional form field `device_index`; optional form field `browser_mode=true` → `{ "motion": {...}, "objects": [...], "hands": {...}, "person_present": false, "frame_size": [w,h], "inactivity_seconds": 0.0, "updated_at": "..." }`. Browser mode starts implicitly when the first frame arrives without an explicit start call. The backend updates shared VisionStatus, emits events, and returns annotations in frame pixel coordinates. Frontend calls this at the configured FPS / every ~200–500 ms while browser camera is active.
- `GET /api/vision/events?limit=50` → `{ "items": [Event] }` (vision event types only)
- `POST /api/vision/save-snapshot` → `{ "ok": true, "path": "data/snapshots/..." }` (only when a frame exists and privacy.save_snapshots is allowed; otherwise 400)

### Voice

- `GET /api/voice/status` → `{ "stt": { "browser": true, "whisper": false, "whisper_reason": "..." }, "tts": { "browser": true, "system": false, "system_reason": "System TTS uses Windows SAPI; use browser voice on this platform." }, "wake_word_available": true }`
- `POST /api/voice/transcribe` multipart field `file` (audio) → `{ "text": "...", "provider": "whisper", "language": "en" }`; 503 if faster-whisper is not installed.
- `POST /api/voice/speak` body `{ "text": "..." }` → either JSON `{ "mode": "browser" }` when provider is browser, or `{ "mode": "audio", "url": "/api/voice/audio/<file>.wav" }` when `voice.tts_provider == "system"` and Windows SAPI is available. Returns 503 with a clear message when system TTS is unavailable on this platform.

### Computer & automation

- `GET /api/computer/info` → `{ "platform": {system, release, version, machine, hostname, user}, "cpu": {count, percent, model}, "memory": {total_mb, used_mb, percent}, "disk": {total_gb, used_gb, percent}, "boot_time": "...", "battery": {percent, power_plugged} | null, "process": {pid, cpu_percent, memory_mb, uptime_seconds} }`
- `GET /api/computer/apps` → `{ "running": [{pid, name, cpu_percent, memory_mb}], "available": [{id, name, aliases, command, available, category}] }`
- `GET /api/automation/tools` → `{ "items": [{ "tool", "label", "description", "category", "params": [{ "name", "label", "type": "text"|"number"|"textarea", "required": bool, "default"?, "placeholder"? }] }] }`
- `GET /api/automation/history?limit=100` → `{ "items": [ActionRecord] }`
- `GET /api/tasks?active=true|false&limit=50` → `{ "items": [Task] }` (no `active` param = all newest first)
- `POST /api/tasks/{id}/cancel` → Task
- `GET /api/approvals?status=pending` → `{ "items": [Approval] }`
- `POST /api/approvals/{id}/approve` → Approval (the pending action resumes in the background; task updates arrive over WebSocket)
- `POST /api/approvals/{id}/reject` → Approval
- `GET /api/workflows` → `{ "items": [Workflow] }`
- `POST /api/workflows` body `{ "name", "description"?, "steps": [{ "tool", "params", "label"? }], "enabled"?: true }` → Workflow
- `PUT /api/workflows/{id}` body partial → Workflow
- `DELETE /api/workflows/{id}` → `{ "ok": true }`
- `POST /api/workflows/{id}/run` → `{ "task_id": "...", "reply": "...", "approval_id": "..." | null }`
- `POST /api/automation/stop` → `{ "ok": true, "message": "Emergency stop active. Pending approvals were rejected and tasks were cancelled.", "emergency_stop": true }`
- `POST /api/automation/clear-stop` → `{ "ok": true, "emergency_stop": false }`
- `GET /api/events?limit=50&type=` → `{ "items": [Event] }`
- `GET /api/notifications?unread_only=false&limit=50` → `{ "items": [Notification], "unread_count": 0 }`
- `POST /api/notifications` body `{ "title", "message", "category"?: "system", "level"?: "info", "spoken"?: false }` → Notification
- `POST /api/notifications/{id}/read` → Notification
- `POST /api/notifications/read-all` → `{ "ok": true }`
- `DELETE /api/notifications/{id}` → `{ "ok": true }`
- `GET /api/reminders` → `{ "items": [Reminder] }`
- `POST /api/reminders` body `{ "title", "due_at": "ISO-8601" }` → Reminder
- `PUT /api/reminders/{id}` body partial `{ "completed"?, "title"?, "due_at"? }` → Reminder
- `DELETE /api/reminders/{id}` → `{ "ok": true }`
- `POST /api/search/web` body `{ "query": "...", "limit"?: 5 }` → `{ "query": "...", "provider": "bing"|"duckduckgo", "results": [{ "title", "url", "snippet" }] }` (Bing HTML results are tried first; DuckDuckGo Lite is the fallback. May return 502 with detail on network failure.)
- `GET /api/system/resources` → ResourceSample

### Remote / companion devices

- `GET /api/devices` → `{ "items": [Device], "remote_access_enabled": false, "pairing_active": false, "pairing_expires_at": null }`
- `POST /api/devices/pairing/start` → `{ "code": "123456", "expires_at": "ISO", "expires_in_seconds": 300 }` (local requests only; remote callers need a paired-device bearer token and get 403 when remote access is disabled or 401 without a valid token)
- Remote access rules: `remote.enabled` must be true, the backend must be started with `--host 0.0.0.0`, and every remote `/api/*` request except `/api/health` and `/api/devices/pair` needs `Authorization: Bearer <device token>`. Remote WebSocket clients pass `?token=<device token>`. Pairing codes are one-time, expire after 5 minutes, and lock after 12 wrong attempts.
- `POST /api/devices/pair` body `{ "code": "123456", "name": "Android phone" }` → `{ "device": Device, "token": "one-time-shown-token" }` (no auth; the one-time code is the secret)
- `DELETE /api/devices/{id}` → `{ "ok": true }`

## Chat examples the assistant must handle

- "What time is it?" → local reply with real current time.
- "What is 18 * 7 + 4?" → local exact calculation.
- "Remember that my favorite editor is VS Code." → stores a Memory locally, no cloud call.
- "What do you remember about my editor?" → searches local Memory.
- "What's happening in the room?" / "Is someone in the room?" / "What is moving?" / "What objects are on my desk?" → uses current local vision state; says clearly when the camera is off.
- "Open calculator." → automation task using allowlisted apps (real OS command, or a clear error if the app is not installed).
- "Open youtube.com." → opens real URL in the default browser.
- "Search my files for budget." → searches allowed folders.
- "Find my most recently modified project and open it in VS Code." → local multi-step plan: recent_file/recent_project then open_application.
- "Create a workflow: open calculator and open notepad" (or via Workflow UI) → multi-step plan.
- "Remind me in 10 minutes to stretch." → computes due time, saves a Reminder.
- "Search the web for latest AI news and summarize." → real DuckDuckGo search plus configured AI provider summary; without a provider returns search results and a clear notice (not a made-up summary).
- "Explain quantum computing." → routes to configured cloud/local LLM; if no provider is available, says so clearly and suggests setup. Never pretends to answer with fake AI output.
- "Summarize this document: C:\path\doc.txt" → read allowed document + cloud/local LLM summary.

## Frontend design brief (visual)

Aim for a distinctive, high-craft sci-fi HUD — NOT a generic admin template.

- Palette: near-black charcoal `#05080d` / `#080d14`, cyan `#22d3ee`, electric blue `#38bdf8`, silver `#cbd5e1`, subtle amber/red for warnings/emergency. Use CSS variables. Subtle grid/scanline/noise textures and glows used sparingly.
- Typography: bundled `@fontsource/rajdhani` (display/headings) + `@fontsource/jetbrains-mono` (data/labels) + system sans for body. Uppercase micro-labels with wide tracking.
- Central dashboard: large circular "arc reactor" style assistant visualization (layered rings, SVG/CSS ticks, orbiting nodes) that changes state (idle / listening / thinking / speaking). Animated waveform bars. Voice button integrated. Not a chat bubble layout.
- Panels: technical HUD frames with clipped corners, thin cyan borders, small corner brackets, status LEDs. Use restraint and clean spacing; no clutter.
- Main dashboard 12-column layout (desktop): left nav rail; center assistant + conversation; right/bottom panels for camera, motion, system, AI provider, active tasks, events, notifications. Must work at 1280px, 768px, 390px widths. Fullscreen button in top bar.
- Real states: loading skeletons, empty states that explain what is off and how to enable it, errors inline. Never display fake/simulated sensor values or fake assistant replies.
- Buttons must do real actions backed by the API. Destructive/emergency actions need clear labels and confirmation where appropriate.
- Camera off state must clearly show camera inactive (no fake feed or placeholder image).
- Motion/camera overlays use actual backend boxes and gesture list. Clearly label when camera is live and visible.
- Accessibility: visible focus states, aria labels on icon buttons, sufficient contrast, `prefers-reduced-motion` support.
