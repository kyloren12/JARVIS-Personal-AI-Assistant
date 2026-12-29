"""Optional MediaPipe hand landmarks, gestures, and basic pose estimation."""

from __future__ import annotations

import importlib.util
import logging
import math
import threading
from pathlib import Path
from typing import Any

import cv2
import numpy as np

logger = logging.getLogger("jarvis.vision.hands")

GESTURE_LABELS = {
    "open_palm": "Open palm",
    "thumbs_up": "Thumbs up",
    "fist": "Closed fist",
    "pointing": "Pointing",
}


def empty_hands(available: bool, reason: str | None, pose_available: bool, pose_reason: str | None) -> dict[str, Any]:
    return {
        "available": available,
        "reason": reason,
        "count": 0,
        "gestures": [],
        "pose": {
            "available": pose_available,
            "reason": pose_reason,
            "landmarks_count": 0,
            "head_moved": False,
        },
    }


def _dist(a: Any, b: Any) -> float:
    return math.hypot(float(a.x) - float(b.x), float(a.y) - float(b.y))


def classify_gesture(landmarks: list[Any]) -> str:
    """Classify a 21-point hand landmark set into one of the configured gestures."""
    if len(landmarks) < 21:
        return "unknown"
    wrist = landmarks[0]
    fingers = [
        (landmarks[6], landmarks[8]),   # index
        (landmarks[10], landmarks[12]),  # middle
        (landmarks[14], landmarks[16]),  # ring
        (landmarks[18], landmarks[20]),  # pinky
    ]
    extended = []
    for pip, tip in fingers:
        tip_dist = _dist(wrist, tip)
        pip_dist = _dist(wrist, pip)
        extended.append(tip_dist > pip_dist * 1.12 + 0.01)
    thumb_extended = _dist(landmarks[4], landmarks[17]) > _dist(landmarks[3], landmarks[17]) * 1.18 + 0.01
    count = sum(extended)

    if count >= 4:
        return "open_palm"
    if extended[0] and count == 1:
        return "pointing"
    if count == 0:
        # Thumb up: thumb reaches away from the palm and points toward the top of the image.
        if thumb_extended and landmarks[4].y < landmarks[2].y - 0.035 and landmarks[4].y < wrist.y:
            return "thumbs_up"
        # Closed fist: thumb stays close to the curled fingers.
        if not thumb_extended or _dist(landmarks[4], landmarks[5]) < 0.16:
            return "fist"
    return "unknown"


