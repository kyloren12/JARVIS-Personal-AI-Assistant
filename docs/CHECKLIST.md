# JARVIS Development Checklist

This checklist compares the original specification in [SPEC.md](SPEC.md) with the current code. Status words:

- **Verified** — implemented and tested in this Linux VM (automated tests, direct API calls, or browser checks).
- **Code only** — implemented; needs hardware, Windows, or an external service that was not available for testing here.
- **Partial** — useful real subset works; missing parts are listed.
- **Not implemented** — no code yet.

## 1. Overall vision

| Item | Status | Notes |
| --- | --- | --- |
| See surroundings through a webcam | Verified (browser mode on synthetic frames) / Code only (hardware) | Browser frames and backend capture both use the same real motion + YOLO pipeline. No physical camera in this VM. |
| Hear spoken commands | Partial / Code only | Browser Web Speech recognition, push-to-talk, wake word. Optional faster-whisper backend endpoint. No microphone or real voice input tested. |
| Speak with text-to-speech | Verified (handled failure) / Code only (real voices) | Browser speechSynthesis with voice/rate/volume/interrupt. Windows SAPI optional. Headless browser had no voices. |
| Detect and track movement in real time | Verified | Synthetic frames: motion boxes, direction (`right`), speed, tracks, stop. Backend loop code only. |
| Recognize objects and people | Verified with real model | YOLOv8n ONNX detected people + bus on a real photo; pipeline tested with synthetic frames. |
| Recognize gestures | Partial / Code only | MediaPipe hand landmarks + four gesture classifiers + pose/head movement; classifier geometry unit tested. MediaPipe runtime unavailable in VM. |
| Understand the computer screen when enabled | Not implemented | No screen capture or screen analysis. |
| Control Windows applications and tasks | Partial / Code only | Allowlisted open/close, URLs, files, documents, notes, scripts, typing. Windows launch/close/type not tested; calculator missing on Linux. |
| Search information and analyze it | Verified (search results) / Partial (AI analysis) | Live Bing results worked. Summaries need a valid AI provider and were not tested. |
| Remember information and conversations | Verified | SQLite conversations, memories, notes store/search/edit/delete and recall via chat. |
| Multi-step tasks within permissions | Verified | Planner, workflow create/run, pause for approval, approve/reject, resume, history, emergency stop. |
| Futuristic JARVIS interface | Verified (browser) | All seven pages load and interact in cloud Chromium. |
| Connect to an Android companion app later | Partial | Secure REST/WebSocket companion API + pairing verified. No Android app. |

## 2. Platform and architecture

| Item | Status | Notes |
| --- | --- | --- |
| Python backend | Verified | FastAPI, uvicorn, modular services under `backend/app`. |
| Desktop shell | Code only | `desktop/jarvis_desktop.py` with pywebview; browser fallback. Not run here (no GUI/pywebview). |
| FastAPI local service | Verified | REST + static dashboard hosting. |
| WebSocket real-time updates | Verified | hello, ping/pong, notification, event, resources frames checked; frontend shows LINKED. |
| Windows integration | Code only | Power broadcast listener, SAPI, startup Run key, OS idle, Windows app paths. Not testable on Linux. |
| React + TypeScript dashboard | Verified | Vite dev server + build; React 19, TypeScript. |
| SQLite local storage | Verified | WAL, tables for conversations, memory, notes, tasks, approvals, etc. |
| Local file storage | Verified | Settings in SQLite, optional snapshots in `data/snapshots`, TTS WAVs in `data/tts`. |
| No mandatory cloud/account/subscription | Verified | Works with no keys; general questions return a clear local fallback message. |
| Modular architecture | Verified | Vision, audio, AI, automation, memory, devices, system, API are separate modules (about 9.4k lines backend). |

## 3. AI intelligence system

