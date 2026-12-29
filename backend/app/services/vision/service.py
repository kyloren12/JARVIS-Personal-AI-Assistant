"""Camera session manager, frame analysis pipeline, overlays, and natural-language answers."""

from __future__ import annotations

import asyncio
import copy
import glob
import logging
import platform
import threading
import time
from collections import deque
from datetime import datetime
from pathlib import Path
from typing import Any, Callable

from ...utils import clean_text, now_iso
from .detector import ObjectDetector
from .hands import GESTURE_LABELS, HandTracker, empty_hands
from .motion import MotionDetector, empty_motion

try:  # OpenCV is optional only so the rest of the app can boot with a clear message.
    import cv2
    import numpy as np

    HAS_CV2 = True
except Exception as _cv_exc:  # noqa: BLE001
    cv2 = None  # type: ignore[assignment]
    np = None  # type: ignore[assignment]
    HAS_CV2 = False
    _CV_ERROR = str(_cv_exc)
else:
    _CV_ERROR = None

logger = logging.getLogger("jarvis.vision")

PROLONGED_INACTIVITY_SECONDS = 300.0
MOTION_STOP_DELAY = 2.0


class VisionError(RuntimeError):
    def __init__(self, message: str, status_code: int = 400):
        super().__init__(message)
        self.status_code = status_code


def _linux_cameras() -> list[dict[str, Any]]:
    """List /dev/video* nodes without opening cameras (no LED flash)."""
    if platform.system() != "Linux":
        return []
    found: list[dict[str, Any]] = []
    try:
        for path in sorted(glob.glob("/dev/video*")):
            suffix = path.replace("/dev/video", "")
            if suffix.isdigit():
                idx = int(suffix)
                found.append({"index": idx, "name": f"Camera {idx}"})
    except OSError:
        pass
    return found


