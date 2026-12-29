# JARVIS — Personal AI Assistant

JARVIS is a Windows-first, local-first personal AI assistant. It has a Python/FastAPI backend, a React + TypeScript dashboard, local memory in SQLite, real computer vision, voice input and speech, permission-controlled automation, notifications, and a secure API for a future Android companion app.

JARVIS works without a cloud account. Local requests (time, math, reminders, memory, notes, camera questions, file search, allowlisted apps, web search) run on your computer. Gemini, Groq, and Ollama are optional and are used only when a task needs them.

![JARVIS dashboard](docs/screenshots/dashboard-desktop.png)

> The original product specification is kept in [docs/SPEC.md](docs/SPEC.md). The backend API contract is in [docs/API_CONTRACT.md](docs/API_CONTRACT.md). A requirement-by-requirement status list is in [docs/CHECKLIST.md](docs/CHECKLIST.md).

## Quick start on Windows

Requirements:

- Windows 10 or 11 with the Edge WebView2 Runtime (already present on current Windows).
- Python 3.12.
- Node.js 20.19+ or 22.12+ (needed on the first run of `start_jarvis.bat` to build the dashboard, and for the Windows bundle build).

Steps:

1. Install Python and Node.js.
2. In File Explorer, open the project folder.
3. Double-click **`start_jarvis.bat`**.

The launcher creates `.venv`, installs the core and desktop Python packages, builds the dashboard once, starts the local service at `http://127.0.0.1:8000`, and opens the JARVIS window. On later launches it starts directly. To use a normal browser tab instead, run:

```bat
.venv\Scripts\python.exe desktop\jarvis_desktop.py --browser
```

If `pywebview` is missing or the native window cannot start, the desktop launcher falls back to your default browser.

### Optional extras