| Item | Status | Notes |
| --- | --- | --- |
| Gemini adapter + configurable key/model | Verified (bad-key path) / Code only (valid reply) | Real Gemini API rejected a fake key; encrypted storage confirmed. No valid key available. |
| Groq adapter + configurable key/model | Code only | Real HTTP adapter and model verification; not called with a valid key. |
| Ollama integration + model choice | Code only | Real HTTP adapter; no Ollama server installed here. Unreachable status shown clearly. |
| Local-first routing | Verified | Time, date, math, memory, reminders, notes, vision, search, files, apps served locally. General question returns `ai_unavailable` without calling a provider. |
| Provider manager: selection, usage, rate limits, retries, timeouts, fallback | Partial | Implemented in `services/ai/manager.py`; usage table and UI exist. Retry/fallback success paths not tested with live providers. |
| Keys never exposed to frontend | Verified | Encryption, masking, API response and DB checks passed. |
| Verify models; no silent substitution | Verified (invalid-key rejection) / Code only (valid lists) | Provider models endpoint called; UI shows error. Selection constrained to verified lists. |
| Optional disabling of providers | Verified via settings merge/UI | Each provider has an enable toggle. |

## 4. Computer vision

| Item | Status | Notes |
| --- | --- | --- |
| Select webcam | Verified (browser list error path) / Code only | Backend device index and browser device picker. No camera hardware here. |
| Enable/disable camera monitoring | Verified | Start/stop endpoints and UI; camera-off chat reply verified. |
| Live camera feed | Code only | MJPEG backend stream and browser video preview. No camera here. |
| Adjust resolution and frame rate | Verified (settings/merge and pipeline) | 160–3840 width, 120–2160 height, 1–30 fps; browser frames capped at 640 px wide and 5 fps. |
| On-demand vs continuous | Code only (backend) | On-demand backend capture waits for a stream/viewer or fresh-frame request. |
| Motion sensitivity | Verified | Settings and motion tests. |
| Real movement detection (OpenCV) | Verified | Frame differencing, minimum area, background update. |
| Track moving objects | Verified | Track IDs, age, positions; 2 tracks on synthetic motion. |
| Direction and speed estimates | Verified | `right`, speed about 200–260 px/s on synthetic frames (speed depends on frame timing). |
| Person enters/leaves | Verified (event logic on synthetic pipeline, no person) / Code only | Event generation when YOLO `person` appears/disappears. |
| Prolonged inactivity | Verified (fields) / Code only (long-run alert) | Inactivity seconds in status; alert after threshold. Not waited out in tests. |
| Detection zones | Code only | Zone rectangles, zone hit reporting, UI editor. Not exercised in tests. |
| Ignore small/lighting changes | Partial | Minimum area + sensitivity + background adaptation; no dedicated lighting-change classifier. |
| YOLO / OpenCV / ONNX Runtime objects | Verified | Real ONNX model inference; 80 COCO classes. |
| Answer camera questions | Verified | "What is moving?" answered from live analysis; camera-off answer; snapshot gate. Person/object answers checked earlier via API on bus photo. |
| No individual identification | Verified | No identity claim; prompt/answers never name people. |
| Hand landmarks + finger tracking | Code only | MediaPipe task with bundled model. MediaPipe failed to load in VM (missing `libEGL.so.1`). |
| Gesture recognition | Partial | Geometry classifier for open palm, thumbs up, fist, pointing is unit tested; live MediaPipe inference untested. |
| Gesture-based commands | Partial / Code only | Built-in gesture actions (`pause_listening`, `stop_interaction`, `identify_object`, `confirm_action` notice) and custom chat commands in frontend; untested live without MediaPipe. `confirm_action` never approves sensitive actions. |
| Basic pose + head movement | Code only | MediaPipe pose landmarker, nose tracking. Untested here. |
| Environmental event system | Verified | Events for motion, motion stopped, object, person entered/left, camera start/stop/error, system events. |

## 5. Voice interaction

| Item | Status | Notes |
| --- | --- | --- |
| Local speech recognition | Code only | Browser Web Speech (often cloud-backed by browser) and optional faster-whisper local endpoint. Whisper not installed. |
| Configurable microphone and sensitivity | Partial | Browser device selection and language/engine/volume/rate settings; no dedicated sensitivity control. |
| Push-to-talk | Code only | Default mode in frontend. No microphone in VM. |
| Optional wake word, explicit enable | Code only | Off by default; browser continuous recognition runs only when enabled. |
| Background listening only when enabled | Verified by code/settings defaults | `wake_word_enabled: false` default; push-to-talk. Not measured live. |
| Text-to-speech with speed/volume/interruption | Partial / Code only | Browser speech + audio with stop controls; SAPI backend. Headless TTS unavailable. |
| Spoken notifications | Code only | Off by default; notification service publishes `speak` frames when enabled. |
| Natural example dialogue | Partial | Local replies are clear and cooldown-bounded; complex natural conversation needs an AI provider. |