class VisionService:
    def __init__(
        self,
        settings_service: Any,
        notifications: Any,
        hub: Any,
        model_dir: Path,
        snapshot_dir: Path,
    ):
        self.settings = settings_service
        self.notifications = notifications
        self.hub = hub
        self.snapshot_dir = Path(snapshot_dir)
        self.resource_provider: Callable[[], dict[str, Any] | None] | None = None

        self.motion = MotionDetector()
        self.detector = ObjectDetector(model_dir)
        self.hands = HandTracker(model_dir)

        self._lock = threading.RLock()
        self._proc_lock = threading.Lock()
        self._state = self._blank_state()
        self._cameras: list[dict[str, Any]] = _linux_cameras()
        self._cap: Any = None
        self._open_config: tuple[int, int, int] | None = None
        self._thread: threading.Thread | None = None
        self._thread_stop: threading.Event | None = None
        self._generation = 0
        self._stream_clients = 0
        self._force_once = False
        self._frame_seq = 0
        self._latest_jpeg: bytes | None = None
        self._latest_raw: bytes | None = None
        self._latest_processed = 0.0
        self._fps_times: deque[float] = deque(maxlen=20)

        self._last_motion_ts = time.monotonic()
        self._inactivity_alerted = False
        self._motion_stopped_emitted = True
        self._last_event_times: dict[str, float] = {}
        self._last_motion_notification = 0.0
        self._last_gesture_sig = ""
        self._seen_object_times: dict[str, float] = {}
        self._last_error_event = 0.0
        if not HAS_CV2:
            self._state["last_error"] = f"OpenCV is not available: {_CV_ERROR}"

    # ------------------------------------------------------------------
    # State helpers
    # ------------------------------------------------------------------
    def _blank_state(self) -> dict[str, Any]:
        cfg = self.settings.get()["camera"] if getattr(self, "settings", None) else {}
        hand_status = self.hands.status() if getattr(self, "hands", None) else {}
        return {
            "running": False,
            "source": "none",
            "mode": cfg.get("mode", "on_demand"),
            "device_index": cfg.get("device_index", 0),
            "fps": 0.0,
            "width": 0,
            "height": 0,
            "paused": False,
            "pause_reason": None,
            "cameras": [],
            "last_error": None,
            "motion": empty_motion(),
            "objects": [],
            "hands": empty_hands(
                bool(hand_status.get("available")), hand_status.get("reason"),
                bool(hand_status.get("pose_available")), hand_status.get("pose_reason"),
            ),
            "person_present": False,
            "inactivity_seconds": 0,
            "frame_size": [0, 0],
            "updated_at": None,
        }

    def status(self) -> dict[str, Any]:
        with self._lock:
            state = copy.deepcopy(self._state)
            state["cameras"] = copy.deepcopy(self._cameras)
            if state["updated_at"] and state["running"]:
                try:
                    from ...utils import parse_iso

                    updated = parse_iso(state["updated_at"])
                    if updated:
                        state["inactivity_seconds"] = round(
                            max(0.0, (datetime.now(updated.tzinfo) - updated).total_seconds() + 0), 1
                        )
                except Exception:  # noqa: BLE001
                    pass
            # Prefer live inactivity derived from motion timestamps while running.
            if state["running"]:
                state["inactivity_seconds"] = round(max(0.0, time.monotonic() - self._last_motion_ts), 1)
            cfg = self.settings.get()["camera"]
            if not state["running"]:
                state["mode"] = cfg.get("mode", state["mode"])
                state["device_index"] = cfg.get("device_index", state["device_index"])
            hand_status = self.hands.status()
            state["hands"]["available"] = bool(hand_status.get("available"))
            state["hands"]["reason"] = hand_status.get("reason")
            state["hands"].setdefault("gestures", [])
            state["hands"].setdefault("count", 0)
            state["hands"]["pose"] = {
                **state["hands"].get("pose", {}),
                "available": bool(hand_status.get("pose_available")),
                "reason": hand_status.get("pose_reason"),
            }
            return state

    def capabilities(self) -> dict[str, Any]:
        return {
            "cv2": HAS_CV2,
            "devices": copy.deepcopy(self._cameras),
            "detector": self.detector.status(),
            "hands": {"available": self.hands.hand_available, "reason": self.hands.hand_reason},
        }

    def refresh_cameras(self) -> list[dict[str, Any]]:
        """Rescan devices. Linux reads /dev/video*; Windows probes indexes 0-3."""
        if platform.system() == "Linux":
            self._cameras = _linux_cameras()
        elif HAS_CV2:
            found = []
            for idx in range(4):
                cap = self._open_capture(idx)
                if cap is not None:
                    found.append({"index": idx, "name": f"Camera {idx}"})
                    cap.release()
            self._cameras = found
        return copy.deepcopy(self._cameras)

    def _register_camera(self, index: int) -> None:
        with self._lock:
            if not any(c["index"] == index for c in self._cameras):
                self._cameras.append({"index": index, "name": f"Camera {index}"})
                self._cameras.sort(key=lambda c: c["index"])

    def _publish_status(self) -> None:
        self.hub.publish("vision", self.status())

    def _record_event(self, event_type: str, message: str, level: str = "info", data: dict[str, Any] | None = None) -> None:
        try:
            self.notifications.record_event(event_type, message, level, data or {})
        except Exception:  # noqa: BLE001
            logger.exception("Failed to record vision event %s", event_type)

    # ------------------------------------------------------------------
    # Camera capture helpers
    # ------------------------------------------------------------------
    def _open_capture(self, index: int) -> Any:
        if not HAS_CV2:
            return None
        backends: list[int | None]
        if platform.system() == "Windows":
            backends = [getattr(cv2, "CAP_DSHOW", None), getattr(cv2, "CAP_MSMF", None), None]
        else:
            backends = [None]
        for backend in backends:
            try:
                cap = cv2.VideoCapture(index) if backend is None else cv2.VideoCapture(index, backend)
            except Exception:  # noqa: BLE001
                continue
            if cap is not None and cap.isOpened():
                return cap
            try:
                if cap is not None:
                    cap.release()
            except Exception:  # noqa: BLE001
                pass
        return None

    def _release_capture(self) -> None:
        cap = self._cap
        self._cap = None
        self._open_config = None
        if cap is not None:
            try:
                cap.release()
            except Exception:  # noqa: BLE001
                pass

    def _apply_capture_props(self, cap: Any, cfg: dict[str, Any]) -> None:
        if not HAS_CV2:
            return
        for prop, value in (
            (cv2.CAP_PROP_FRAME_WIDTH, float(cfg.get("width", 640))),
            (cv2.CAP_PROP_FRAME_HEIGHT, float(cfg.get("height", 480))),
            (cv2.CAP_PROP_FPS, float(cfg.get("fps", 8))),
            (cv2.CAP_PROP_BUFFERSIZE, 1),
        ):
            try:
                cap.set(prop, value)
            except Exception:  # noqa: BLE001
                pass

    def _ensure_capture(self, cfg: dict[str, Any], index: int) -> bool:
        desired = (int(index), int(cfg.get("width", 640)), int(cfg.get("height", 480)))
        if self._cap is not None and self._open_config == desired:
            return True
        self._release_capture()
        cap = self._open_capture(int(index))
        if cap is None:
            self._set_capture_error(
                f"Could not open camera {index}. Connect a webcam, close apps using it, or choose another device."
            )
            return False
        self._apply_capture_props(cap, cfg)
        self._cap = cap
        self._open_config = desired
        return True

    def _set_capture_error(self, message: str) -> None:
        with self._lock:
            self._state["last_error"] = message
            self._state["fps"] = 0.0
        self._publish_status()
        now = time.monotonic()
        if now - self._last_error_event > 20.0:
            self._last_error_event = now
            self._record_event("camera_error", message, "error")

    # ------------------------------------------------------------------
    # Start / stop / pause
    # ------------------------------------------------------------------
    def start_browser_session(self) -> dict[str, Any]:
        """Mark a browser-webcam session active so frames from the browser can be analyzed."""
        self._stop_backend_thread()
        self._reset_analysis(keep_error=False)
        with self._lock:
            self._state.update(
                {
                    "running": True,
                    "source": "browser",
                    "paused": False,
                    "pause_reason": None,
                    "last_error": None,
                    "updated_at": None,
                }
            )
        self._publish_status()
        self._record_event("camera_started", "Browser camera session started.", "info", {"source": "browser"})
        return self.status()

    def start_backend(self, device_index: int | None = None) -> dict[str, Any]:
        """Open a physical camera and start the capture thread. Raises VisionError on failure."""
        if not HAS_CV2:
            raise VisionError(f"OpenCV is not available: {_CV_ERROR}", 503)
        cfg = self.settings.get()["camera"]
        index = int(cfg.get("device_index", 0) if device_index is None else device_index)
        if index < 0 or index > 32:
            raise VisionError("Camera device index must be between 0 and 32.", 400)
        self._stop_backend_thread()
        self._reset_analysis(keep_error=False)
        cap = self._open_capture(index)
        if cap is None:
            message = (
                f"Could not open camera {index}. No camera was found, or another app is using it. "
                "Connect a webcam and try again, or use the browser webcam source."
            )
            with self._lock:
                self._state["last_error"] = message
            self._publish_status()
            raise VisionError(message, 503)
        self._apply_capture_props(cap, cfg)
        ok, first_frame = False, None
        for _ in range(3):
            ok, first_frame = cap.read()
            if ok and first_frame is not None:
                break
            time.sleep(0.12)
        if not ok or first_frame is None:
            try:
                cap.release()
            except Exception:  # noqa: BLE001
                pass
            message = (
                f"Camera {index} opened but returned no frames. It may be in use by another application "
                "or blocked by privacy settings."
            )
            with self._lock:
                self._state["last_error"] = message
            self._publish_status()
            raise VisionError(message, 503)

        self._register_camera(index)
        self._cap = cap
        self._open_config = (index, int(cfg.get("width", 640)), int(cfg.get("height", 480)))
        self._generation += 1
        generation = self._generation
        stop_event = threading.Event()
        self._thread_stop = stop_event
        with self._lock:
            self._state.update(
                {
                    "running": True,
                    "source": "backend",
                    "device_index": index,
                    "mode": cfg.get("mode", "on_demand"),
                    "paused": False,
                    "pause_reason": None,
                    "last_error": None,
                    "hands": self._hands_payload(),
                }
            )
        h, w = first_frame.shape[:2]
        with self._lock:
            self._state["width"] = w
            self._state["height"] = h
            self._state["frame_size"] = [w, h]
        try:
            self._process_frame(first_frame, source="backend", allow_heavy=True)
        except Exception as exc:  # noqa: BLE001 - keep the camera usable even if analysis fails
            logger.exception("Initial frame analysis failed")
            with self._lock:
                self._state["last_error"] = f"Initial analysis failed: {exc}"
        thread = threading.Thread(
            target=self._capture_loop,
            args=(generation, stop_event),
            name="jarvis-vision",
            daemon=True,
        )
        self._thread = thread
        thread.start()
        self._record_event("camera_started", f"Camera {index} started.", "info", {"source": "backend", "device_index": index})
        self._publish_status()
        return self.status()

    def _hands_payload(self) -> dict[str, Any]:
        return empty_hands(
            self.hands.hand_available,
            self.hands.hand_reason,
            self.hands.pose_available,
            self.hands.pose_reason,
        )

    def _reset_analysis(self, keep_error: bool = False) -> None:
        with self._proc_lock:
            self.motion.reset()
            self.hands.reset()
        self._fps_times.clear()
        self._last_motion_ts = time.monotonic()
        self._inactivity_alerted = False
        self._motion_stopped_emitted = True
        self._last_gesture_sig = ""
        self._seen_object_times.clear()
        with self._lock:
            self._latest_jpeg = None
            self._latest_raw = None
            self._frame_seq = 0
            self._latest_processed = 0.0
            self._force_once = False
            previous_error = self._state.get("last_error") if keep_error else None
            cfg = self.settings.get()["camera"]
            self._state.update(
                {
                    "fps": 0.0,
                    "width": 0,
                    "height": 0,
                    "paused": False,
                    "pause_reason": None,
                    "last_error": previous_error,
                    "motion": empty_motion(),
                    "objects": [],
                    "hands": self._hands_payload(),
                    "person_present": False,
                    "inactivity_seconds": 0,
                    "frame_size": [0, 0],
                    "updated_at": None,
                    "mode": cfg.get("mode", "on_demand"),
                    "device_index": cfg.get("device_index", 0),
                }
            )

    def _stop_backend_thread(self) -> None:
        self._generation += 1
        if self._thread_stop is not None:
            self._thread_stop.set()
        thread = self._thread
        if thread is not None and thread.is_alive() and thread is not threading.current_thread():
            thread.join(timeout=2.0)
        self._thread = None
        self._thread_stop = None
        self._release_capture()

    def stop(self) -> dict[str, Any]:
        self._stop_backend_thread()
        self._reset_analysis(keep_error=False)
        with self._lock:
            self._state.update({"running": False, "source": "none", "paused": False, "pause_reason": None})
        self._record_event("camera_stopped", "Camera stopped.", "info", {})
        self._publish_status()
        return self.status()

    def pause(self, reason: str = "Paused") -> None:
        with self._lock:
            if not self._state["running"] or self._state["paused"]:
                return
            self._state["paused"] = True
            self._state["pause_reason"] = reason
            self._state["fps"] = 0.0
        self._publish_status()
        self._record_event("camera_paused", f"Camera paused: {reason}", "info", {"reason": reason})

    def resume(self, reason: str | None = None) -> None:
        with self._lock:
            if not self._state["running"] or not self._state["paused"]:
                return
            self._state["paused"] = False
            self._state["pause_reason"] = None
        self._publish_status()
        self._record_event("camera_resumed", "Camera monitoring resumed.", "info", {"reason": reason} if reason else {})

    def apply_settings(self) -> None:
        """Called after camera settings change. The loop picks up new values automatically."""
        with self._lock:
            if self._state["source"] != "backend":
                cfg = self.settings.get()["camera"]
                self._state["mode"] = cfg.get("mode", "on_demand")
                if not self._state["running"]:
                    self._state["device_index"] = cfg.get("device_index", 0)
        self._publish_status()

    def suspend(self) -> None:
        self.pause("Computer is suspended")

    def handle_resume(self) -> None:
        if self.status().get("paused") and "suspended" in (self.status().get("pause_reason") or "").lower():
            self.resume("Computer resumed from sleep")
        else:
            self.resume("Computer resumed")

    # ------------------------------------------------------------------
    # Capture loop (backend camera)
    # ------------------------------------------------------------------
    def _capture_loop(self, generation: int, stop_event: threading.Event) -> None:
        frame_counter = 0
        next_deadline = time.monotonic()
        while not stop_event.is_set() and generation == self._generation:
            try:
                full = self.settings.get()
                cfg = full["camera"]
                low_power = bool(full["resources"].get("low_power_mode"))
                cpu_limit = float(full["resources"].get("cpu_limit_percent", 60) or 60)
                with self._lock:
                    running = self._state["running"]
                    source = self._state["source"]
                    paused = self._state["paused"]
                    clients = self._stream_clients
                    force = self._force_once
                    index = int(self._state.get("device_index", cfg.get("device_index", 0)))
                if not running or source != "backend":
                    break
                if paused:
                    self._release_capture()
                    stop_event.wait(0.2)
                    next_deadline = time.monotonic()
                    continue
                on_demand_idle = cfg.get("mode", "on_demand") == "on_demand" and clients == 0 and not force
                if on_demand_idle:
                    # On-demand mode only captures while someone views the feed or asks a vision question.
                    self._release_capture()
                    stop_event.wait(0.08)
                    next_deadline = time.monotonic()
                    continue
                if not self._ensure_capture(cfg, index):
                    stop_event.wait(1.5)
                    next_deadline = time.monotonic()
                    continue
                cap = self._cap
                ok, frame = (cap.read() if cap is not None else (False, None))
                if not ok or frame is None:
                    self._set_capture_error(
                        f"Camera {index} stopped returning frames. Retrying; check the connection or close other camera apps."
                    )
                    self._release_capture()
                    stop_event.wait(1.0)
                    next_deadline = time.monotonic()
                    continue
                frame_counter += 1
                heavy = True
                if low_power and frame_counter % 2 != 0:
                    heavy = False
                resource = self.resource_provider() if callable(self.resource_provider) else None
                if resource and not force and float(resource.get("process_cpu_percent") or 0.0) > cpu_limit:
                    heavy = False
                if force:
                    with self._lock:
                        self._force_once = False
                self._process_frame(frame, source="backend", allow_heavy=heavy)
                effective_fps = max(1, min(int(cfg.get("fps", 8) or 8), 2 if low_power else 30))
                next_deadline += 1.0 / effective_fps
                delay = next_deadline - time.monotonic()
                if delay > 0:
                    stop_event.wait(delay)
                else:
                    next_deadline = time.monotonic()
            except Exception as exc:  # noqa: BLE001 - keep service alive and surface the error
                logger.exception("Vision capture loop failed")
                self._set_capture_error(f"Vision processing error: {exc}")
                stop_event.wait(1.0)
                next_deadline = time.monotonic()

    # ------------------------------------------------------------------
    # Frame analysis
    # ------------------------------------------------------------------
    async def analyze_browser_frame(self, data: bytes, filename: str = "frame.jpg") -> dict[str, Any]:
        if not HAS_CV2:
            raise VisionError(f"OpenCV is not available: {_CV_ERROR}", 503)
        if not data:
            raise VisionError("No image data was received.", 400)
        if len(data) > 12 * 1024 * 1024:
            raise VisionError("Frame is too large (maximum 12 MB).", 400)
        with self._lock:
            source = self._state["source"]
            running = self._state["running"]
            paused = self._state["paused"]
            pause_reason = self._state.get("pause_reason")
        if running and source == "backend":
            raise VisionError("The backend camera is active. Stop it before sending browser frames.", 409)
        if paused:
            raise VisionError(
                f"Camera analysis is paused: {pause_reason or 'paused'}. Move the mouse or press a key to resume.", 409
            )
        frame = None
        try:
            arr = np.frombuffer(data, dtype=np.uint8)
            frame = cv2.imdecode(arr, cv2.IMREAD_COLOR)
        except Exception:  # noqa: BLE001
            frame = None
        if frame is None or frame.size == 0:
            raise VisionError("Could not decode the frame as an image.", 400)
        if not running or source != "browser":
            # Make browser mode implicit when frames arrive without an explicit start call.
            with self._lock:
                self._state.update(
                    {"running": True, "source": "browser", "paused": False, "pause_reason": None, "last_error": None}
                )
        result = await asyncio.to_thread(self._process_frame, frame, "browser", True)
        result["inactivity_seconds"] = round(max(0.0, time.monotonic() - self._last_motion_ts), 1)
        return result

    def _process_frame(self, frame: Any, source: str = "backend", allow_heavy: bool = True) -> dict[str, Any]:
        if not HAS_CV2 or frame is None or getattr(frame, "size", 0) == 0:
            raise VisionError("No valid frame available.", 400)
        now_mono = time.monotonic()
        full = self.settings.get()
        cfg = full["camera"]
        detect_objects = bool(cfg.get("detect_objects", True))
        detect_hands = bool(cfg.get("detect_hands", True))
        objects_ran = bool(detect_objects and allow_heavy and self.detector.available)
        hands_ran = bool(detect_hands and allow_heavy and (self.hands.hand_available or self.hands.pose_available))

        with self._proc_lock:
            motion = self.motion.detect(
                frame,
                sensitivity=float(cfg.get("motion_sensitivity", 35)),
                min_area=float(cfg.get("min_motion_area", 500)),
                zones=cfg.get("zones") or [],
                now=now_mono,
            )
            if objects_ran:
                objects = self.detector.detect(frame)
            else:
                objects = []
            if hands_ran:
                hands = self.hands.analyze(frame)
            else:
                hands = self._hands_payload()

        height, width = frame.shape[:2]
        person_present = any(o.get("label") == "person" for o in objects)
        motion_detected = bool(motion.get("detected"))
        gestures = hands.get("gestures") or []

        # Record actual processed FPS.
        self._fps_times.append(now_mono)
        with self._proc_lock:
            if len(self._fps_times) >= 2:
                span = self._fps_times[-1] - self._fps_times[0]
                fps = round((len(self._fps_times) - 1) / span, 1) if span > 0.05 else 0.0
            else:
                fps = 0.0
        low_power = bool(full["resources"].get("low_power_mode"))
        if low_power:
            fps = min(fps, 2.0)

        event_specs: list[tuple[str, str, str, dict[str, Any]]] = []
        notify_motion = False
        updated_at = now_iso()

        with self._lock:
            prev_motion = bool(self._state["motion"].get("detected"))
            prev_person = bool(self._state.get("person_present"))
            if motion_detected:
                self._last_motion_ts = now_mono
                self._inactivity_alerted = False
                self._motion_stopped_emitted = False
                if not prev_motion:
                    zones = motion.get("zones_triggered") or []
                    direction = motion.get("direction")
                    detail_bits = []
                    if zones:
                        names = [str((cfg.get("zones") or [])[z].get("name") or f"Zone {z + 1}") for z in zones if 0 <= z < len(cfg.get("zones") or [])]
                        if names:
                            detail_bits.append(f"zone: {', '.join(names)}")
                    if direction and direction != "stationary":
                        detail_bits.append(f"moving {direction}")
                    suffix = f" ({'; '.join(detail_bits)})" if detail_bits else ""
                    event_specs.append(
                        ("motion", f"Motion detected{suffix}.", "info", {"direction": direction, "boxes": len(motion.get("boxes") or []), "zones": zones})
                    )
                    if full["notifications"].get("motion"):
                        now_wall = time.time()
                        if now_wall - self._last_motion_notification > 20.0:
                            self._last_motion_notification = now_wall
                            notify_motion = True
            else:
                silent_for = now_mono - self._last_motion_ts
                if prev_motion and not self._motion_stopped_emitted and silent_for >= MOTION_STOP_DELAY:
                    self._motion_stopped_emitted = True
                    event_specs.append(("motion_stopped", "Movement stopped.", "info", {"silent_seconds": round(silent_for, 1)}))
                if not self._inactivity_alerted and silent_for >= PROLONGED_INACTIVITY_SECONDS:
                    self._inactivity_alerted = True
                    event_specs.append(("inactivity", "No movement has been detected for a while.", "info", {"inactivity_seconds": round(silent_for, 1)}))

            if objects_ran:
                if person_present and not prev_person:
                    event_specs.append(("person_entered", "A person entered the camera frame.", "info", {}))
                    if full["notifications"].get("motion"):
                        notify_motion = True
                elif not person_present and prev_person:
                    event_specs.append(("person_left", "The person left the camera frame.", "info", {}))

            gesture_sig = "|".join(sorted(f"{g.get('hand')}:{g.get('gesture')}" for g in gestures))
            if gesture_sig and gesture_sig != self._last_gesture_sig:
                labels = ", ".join(sorted({str(g.get("label")) for g in gestures}))
                event_specs.append(("gesture", f"Gesture detected: {labels}.", "info", {"gestures": gestures}))
            self._last_gesture_sig = gesture_sig

            if objects_ran:
                present_labels = sorted({str(o.get("label")) for o in objects})
                new_labels = []
                now_wall = time.time()
                for label in present_labels:
                    if now_wall - self._seen_object_times.get(label, 0.0) > 30.0:
                        new_labels.append(label)
                        self._seen_object_times[label] = now_wall
                if new_labels:
                    event_specs.append(
                        ("object", f"Objects detected: {', '.join(new_labels)}.", "info", {"labels": present_labels})
                    )

        # Annotated JPEG for the live stream + raw JPEG for cloud scene analysis.
        annotated = frame.copy()
        for box in motion.get("boxes") or []:
            x, y, w, h = int(box["x"]), int(box["y"]), int(box["w"]), int(box["h"])
            cv2.rectangle(annotated, (x, y), (x + w, y + h), (255, 196, 0), 2)
        for obj in objects:
            box = obj["box"]
            x, y, w, h = int(box["x"]), int(box["y"]), int(box["w"]), int(box["h"])
            cv2.rectangle(annotated, (x, y), (x + w, y + h), (255, 220, 60), 2)
            label = f"{obj['label']} {float(obj['confidence']) * 100:.0f}%"
            (tw, th), _ = cv2.getTextSize(label, cv2.FONT_HERSHEY_SIMPLEX, 0.5, 1)
            cv2.rectangle(annotated, (x, max(0, y - th - 8)), (x + tw + 8, max(0, y)), (255, 220, 60), -1)
            cv2.putText(annotated, label, (x + 4, max(12, y - 4)), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (10, 14, 20), 1, cv2.LINE_AA)
        y_text = 22
        if motion_detected:
            direction = motion.get("direction")
            speed = motion.get("speed")
            text = "MOTION" + (f" {direction}" if direction else "") + (f" {speed:.0f}px/s" if speed is not None else "")
            cv2.putText(annotated, text, (10, y_text), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (255, 196, 0), 2, cv2.LINE_AA)
            y_text += 22
        for gesture in gestures:
            cv2.putText(
                annotated,
                f"{gesture.get('label', 'Gesture')} ({gesture.get('hand', '')})",
                (10, y_text),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.55,
                (120, 255, 180),
                2,
                cv2.LINE_AA,
            )
            y_text += 22
        try:
            ok_raw, raw_buf = cv2.imencode(".jpg", frame, [int(cv2.IMWRITE_JPEG_QUALITY), 86])
            ok_ann, ann_buf = cv2.imencode(".jpg", annotated, [int(cv2.IMWRITE_JPEG_QUALITY), 82])
            raw_jpeg = raw_buf.tobytes() if ok_raw else None
            annotated_jpeg = ann_buf.tobytes() if ok_ann else raw_jpeg
        except Exception:  # noqa: BLE001
            raw_jpeg = annotated_jpeg = None

        with self._lock:
            self._state.update(
                {
                    "running": True,
                    "source": source,
                    "mode": cfg.get("mode", "on_demand"),
                    "fps": fps,
                    "width": int(width),
                    "height": int(height),
                    "last_error": None,
                    "motion": motion,
                    "objects": objects,
                    "hands": hands,
                    "person_present": person_present,
                    "inactivity_seconds": round(max(0.0, now_mono - self._last_motion_ts), 1),
                    "frame_size": [int(width), int(height)],
                    "updated_at": updated_at,
                }
            )
            self._latest_jpeg = annotated_jpeg
            self._latest_raw = raw_jpeg
            self._frame_seq += 1
            self._latest_processed = now_mono

        result = {
            "motion": motion,
            "objects": objects,
            "hands": hands,
            "person_present": person_present,
            "frame_size": [int(width), int(height)],
            "inactivity_seconds": round(max(0.0, now_mono - self._last_motion_ts), 1),
            "updated_at": updated_at,
        }
        self._publish_status()
        for event_type, message, level, data in event_specs:
            self._record_event(event_type, message, level, data)
        if event_specs and full["notifications"].get("motion"):
            # Create at most one notification per processed frame; notify() applies quiet hours.
            first_type, first_message, _, first_data = event_specs[0]
            if notify_motion or first_type in {"person_entered"}:
                title = "Person detected" if first_type == "person_entered" else "Motion detected"
                try:
                    n = self.notifications.notify(title, first_message, category="vision", level="info", force=False)
                    if n is not None:
                        self._last_motion_notification = time.time()
                except Exception:  # noqa: BLE001
                    logger.exception("Motion notification failed")
        return result

    async def ensure_fresh(self, timeout: float = 2.5) -> tuple[bool, str | None]:
        """Try to obtain a current frame before answering a vision question."""
        st = self.status()
        if not st["running"]:
            return False, "The camera is off, so I cannot see the room. Start the camera in Environment or on the dashboard first."
        if st["paused"]:
            return False, f"Camera monitoring is paused: {st.get('pause_reason') or 'paused'}."
        if st["source"] == "browser":
            age = time.monotonic() - self._latest_processed if self._latest_processed else 1e9
            if st.get("updated_at") and age < 4.0:
                return True, None
            return False, "The browser camera is active but no fresh frames are arriving. Keep the Environment page or browser camera open and try again."
        # Backend camera: if a recent frame exists, use it. Otherwise request a one-shot on-demand capture.
        age = time.monotonic() - self._latest_processed if self._latest_processed else 1e9
        if age < 2.0 and st.get("updated_at"):
            return True, None
        with self._lock:
            self._force_once = True
        deadline = time.monotonic() + max(0.5, timeout)
        while time.monotonic() < deadline:
            await asyncio.sleep(0.1)
            st = self.status()
            if not st["running"]:
                return False, "The camera stopped. Check Environment for the error."
            if st["paused"]:
                return False, f"Camera monitoring is paused: {st.get('pause_reason') or 'paused'}."
            if st.get("updated_at") and time.monotonic() - self._latest_processed < 1.5:
                return True, None
        return False, "I could not capture a fresh frame from the camera. Check that it is connected and not used by another app."

    # ------------------------------------------------------------------
    # Streaming / snapshot
    # ------------------------------------------------------------------
    def register_stream_client(self) -> None:
        with self._lock:
            self._stream_clients += 1

    def unregister_stream_client(self) -> None:
        with self._lock:
            self._stream_clients = max(0, self._stream_clients - 1)

    def stream_info(self) -> tuple[bool, str | None]:
        with self._lock:
            return (bool(self._state["running"] and self._state["source"] == "backend"), self._state.get("last_error"))

    def latest_frame(self, annotated: bool = True) -> bytes | None:
        with self._lock:
            return self._latest_jpeg if annotated else self._latest_raw

    def frame_sequence(self) -> tuple[int, bytes | None]:
        with self._lock:
            return self._frame_seq, self._latest_jpeg

    def save_snapshot(self) -> str:
        full = self.settings.get()
        if not full["privacy"].get("save_snapshots"):
            raise VisionError("Snapshot saving is disabled. Enable it in Settings → Privacy first.", 400)
        frame = self.latest_frame(annotated=True)
        if not frame:
            raise VisionError("No camera frame is available to save. Start the camera first.", 400)
        self.snapshot_dir.mkdir(parents=True, exist_ok=True)
        name = datetime.now().strftime("%Y%m%d-%H%M%S") + ".jpg"
        path = self.snapshot_dir / name
        path.write_bytes(frame)
        return f"data/snapshots/{name}"

    # ------------------------------------------------------------------
    # Natural-language scene answers built only from real analysis state
    # ------------------------------------------------------------------
    def describe(self, question: str, user_name: str = "Sir") -> str:
        st = self.status()
        q = (question or "").lower().strip()
        if not st["running"]:
            return (
                "The camera is off, so I cannot see the room. Start a camera in Environment or on the dashboard, "
                "then ask me again."
            )
        if st["paused"]:
            return f"Camera monitoring is paused ({st.get('pause_reason') or 'paused'}), so I do not have a live view right now."
        if not st.get("updated_at"):
            return "The camera is on, but it has not produced a frame yet. Give it a moment and try again."

        motion = st.get("motion") or empty_motion()
        objects = st.get("objects") or []
        hands = st.get("hands") or {}
        gestures = hands.get("gestures") or []
        person = bool(st.get("person_present"))
        cfg = self.settings.get()["camera"]
        detector_info = self.detector.status()
        source_note = "" if st.get("source") == "backend" else " (from the browser camera)"

        def label_counts() -> str:
            counts: dict[str, int] = {}
            for obj in objects:
                counts[obj["label"]] = counts.get(obj["label"], 0) + 1
            def plural(label: str, count: int) -> str:
                if count <= 1:
                    return label
                return f"{count} {'people' if label == 'person' else label}"

            return ", ".join(plural(label, count) for label, count in sorted(counts.items()))

        def region(box: dict[str, Any]) -> str:
            fw, fh = st.get("frame_size") or [cfg.get("width", 640), cfg.get("height", 480)]
            cx = (box["x"] + box["w"] / 2.0) / max(1, fw)
            cy = (box["y"] + box["h"] / 2.0) / max(1, fh)
            horizontal = "left" if cx < 0.36 else "right" if cx > 0.64 else "center"
            vertical = "top" if cy < 0.36 else "bottom" if cy > 0.64 else "middle"
            return f"{vertical}-{horizontal}" if horizontal != "center" else f"{vertical} center"

        def motion_sentence() -> str:
            if not motion.get("detected"):
                return "I do not detect movement right now."
            parts = []
            boxes = motion.get("boxes") or []
            parts.append(f"I detect movement in {len(boxes)} area{'s' if len(boxes) != 1 else ''}")
            direction = motion.get("direction")
            if direction and direction != "stationary":
                parts.append(f"moving {direction}")
            speed = motion.get("speed")
            if speed:
                parts.append(f"at about {float(speed):.0f} pixels per second")
            sent = " ".join(parts)
            zones = motion.get("zones_triggered") or []
            if zones:
                names = []
                for zi in zones:
                    try:
                        names.append(str(cfg["zones"][zi].get("name") or f"Zone {zi + 1}"))
                    except (IndexError, TypeError):
                        pass
                if names:
                    sent += f" in {', '.join(names)}"
            return sent + "."

        # Where is a particular object?
        if q.startswith("where ") or " where is " in q or "locate " in q:
            target = q
            for marker in ("where is the ", "where is my ", "where is ", "where are the ", "where are my ", "where are ", "locate the ", "locate my ", "locate ", "find the ", "find my "):
                if marker in target:
                    target = target.split(marker, 1)[1]
                    break
            target = target.split(" in the")[0].split(" on the")[0].split(" right now")[0].split(" now")[0].strip(" ?.!,:;")
            target = target.replace("my ", "").strip()
            synonyms = {
                "computer": ["laptop", "tv", "monitor"],
                "laptop": ["laptop", "tv"],
                "phone": ["cell phone"],
                "mobile": ["cell phone"],
                "mug": ["cup"],
                "glass": ["wine glass", "cup"],
                "notebook": ["book", "laptop"],
                "screen": ["tv", "laptop", "cell phone"],
                "television": ["tv"],
                "bottle": ["bottle"],
                "bag": ["handbag", "backpack", "suitcase"],
                "chair": ["chair", "couch"],
                "plant": ["potted plant"],
            }
            labels = {o["label"] for o in objects}
            match_labels = [target] if target in labels else synonyms.get(target, [])
            if not match_labels and target:
                match_labels = [lab for lab in labels if target and (target in lab or lab in target)]
            found = [o for o in objects if o["label"] in match_labels]
            if not detector_info["available"]:
                return "I cannot locate objects because the YOLO detector is not available" + (f": {detector_info['reason']}" if detector_info.get("reason") else ".") + (" There is movement in the frame, though." if motion.get("detected") else "")
            if not cfg.get("detect_objects", True):
                return "Object recognition is turned off in the camera settings. Turn on Detect objects, then ask again."
            if found:
                obj = found[0]
                extra = f" ({len(found)} matches in view)" if len(found) > 1 else ""
                return f"I see a {obj['label']} in the {region(obj['box'])} of the camera frame{extra}."
            return f"I do not see a {target or 'matching object'} in the current camera frame."

        # Person in the room?
        if any(phrase in q for phrase in ("someone", "anyone", "person", "somebody", "who is in", "is there a human")):
            if not detector_info["available"]:
                base = "Person recognition is unavailable because the YOLO detector could not load"
                base += f": {detector_info['reason']}" if detector_info.get("reason") else "."
                if motion.get("detected"):
                    base += " I do detect movement, but I cannot confirm that it is a person."
                return base
            if not cfg.get("detect_objects", True):
                return "Person recognition is turned off in the camera settings, so I cannot confirm that. " + motion_sentence()
            if person:
                count = sum(1 for o in objects if o["label"] == "person")
                return f"Yes, {user_name}. I can see {'a person' if count == 1 else f'{count} people'} in the camera frame{source_note}."
            return "No, I do not see anyone in the camera frame right now."

        # What is moving?
        if any(phrase in q for phrase in ("what is moving", "what's moving", "whats moving", "movement", "moving", "motion")):
            answer = motion_sentence()
            if motion.get("detected") and person:
                answer += " A person is in the frame."
            return answer

        # Did something change?
        if any(phrase in q for phrase in ("what changed", "did something change", "any change", "anything changed", "changed in the room")):
            if motion.get("detected"):
                return "Yes. " + motion_sentence() + (" A person is visible in the frame." if person else "")
            return "I do not see movement compared with the previous frame." + (" A person is visible, but still." if person else "")

        # Gestures
        if any(phrase in q for phrase in ("gesture", "hand", "pose", "head mov")):
            hand_status = self.hands.status()
            if not hand_status["available"]:
                reason = hand_status.get("reason") or "MediaPipe is not available"
                return f"Hand tracking is not available. {reason}"
            if gestures:
                parts = [f"{g['label']} with the {g['hand'].lower()} hand" for g in gestures]
                pose_moved = bool((hands.get("pose") or {}).get("head_moved"))
                return "I can see " + " and ".join(parts) + "." + (" I also detect head movement." if pose_moved else "")
            pose = hands.get("pose") or {}
            if pose.get("available") and pose.get("head_moved"):
                return "I do not see a configured hand gesture, but I detect head movement."
            return "I do not see a configured hand gesture in the current frame."

        # Objects / scene summary
        if any(phrase in q for phrase in ("object", "what do you see", "what can you see", "what's happening", "what is happening", "in the room", "on my desk", "describe", "scene", "see ")):
            parts: list[str] = []
            if person:
                parts.append("There is a person in the camera frame")
            elif motion.get("detected"):
                parts.append("There is movement in the camera frame")
            else:
                parts.append("There is no movement and I do not see a person" if detector_info["available"] and cfg.get("detect_objects", True) else "There is no movement right now")
            if not detector_info["available"]:
                parts.append("object recognition is unavailable (" + (detector_info.get("reason") or "detector not loaded") + ")")
            elif not cfg.get("detect_objects", True):
                parts.append("object recognition is turned off in camera settings")
            elif objects:
                parts.append(f"I can see {label_counts()}")
                if person:
                    target = next((o for o in objects if o["label"] == "person"), None)
                    if target:
                        parts.append(f"The person is in the {region(target['box'])}")
            else:
                parts.append("I do not recognize any objects in the current frame")
            if motion.get("detected") and (person or objects):
                direction = motion.get("direction")
                parts.append("Motion is " + (f"moving {direction}" if direction and direction != "stationary" else "present"))
            if gestures:
                parts.append("I can see " + ", ".join(sorted({g['label'] for g in gestures})))
            return (". ".join(parts).replace("..", ".") + ".").replace("..", ".")

        # Default scene summary.
        summary = motion_sentence()
        if detector_info["available"] and cfg.get("detect_objects", True):
            if person:
                summary += " I can see a person in the camera frame."
            elif objects:
                summary += f" I can see {label_counts()}."
            else:
                summary += " I do not recognize any objects right now."
        else:
            summary += " Object recognition is not active right now."
        if gestures:
            summary += " I can also see " + ", ".join(sorted({g["label"] for g in gestures})) + "."
        return summary