class HandTracker:
    """Lazy optional MediaPipe wrapper. Reports a clear reason when unavailable."""

    def __init__(self, model_dir: Path):
        self.model_dir = Path(model_dir)
        self.hand_available = False
        self.hand_reason: str | None = None
        self.pose_available = False
        self.pose_reason: str | None = None
        self._hand_landmarker: Any = None
        self._pose_landmarker: Any = None
        self._mp: Any = None
        self._lock = threading.Lock()
        self._last_nose: tuple[float, float] | None = None
        self._head_move_hold = 0
        self._load()

    def _load(self) -> None:
        try:
            if importlib.util.find_spec("mediapipe") is None:
                raise ImportError("mediapipe is not installed")
            import mediapipe as mp
        except Exception as exc:  # noqa: BLE001 - optional dependency
            reason = (
                "Hand and pose tracking need the optional MediaPipe package. "
                "Install it with: pip install -r backend/requirements-hands.txt"
            )
            logger.info("MediaPipe unavailable (%s)", exc)
            self.hand_reason = reason
            self.pose_reason = reason
            return
        self._mp = mp
        try:
            from mediapipe.tasks import python as mp_python
            from mediapipe.tasks.python import vision as mp_vision
        except Exception as exc:  # noqa: BLE001
            reason = f"MediaPipe tasks API is not available: {exc}"
            self.hand_reason = reason
            self.pose_reason = reason
            return
        try:
            from mediapipe.tasks.python.core.base_options import BaseOptions
        except Exception:  # pragma: no cover - older/newer module path
            BaseOptions = getattr(mp_python, "BaseOptions", None)
        if BaseOptions is None:
            reason = "MediaPipe BaseOptions could not be imported"
            self.hand_reason = reason
            self.pose_reason = reason
            return

        hand_model = self.model_dir / "hand_landmarker.task"
        pose_model = self.model_dir / "pose_landmarker_lite.task"
        if hand_model.exists():
            try:
                options = mp_vision.HandLandmarkerOptions(
                    base_options=BaseOptions(model_asset_path=str(hand_model)),
                    running_mode=mp_vision.RunningMode.IMAGE,
                    num_hands=2,
                    min_hand_detection_confidence=0.5,
                    min_hand_presence_confidence=0.5,
                    min_tracking_confidence=0.5,
                )
                self._hand_landmarker = mp_vision.HandLandmarker.create_from_options(options)
                self.hand_available = True
                self.hand_reason = None
            except Exception as exc:  # noqa: BLE001
                self.hand_reason = f"Could not start MediaPipe hand landmarker: {exc}"
        else:
            self.hand_reason = f"Hand model file is missing: {hand_model.name}"

        if pose_model.exists():
            try:
                options = mp_vision.PoseLandmarkerOptions(
                    base_options=BaseOptions(model_asset_path=str(pose_model)),
                    running_mode=mp_vision.RunningMode.IMAGE,
                    num_poses=1,
                    min_pose_detection_confidence=0.5,
                    min_pose_presence_confidence=0.5,
                    min_tracking_confidence=0.5,
                )
                self._pose_landmarker = mp_vision.PoseLandmarker.create_from_options(options)
                self.pose_available = True
                self.pose_reason = None
            except Exception as exc:  # noqa: BLE001
                self.pose_reason = f"Could not start MediaPipe pose landmarker: {exc}"
        else:
            self.pose_reason = f"Pose model file is missing: {pose_model.name}"

    def status(self) -> dict[str, Any]:
        return {
            "available": self.hand_available,
            "reason": self.hand_reason,
            "pose_available": self.pose_available,
            "pose_reason": self.pose_reason,
        }

    def reset(self) -> None:
        self._last_nose = None
        self._head_move_hold = 0

    def analyze(self, frame_bgr: np.ndarray) -> dict[str, Any]:
        result = empty_hands(self.hand_available, self.hand_reason, self.pose_available, self.pose_reason)
        if not (self.hand_available or self.pose_available) or frame_bgr is None or frame_bgr.size == 0:
            return result
        try:
            rgb = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2RGB)
            rgb = np.ascontiguousarray(rgb)
            mp_image = self._mp.Image(image_format=self._mp.ImageFormat.SRGB, data=rgb)
        except Exception as exc:  # noqa: BLE001
            logger.debug("Could not build MediaPipe image: %s", exc)
            return result

        with self._lock:
            if self._hand_landmarker is not None:
                try:
                    hand_result = self._hand_landmarker.detect(mp_image)
                    hands = list(hand_result.hand_landmarks or [])
                    handedness = list(hand_result.handedness or [])
                    result["count"] = len(hands)
                    for idx, landmarks in enumerate(hands):
                        gesture = classify_gesture(landmarks)
                        if gesture == "unknown":
                            continue
                        score = 0.9
                        hand_label = "Right"
                        if idx < len(handedness) and handedness[idx]:
                            cat = handedness[idx][0]
                            hand_label = getattr(cat, "category_name", None) or getattr(cat, "display_name", None) or hand_label
                            score = float(getattr(cat, "score", 0.9) or 0.9)
                        result["gestures"].append(
                            {
                                "gesture": gesture,
                                "label": GESTURE_LABELS.get(gesture, gesture.replace("_", " ").title()),
                                "score": round(score, 3),
                                "hand": str(hand_label),
                            }
                        )
                except Exception as exc:  # noqa: BLE001 - keep vision alive
                    logger.debug("Hand detection failed: %s", exc)

            if self._pose_landmarker is not None:
                try:
                    pose_result = self._pose_landmarker.detect(mp_image)
                    poses = list(pose_result.pose_landmarks or [])
                    pose = result["pose"]
                    if poses and len(poses[0]) >= 1:
                        landmarks = poses[0]
                        pose["landmarks_count"] = len(landmarks)
                        nose = landmarks[0]
                        current = (float(nose.x), float(nose.y))
                        if self._last_nose is not None:
                            moved = math.hypot(current[0] - self._last_nose[0], current[1] - self._last_nose[1])
                            if moved > 0.018:
                                self._head_move_hold = 3
                        if self._head_move_hold > 0:
                            pose["head_moved"] = True
                            self._head_move_hold -= 1
                        self._last_nose = current
                    else:
                        self._last_nose = None
                except Exception as exc:  # noqa: BLE001
                    logger.debug("Pose detection failed: %s", exc)
        return result