## 6. Computer control and automation

| Item | Status | Notes |
| --- | --- | --- |
| Open/close applications | Partial / Code only | Real allowlisted Windows/macOS/Linux app lists + custom apps; close via process termination. Windows targets not tested. |
| Search files / recent project | Verified | Allowed-root search and most-recent-project tested on real temp projects. |
| Read documents | Verified | Text, code, PDF, DOCX readers; path guard; excerpt tested. |
| Organize files (move/rename) | Not implemented | Only single-file delete is available. |
| Open websites | Code only on desktop | URL validation tested; launching default browser on Linux desktop not available. |
| Navigate/interact with websites (Playwright) | Not implemented | Only open URL. |
| Type text | Code only | Optional PyAutoGUI tool, approval required. Not installed in VM. |
| Manage windows | Partial | Close app processes only; no move/resize/minimize/graceful close. |
| System information | Verified | CPU, memory, disk, battery, uptime, process details through API/UI. |
| Launch scripts | Verified with policy / Code only on Windows | Approval + allowed folder + extension + timeout. Windows `.ps1`/`.bat` untested. |
| Multi-step workflows | Verified | Create, run, wait, notes, approval resume, history. |
| Planner example (recent project + VS Code) | Partial | Planner tested with synthetic projects; VS Code not installed. |
| Permission system + defaults | Verified | Automatic/confirm/blocked, blocked categories, preflight path checks, history. |
| Sensitive categories: messages, email, purchases, uploads, installs, security, deploy, credentials | Policy only | No execution tools; `access_credentials` blocked by default. |
| Confirmation dialogs + activity history | Verified | Approval prompt/inbox, history table, task list. |
| Action cancellation + emergency stop | Verified | Reject and emergency stop cancel tasks and pending approvals; clear stop works. |
| AI/web cannot bypass permissions | Verified by design | No tool creation or shell passthrough from chat content; fixed allowlist and policy checked before every step. |

## 7. Personal memory

| Item | Status | Notes |
| --- | --- | --- |
| Conversations history | Verified | Stored, listed, opened, renamed, deleted. |
| User preferences / facts | Verified | "Remember that..." and recall via chat; add/edit/delete in Memory page. |
| Notes | Verified | Chat and page create/list/edit/delete. |
| Ongoing projects | Partial | Project memory kind exists; recent project comes from allowed folders. No automatic project tracking. |
| Frequently used apps | Partial | Task/action history records app launches; no learned frequency ranking yet. |
| Completed tasks | Verified | Task list and action history retained per retention days. |
| Searchable memory + edit/delete | Verified | SQLite FTS-style token search and kind filter; UI checks passed for add; edit/delete API paths tested in code. |
| Memory summaries / optional automatic extraction | Code only | Local rule extractor + AI extractor; off by default; earlier API call returned graceful local fallback with no provider. |
| Disable memory | Verified by settings/logic | `privacy.memory_enabled` blocks saves and recalls. |
| Private data stays local unless sent explicitly | Verified | Only explicit cloud prompts/searches send content; scene upload opt-in. |

## 8. Futuristic interface

| Item | Status | Notes |
| --- | --- | --- |
| Dark charcoal/cyan/silver HUD visual language | Verified (screenshots) | Radial rings, glow, mono labels, technical panels. |
| Animated central assistant + waveform | Verified in browser | AssistantCore states; reduced-motion setting disables animations. |
| Main dashboard: 10 specified panels | Verified | Central visual, voice, conversation, camera, motion, system, tasks, AI providers, events, notifications. |
| Environment page | Verified | Camera controls, motion, objects/gestures, settings, zones, event log. |
| Computer page | Verified | OS specs, live telemetry, running processes, allowlisted apps, tools. |
| Memory page | Verified | Conversations, memories, notes, search, add modal. |
| AI Settings page | Verified | Routing, provider cards, key save/clear, model lists, test, usage. |
| Automation page | Verified | Approvals, tasks, workflows (create/run), permission matrix, custom apps, reminders, history. |
| Settings page | Verified | Identity, appearance, voice/audio, notifications, privacy, startup, resources, remote/devices. |
| Responsive + fullscreen | Verified (desktop viewport) / Code only (mobile) | CSS breakpoints and fullscreen toggle exist; only desktop viewport inspected. |
| No fake/simulated data | Verified | Empty states are honest; camera-off replies say camera is off; no placeholder detections. |