| Extra | Install | What it adds |
| --- | --- | --- |
| Hand and pose tracking | `.venv\Scripts\python.exe -m pip install -r backend\requirements-hands.txt` | MediaPipe hand landmarks, four configurable gestures, basic pose and head-movement detection. Uses `backend/models/hand_landmarker.task` and `pose_landmarker_lite.task`. |
| Offline speech recognition | `.venv\Scripts\python.exe -m pip install -r backend\requirements-voice.txt` | Local Whisper transcription through faster-whisper. The selected model downloads on first use. Browser speech recognition stays the default. |
| Typing into other apps | `.venv\Scripts\python.exe -m pip install pyautogui` | Lets the approved `type_text` tool type into the active window. |
| Windows desktop bundle | Run `build_windows.bat` | Builds `dist-windows\JARVIS\JARVIS.exe` with PyInstaller. See [Windows desktop bundle](#windows-desktop-bundle). |

Core dependencies are listed in [backend/requirements.txt](backend/requirements.txt). `pypdf` is included for PDF reading. OpenCV is installed as `opencv-python-headless`; do not replace it with a GUI build in a server environment.

## Run from source (development)

Backend:

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate
# Linux/macOS: source .venv/bin/activate
python -m pip install -r backend/requirements.txt
python backend/run.py --host 127.0.0.1 --port 8000
```

Frontend (second terminal):

```bash
cd frontend
npm install
npm run dev
```

Open `http://localhost:3000`. Vite proxies `/api` and `/ws` to `http://127.0.0.1:8000`.

Production-style local run:

```bash
cd frontend && npm run build && cd ..
python backend/run.py
```

Then open `http://127.0.0.1:8000`. FastAPI serves the built dashboard, the API, and the WebSocket on the same origin. On Linux and macOS, `./start_jarvis.sh` creates the virtual environment if needed, builds a missing frontend, and opens JARVIS with the browser fallback unless `pywebview` is installed.

Run the backend tests:

```bash
python -m pip install -r backend/requirements-dev.txt
python -m pytest backend/tests -q
```

## How JARVIS handles requests

The router is local-first and deterministic before it considers an AI provider:

| Request | Handled by |
| --- | --- |
| Time, date, arithmetic, unit conversion, help, status | Local Python |
| Remember / recall / forget, notes | Local SQLite memory |
| Reminders | Local scheduler + notification service |
| Camera questions | Local OpenCV motion, YOLO ONNX, optional MediaPipe |
| Open/close allowlisted apps, websites, file search, recent project, read documents | Local automation tools with permission checks |
| Multi-step commands and workflows | Local planner + resumable executor; sensitive steps pause for approval |
| Web search | Direct Bing HTML results with DuckDuckGo Lite fallback; cloud AI only for an explicit summary |
| Complex questions, document summaries, optional scene detail | Gemini, then Groq, then Ollama according to settings |

AI details:

- **Google Gemini** default model: `gemini-3.5-flash-lite`. Setup: <https://aistudio.google.com/app/apikey>.
- **Groq** default model: `llama-3.3-70b-versatile`. Setup: <https://console.groq.com/keys>.
- **Ollama** default address: `http://127.0.0.1:11434`, default model: `llama3.2:3b`. Install: <https://ollama.com/download>.
- Keys can also come from `GEMINI_API_KEY`, `GROQ_API_KEY`, or `OLLAMA_API_KEY` environment variables. Keys entered in AI Core are encrypted at rest and never returned to the browser.
- JARVIS verifies that the configured model is in the provider's real model list. It does not silently switch models. If the configured model is unavailable, the provider shows an error and the AI Core page lets you fetch the list and pick another model.
- Routing modes: `auto` (local-first), `local_only`, and `prefer_provider`. Fallback is optional and is reported in the reply metadata (`fallback_from` and a notice).
- Retry, timeout, token/latency/error usage records, and per-provider enable switches are in `backend/app/services/ai/manager.py`. Usage appears in AI Core.

## Computer vision

- **Browser webcam** is the default source. The browser captures frames only after you press a camera button, sends them to the local backend, and shows a live camera indicator. No footage leaves your computer.
- **Backend camera** uses OpenCV on the local machine and serves an MJPEG stream to the dashboard. The camera starts only from an explicit action and stays visibly marked live.
- **Motion**: frame differencing with configurable sensitivity and minimum area, background adaptation, contour tracking, direction and speed estimates, prolonged inactivity, and named detection zones.
- **Objects**: `backend/models/yolov8n.onnx` through ONNX Runtime, with 80 COCO classes in `backend/models/coco.names`.
- **Hands and pose (optional)**: MediaPipe tasks for 21-point hand landmarks, gestures (`open_palm`, `thumbs_up`, `fist`, `pointing`), pose landmarks, and head movement. If MediaPipe cannot load, the UI shows the exact reason and the rest of vision keeps working.
- **Gesture commands**: configure a command per gesture in Environment. Supported built-ins are `pause_listening`, `stop_interaction`, `identify_object`, and `confirm_action` (which only points you to the approval prompt and never approves an action). Any other text is sent to JARVIS as a normal command, so the normal permission engine applies.
- **Camera questions**: "What is moving?", "Is someone in the room?", "What objects are on my desk?", "Where is the cup?", "What's happening in the room?", "What gesture do you see?". Answers come only from the latest real analysis state. JARVIS never claims to identify a person by name.
- **Cloud scene analysis** is off by default (`privacy.cloud_scene_analysis`). When enabled, a detailed scene request can send one current frame to your configured AI provider. Local vision answers never upload a frame.
- **Snapshots** are off by default. `privacy.save_snapshots` must be enabled before `Save snapshot` writes a JPEG to `data/snapshots/`. Retention cleanup removes old files.
- **Low power and idle**: low-power mode halves heavy vision work and caps backend capture at 2 fps. Idle time pauses backend vision and resumes it on activity. When the JARVIS process CPU is over the configured soft limit, heavy recognition is skipped for that frame. On-demand backend mode captures only while a stream is open or a question needs a fresh frame.

## Voice

- **Speech recognition**: browser Web Speech API by default. Local faster-whisper is supported through `POST /api/voice/transcribe` when `backend/requirements-voice.txt` is installed and the engine is set to Whisper.
- **Push-to-talk and wake word**: push-to-talk is the default. Wake word listening runs continuously in the browser only when you enable it in Settings.
- **Text-to-speech**: browser `speechSynthesis` by default, with voice, rate, and volume controls. Interrupting speech stops the current utterance or audio element. Windows SAPI is available as an optional system voice through PowerShell, with text passed in files rather than command-line interpolation.
- **Spoken notifications** are off by default. Quiet hours suppress push and speech except for reminders and security categories. Reminders and other notifications still appear in the drawer.
- Audio devices are selected and granted in the browser. The microphone is never opened without your click or an explicitly enabled wake word.

## Automation and permissions

JARVIS uses an allowlist of tools. AI output and web pages cannot add tools or bypass the permission layer.

| Tool | Default permission | Notes |
| --- | --- | --- |
| `open_application`, `open_website` | automatic | Only built-in or custom allowlisted apps; only `http`/`https` URLs. |
| `close_application` | confirm | Terminates processes matching an allowlisted app. |
| `search_files`, `recent_project`, `read_document` | automatic | Paths must be inside configured allowed folders. Supports text, code, PDF (pypdf), and DOCX. |
| `create_note`, `remember`, `system_info`, `list_running_apps`, `wait` | automatic | Local only. `remember` refuses passwords, API keys, and financial secrets. |
| `type_text` | confirm | Needs optional PyAutoGUI and explicit approval. |
| `run_script` | confirm | `.py`, `.ps1`, `.sh`, `.bat`, `.cmd` inside allowed folders; 60-second timeout. |
| `delete_file` | confirm | Single files inside allowed folders only; folders and allowed roots are refused. |
| Send messages, email, purchases, uploads, installs, security changes, deploy, irreversible operations | confirm / policy only | No tool is implemented yet. The policy is stored and enforced by the permission layer for future tools. `access_credentials` is blocked. |

- Permissions are configurable per category on the Automation page (`automatic`, `confirm`, `blocked`).
- Invalid or forbidden paths are checked before an approval prompt is shown.
- Sensitive steps pause as a task in `waiting_approval`. The approval can be approved or rejected from the prompt or the Automation page. Approving resumes the saved plan from the exact step.
- **Emergency stop** rejects all pending approvals, cancels queued/running/waiting tasks, logs the event, and blocks new automation until you clear it from the top bar.
- Background tasks that were interrupted by a crash or shutdown are closed safely on the next start.
- Custom apps are added by name and executable path in Automation. Arguments are passed as an argv list, never through a shell. Shell scripts exist only behind the approved `run_script` tool.

## Memory, privacy, and security

- **Storage**: SQLite in `data/jarvis.db` (WAL mode) holds conversations, messages, memories, notes, tasks, approvals, action history, workflows, events, notifications, AI usage, devices, and settings.
- **API key encryption**: keys are encrypted with Fernet. The local key file is `data/.secret.key` with owner-only permissions where supported. The database and API responses never contain the plaintext key; the UI shows only a masked hint such as `••••7890`. Keys from environment variables are read at runtime and never stored.
- **Network exposure**: the backend binds `127.0.0.1` by default. CORS allows only localhost origins. Remote access is off by default.
- **Remote access**: enable `remote.enabled` in Settings, start the backend with `--host 0.0.0.0`, and pair a device with a one-time six-digit code. Remote requests need `Authorization: Bearer <token>`; remote WebSocket clients pass `?token=`. Device tokens are stored as SHA-256 hashes. Only `/api/health` and `/api/devices/pair` are reachable without a token. Revoking a device invalidates its token immediately. Pairing codes expire after 5 minutes and lock after 12 wrong attempts.
- **Companion API**: everything the future Android app needs is in the same authenticated API: status/bootstrap, chat and commands, notifications, approvals, task status, selected camera events, and memories. See [docs/API_CONTRACT.md](docs/API_CONTRACT.md). No Android app is included in this release.
- **Privacy controls**: memory can be disabled; automatic extraction is off by default; snapshots are off by default; retention days control cleanup of events, read notifications, action history, usage records, and snapshots; cloud scene analysis is off by default.
- **No hidden execution**: there is no unrestricted shell tool. The only script runner uses allowed folders and requires approval by default.

## Resource management and Windows integration

- CPU, memory, disk, battery, JARVIS process usage, uptime, and host details come from `psutil` and refresh every 2 seconds (4 seconds in low-power mode) over WebSocket. There is no busy polling in the UI.
- On-demand camera mode avoids capture when nobody is watching.
- Windows-specific paths in the backend:
  - **Sleep and resume**: a hidden top-level window listens for `WM_POWERBROADCAST`. Suspend pauses vision; resume restores it and logs an event. A wall-clock/monotonic gap check also detects resume if the listener is unavailable. JARVIS never calls `SetThreadExecutionState`, so it does not keep Windows or the display awake.
  - **Idle detection**: `GetLastInputInfo` returns real OS idle time. Other platforms fall back to last API activity.
  - **Launch at sign-in**: creates or removes `HKCU\Software\Microsoft\Windows\CurrentVersion\Run\JARVIS`.
  - **Start minimized / full screen default**: read by the desktop shell when it opens the window.
  - **System TTS**: uses PowerShell `System.Speech` to write a WAV in `data/tts/`, served by `/api/voice/audio/<file>.wav`.

## Windows desktop bundle

```bat
build_windows.bat
```

This installs build dependencies, builds the frontend, and runs PyInstaller with [packaging/jarvis.spec](packaging/jarvis.spec). Output: `dist-windows\JARVIS\JARVIS.exe` plus the `_internal` folder. Keep the whole `JARVIS` folder together. The packaged app reads assets from `_internal` and writes `data\` next to `JARVIS.exe`.

The desktop shell is [desktop/jarvis_desktop.py](desktop/jarvis_desktop.py). It starts uvicorn in a background thread, waits for `/api/health`, and opens a pywebview window. If a JARVIS backend is already running on the port, it reuses it. It uses the preinstalled Edge WebView2 runtime on Windows.

## Project layout

```text
backend/
  run.py                     CLI entry point for uvicorn
  requirements*.txt          Core, voice, hands, desktop, dev, and build extras
  models/                    yolov8n.onnx, coco.names, MediaPipe task models
  app/
    main.py                  FastAPI app, auth middleware, WebSocket, SPA hosting
    api.py                   REST routes
    context.py               Service composition root
    config.py                Paths (source and frozen builds)
    database.py              SQLite schema and helpers
    security.py              Fernet vault, token hashing, masking
    events.py                WebSocket hub
    settings_defaults.py     Defaults, merge, validation, numeric limits
    services/
      assistant.py           Local-first router and chat orchestration
      ai/                    Gemini, Groq, Ollama adapters and provider manager
      vision/                Camera service, motion, YOLO detector, MediaPipe hands/pose
      automation/            Planner, allowlisted tools, executor, permission map
      memory_service.py      Conversations, memories, notes, search, extraction
      reminder_service.py    Persistent reminder scheduler
      notification_service.py Events, notifications, quiet hours, retention
      search_service.py      Bing results with DuckDuckGo Lite fallback
      voice_service.py       Whisper transcription and Windows SAPI speech
      system_monitor.py      Resources, idle policy, sleep/resume listener
      devices.py             Pairing and device tokens
      startup.py             Windows Run key registration
  tests/                     pytest suite (15 tests)
desktop/jarvis_desktop.py    pywebview shell with browser fallback
frontend/                    React 19 + TypeScript + Vite dashboard
  src/pages/                 Dashboard, Environment, Computer, Memory, AI Core, Automation, Settings
  src/context/AppContext.tsx State, WebSocket, voice, camera engine, approvals
  src/components/            Layout, AssistantCore, Camera, UI primitives
docs/                        Original spec, API contract, checklist, screenshots
packaging/jarvis.spec        PyInstaller spec
start_jarvis.bat / .sh       Launchers
build_windows.bat            Windows bundle build
```

## Verification status

Checked in this Linux development VM:

- Backend pytest suite: **15 passed** (`test_core_flows.py`, `test_security_settings.py`, `test_devices_vision.py`). It covers health/bootstrap, local chat, math, memory, reminders firing, search results with no AI provider, approval reject and approve flows, emergency stop, delete-file path preflight, workflow run, device pairing, API key encryption/masking, settings validation, synthetic-frame motion pipeline, browser-mode implicit start, snapshot privacy gate, and gesture geometry.
- Real YOLOv8 ONNX inference was run on a downloaded street photo and detected people and a bus with confidences around 0.82–0.88. The test photo is not included in the repository.
- Motion on synthetic frames reported correct direction (`right`) and positive speed; an identical frame reported no motion.
- Real web search returned live Bing results for test queries.
- HTTP API flows: conversations, memories, notes, reminders, workflows, approvals, emergency stop, settings, pairing, and WebSocket hello/ping/notification frames.
- Remote access was tested against a second bound instance: 403 when disabled, 401 without or with a bad token, 200 for REST and WebSocket with a valid paired token, pairing start refused from a non-local address without a token, then remote access disabled again.
- API key flow: saving a fake Gemini key encrypted it in SQLite, returned only a masked hint, and never exposed the plaintext; Google rejected the fake key, which confirms real provider verification runs. Clearing the key removed it.
- Dashboard checked in the cloud Chromium browser: Dashboard, Environment, Computer, Memory, AI Core, Automation, and Settings load without console errors, WebSocket shows LINKED, chat replies appear, a memory can be added, a workflow can be created and run (calculator launch fails cleanly on Linux because no calculator is installed), the pairing code appears, an API key can be saved and removed with confirmation, and settings save. Browser camera start without a camera shows a clear error and returns to camera-off.
- Backend camera start without hardware returns 503 with a clear message. MediaPipe initialization reports the missing `libEGL.so.1` reason in this VM. Saved snapshots are blocked until enabled, then a real JPEG is returned.
- `npm run build` (TypeScript check + Vite production build) passes for the frontend.
- Python syntax check passes for `desktop/jarvis_desktop.py`.

Not verified in this VM — check these on your Windows machine:

- Native pywebview desktop window, `start_jarvis.bat`, `start_jarvis.sh`, and the PyInstaller bundle (`build_windows.bat`). No Windows or desktop session is available here. The bundle build is untested.
- MediaPipe hand landmarks, gestures, pose, and head movement. MediaPipe cannot initialize here (`libEGL.so.1` is missing), so only gesture-classification geometry is unit tested.
- Real webcam capture, the MJPEG backend stream, and a real browser webcam session. This VM has no camera.
- Windows SAPI speech, faster-whisper transcription, browser microphone input, wake word, and spoken replies in a real browser with voices. The cloud headless browser had no microphone or speech voices; TTS failed with a handled error toast.
- Valid Gemini, Groq, or Ollama replies, AI document summaries, AI web summaries, and cloud scene analysis. No keys and no Ollama server were available here. Only missing-provider and rejected-key paths were tested.
- Windows app launch/close, closing real apps, typing through PyAutoGUI, PowerShell/batch script execution, and custom apps on Windows.
- Windows sleep/resume events, OS idle detection, launch-at-startup registry changes, and Windows notifications outside the dashboard.
- DuckDuckGo Lite fallback path under a live network request. Bing worked; the fallback was not exercised live.

## Known limits and not implemented

- **Screen understanding** is not implemented. JARVIS does not capture or analyze the computer screen.
- **Browser automation** is limited to opening `http`/`https` URLs in the default browser. Playwright-style clicking, typing, and navigation inside websites are not implemented.
- **File organizing and window management** are not implemented. File tools cover search, read, recent project, and single-file delete. `close_application` ends matching processes rather than sending a graceful window close.
- **Email, messaging, purchases, uploads, installs, security changes, and deployments** have permission categories but no tools. Those actions cannot be performed.
- **Android app** is not built. The companion REST/WebSocket API and pairing are ready for one.
- **Individual recognition** is not supported. JARVIS never names a person from a camera frame.
- **Emotion or detailed scene descriptions** come only from an optional cloud model when `privacy.cloud_scene_analysis` is enabled; local vision does not infer emotions or private attributes.
- **Ollama GPU acceleration** is controlled by Ollama itself. ONNX Runtime uses its default CPU provider here; JARVIS does not bundle CUDA or DirectML.
- YOLO object classes are the 80 COCO classes. Small or unusual objects may be missed.

## Model credits and licenses

- `backend/models/yolov8n.onnx` and `coco.names`: YOLOv8n exported to ONNX, downloaded from the Hugging Face repository `unileon-robotics/YOLO8-ONNX`. YOLOv8 is by Ultralytics and its model weights are under AGPL-3.0. Review that license before redistributing a closed-source build, or replace this file with a model under a license that suits your distribution.
- `hand_landmarker.task` and `pose_landmarker_lite.task`: MediaPipe Tasks models from the MediaPipe model gallery. See the MediaPipe model cards for their license terms.
- Python and JavaScript dependencies keep their own licenses in `.venv` and `frontend/node_modules`.

## Troubleshooting

- **Port 8000 is busy**: stop the other program, or run `python backend/run.py --port 8001` and `python desktop/jarvis_desktop.py --port 8001`. With Vite, update the proxy port in `frontend/vite.config.ts`.
- **"Frontend build not found" on port 8000**: run `cd frontend && npm run build`, or use the Vite dev server at `http://localhost:3000`.
- **Browser camera does not open**: browsers require `localhost`, `127.0.0.1`, or HTTPS for camera and microphone access. Allow camera permission in the browser. The cloud preview URL may not have camera access on your device.
- **Backend camera not found**: close other apps that use the camera, or use Browser webcam. On Windows, check Settings → Privacy → Camera.
- **MediaPipe error**: run `.venv\Scripts\python.exe -m pip install -r backend\requirements-hands.txt`. On Linux, MediaPipe also needs graphics libraries such as `libegl1` and `libgl1`. The rest of JARVIS works without it.
- **AI provider unavailable**: add a valid key in AI Core or start Ollama. Use `Refresh all model lists` and pick a model your account can use. JARVIS will not silently substitute another model.
- **Gemini model not listed**: Google accounts differ in available models. Pick an available model in AI Core. JARVIS reports a fallback in the reply notice when another provider answers instead.
- **Whisper or SAPI missing**: browser voice is the default. Install `requirements-voice.txt` for Whisper; SAPI needs Windows PowerShell and a desktop audio session.
- **Speech bubble/toast in a headless browser**: headless browsers often have no speech voices. Use a normal desktop browser for spoken replies.

## Documentation

- [docs/API_CONTRACT.md](docs/API_CONTRACT.md) — REST endpoints, WebSocket frames, payloads, remote auth.
- [docs/CHECKLIST.md](docs/CHECKLIST.md) — spec requirement checklist with verified/unverified status.
- [docs/SPEC.md](docs/SPEC.md) — original product specification.

## Screenshots

| Vision console | AI Core |
| --- | --- |
| ![Environment page](docs/screenshots/environment.png) | ![AI Core page](docs/screenshots/ai.png) |

| Automation | Memory |
| --- | --- |
| ![Automation page](docs/screenshots/automation.png) | ![Memory page](docs/screenshots/memory-added.png) |