## 9. Resource management

| Item | Status | Notes |
| --- | --- | --- |
| Configurable CPU soft limit | Verified (settings + backend path) / Code only (measurement) | Backend vision skips heavy work when process CPU exceeds limit. |
| Adjustable camera FPS/resolution | Verified | Settings validation and loop. |
| Pause vision when idle | Code only | Idle policy pauses/resumes; system monitor loop running. Not timed in test. |
| Pause background processing / low-power mode | Verified (setting) / Code only | 4 s telemetry interval, 2 fps cap, half heavy frames. |
| Avoid unnecessary polling | Verified | WebSocket push; polling only when WS disconnected. No cloud calls for local intents. |
| Asynchronous processing | Verified | FastAPI async routes, `asyncio.to_thread` for blocking work, capture loop thread. |
| GPU acceleration when available | Not implemented | ONNX Runtime CPU provider; Ollama GPU is up to Ollama. |
| Disable individual modules | Partial | AI providers, object detection, hand detection, wake word, voice, camera can be disabled. Not every module has a switch. |
| Monitor CPU/memory | Verified | psutil samples every 2 s; UI charts and tables. |
| Respect Windows sleep/lid | Code only | No sleep prevention; suspend/resume listener and gap detection. Untested on Windows. |
| Restore services after wake | Code only | Vision resume after suspend. |
| Low-resource background mode | Partial | Low-power mode; no separate background/tray mode. |

## 10. Notifications and proactive behavior

| Item | Status | Notes |
| --- | --- | --- |
| Motion / person notifications | Verified by code / optional off by default | `notifications.motion` gates them; events always recorded. |
| Task completion notifications | Verified | Notification created by workflow run test; UI showed it. |
| Reminders | Verified | Chat-created reminder fired within 2–3 s and appeared as notification. |
| Errors / camera unavailable events | Verified | Camera start failure event/503 and UI toast. |
| Spoken notifications | Code only | Off by default; WS `speak` frame. |
| Configurable categories and quiet hours | Verified (code + settings UI) | Quiet hours tests not explicit; logic reviewed. Categories: motion, tasks, system. |
| Not annoying by default | Verified | Motion notifications off, spoken off, 20 s motion cooldown, 30 s object event cooldown. |

## 11. Security and privacy

| Item | Status | Notes |
| --- | --- | --- |
| Local-first processing | Verified | Local router; no provider calls for local intents. |
| Encrypted sensitive config / secure key storage | Verified | Fernet vault; DB ciphertext; masked UI; `.secret.key` permissions. |
| No hardcoded API keys | Verified | No keys in source; fake key used only in temporary tests and removed. |
| No public exposure of control endpoints | Verified | Loopback bind default; remote disabled by default; CORS restricted. |
| Auth for remote access | Verified | 403/401/200/WS checks with paired bearer token. |
| Explicit camera/mic permissions | Verified (code/UI) | Camera only starts on click; mic only on click or explicit wake word. |
| Visible monitoring indicators | Verified | CAM OFF/CAM LIVE chip, LIVE overlay, status text. |
| User-controlled retention | Verified | Retention setting and periodic prune; snapshots opt-in. |
| No automatic upload of camera footage | Verified | Only optional cloud scene analysis with explicit setting; local frames stay local. |
| No hidden recording | Verified | Snapshots disabled until enabled; no background recording. |
| No unrestricted AI shell | Verified | Fixed allowlist; script tool requires allowed folder + approval. |

## 12. Future Android integration

| Item | Status | Notes |
| --- | --- | --- |
| Talk remotely, send commands, receive notifications, view status | Verified at API level | REST + WebSocket with remote access and bearer token tested from a non-loopback address. |
| Approve/reject actions | Verified at API level | Approval endpoints reachable with remote token. |
| View selected camera events | Verified at API level | `/api/vision/events`, `/api/vision/status`. Live stream needs pairing and network reachability. |
| Access approved memories | Verified at API level | Memory endpoints include search/list. |
| Trigger computer automation | Verified at API level | Chat/workflow endpoints; permissions still apply. |
| Device pairing + token hashing | Verified | One-time code, wrong-code 400, replay 400, token hash stored, revoke invalidates. |
| Android application | Not implemented | Out of scope for this release; API is ready. |

## 13. Development phases

| Phase | Status | Summary |
| --- | --- | --- |
| 1 Foundation | Verified (VM) / Code only (desktop/Windows) | Structure, backend, dashboard, communication, settings, SQLite done. Desktop shell code added, untested. |
| 2 AI | Partial | Provider manager, routing, conversation history done; valid cloud provider replies untested. |
| 3 Voice | Partial | Browser STT/TTS + wake word + push-to-talk code, Whisper/SAPI backends; hardware/voice untested. |
| 4 Vision | Partial | Motion, YOLO, events verified; real camera, zones, MediaPipe untested. |
| 5 Automation | Partial | Planner, allowlisted tools, permission engine, multi-step tasks done. Browser automation, file move, Windows typing untested/missing. |
| 6 Memory and autonomy | Verified | Persistent memory, notes, reminders, tasks, notifications, history. |
| 7 Optimization | Partial | Low-power/idle/CPU soft limit/sleep code; not measured on Windows hardware. |
| 8 Polish | Partial | UI, docs, tests, launchers, packaging spec done. Windows bundle not built/tested. |

## 14. Important rules check

1. Real working features, no dead buttons — mostly met; Windows-only actions are code only. Policy-only permission categories are clearly marked in the UI as having no tool yet.
2. No fake camera feeds or simulated AI responses — met.
3. No placeholder sensor data — met; empty states and capability reasons are explicit.
4. Not one giant file — met (modular services; `assistant.py` and `vision/service.py` are the largest at ~1.1k and ~1.06k lines).
5. Separate vision, audio, AI, automation, memory, interface — met.
6. Handle errors without crashing — met in API tests and UI error paths.
7. Independently testable modules — met; 15 pytest tests cover core services.
8. Keys not exposed to browser — met.
9. Clear installation instructions — met in README.
10. Usable without paid AI API — verified.
11. Disable individual AI providers — met.
12. Local functionality offline — verified for local router; web search and cloud AI naturally need network.
13. Sensible defaults — met (remote off, snapshots off, notifications restrained, local routing).
14. Security not sacrificed for convenience — met (approval, preflight path guard, encrypted keys, remote auth).

## 15. Definition of completion

| Goal | Status |
| --- | --- |
| Speak to JARVIS and receive spoken responses | Code only — needs real browser/mic/Windows voice check |
| Use Gemini, Groq, and local models | Code only with real providers — adapters exist; no valid keys/Ollama here |
| Decide which AI provider to use | Verified for local vs cloud fallback; provider preference paths code only |
| See through webcam when enabled | Pipeline verified on synthetic frames; hardware code only |
| Detect and track movement | Verified |
| Recognize supported objects | Verified with real YOLOv8 ONNX photo |
| Recognize configured hand gestures | Partial — classifier tested, MediaPipe runtime untested |
| Understand basic environmental events | Verified |
| Control Windows applications | Code only |
| Execute approved multi-step tasks | Verified on Linux-safe tools; Windows apps code only |
| Remember information locally | Verified |
| Notify about important events | Verified (reminders, tasks, events) |
| Low resource consumption when idle | Partial — implemented; not measured on Windows |
| Recover after sleep/restart | Partial — interrupted tasks recovered on startup; sleep/resume listener code only |

## Open items before a Windows release

1. Run `start_jarvis.bat` on Windows 10/11; test camera, microphone, SAPI voice, wake word, Edge WebView window.
2. Test `build_windows.bat` and launch `dist-windows\JARVIS\JARVIS.exe` on a clean Windows VM.
3. Install `requirements-hands.txt` and verify hand/pose/gesture detection with a real webcam.
4. Add valid Gemini and Groq keys (and/or Ollama) and verify real replies, fallback, usage counts, model selection, document summary, and cloud scene analysis.
5. Verify Windows app open/close, `type_text` with PyAutoGUI, PowerShell/batch scripts, custom apps, startup registry toggle, sleep/resume events, and idle pause.
6. Decide whether to add the missing advanced features: screen understanding, Playwright browser automation, file move/rename, and graceful window management.
7. Replace or license-review `yolov8n.onnx` (AGPL-3.0) before distributing closed-source binaries.
