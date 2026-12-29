"""Frame-difference motion detection with zones, tracks, direction, and speed."""

from __future__ import annotations

import math
import time
from typing import Any

import cv2
import numpy as np


def empty_motion() -> dict[str, Any]:
    return {
        "detected": False,
        "score": 0.0,
        "boxes": [],
        "direction": None,
        "speed": None,
        "tracks": [],
        "zones_triggered": [],
    }


def _direction(vx: float, vy: float) -> str:
    if abs(vx) < 4 and abs(vy) < 4:
        return "stationary"
    angle = math.degrees(math.atan2(vy, vx))  # y grows downward in image coordinates
    if -22.5 <= angle < 22.5:
        return "right"
    if 22.5 <= angle < 67.5:
        return "down-right"
    if 67.5 <= angle < 112.5:
        return "down"
    if 112.5 <= angle < 157.5:
        return "down-left"
    if angle >= 157.5 or angle < -157.5:
        return "left"
    if -157.5 <= angle < -112.5:
        return "up-left"
    if -112.5 <= angle < -67.5:
        return "up"
    return "up-right"


class MotionDetector:
    def __init__(self) -> None:
        self._prev_gray: np.ndarray | None = None
        self._clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8))
        self._tracks: dict[int, dict[str, Any]] = {}
        self._next_id = 1
        self._last_ts: float | None = None

    def reset(self) -> None:
        self._prev_gray = None
        self._tracks.clear()
        self._last_ts = None

    def detect(
        self,
        frame: np.ndarray,
        sensitivity: float = 35,
        min_area: float = 500,
        zones: list[dict[str, Any]] | None = None,
        now: float | None = None,
    ) -> dict[str, Any]:
        ts = time.monotonic() if now is None else now
        height, width = frame.shape[:2]
        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        gray = self._clahe.apply(gray)
        gray = cv2.GaussianBlur(gray, (5, 5), 0)
        if self._prev_gray is None or self._prev_gray.shape != gray.shape:
            self._prev_gray = gray
            self._last_ts = ts
            return empty_motion()

        dt = max(1e-3, ts - (self._last_ts or ts))
        self._last_ts = ts
        diff = cv2.absdiff(self._prev_gray, gray)
        self._prev_gray = gray

        # Higher sensitivity lowers the per-pixel threshold.
        pixel_threshold = int(max(8, min(70, round(62 - float(sensitivity) * 0.55))))
        _, thresh = cv2.threshold(diff, pixel_threshold, 255, cv2.THRESH_BINARY)
        kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3))
        thresh = cv2.morphologyEx(thresh, cv2.MORPH_OPEN, kernel)
        dilate = cv2.getStructuringElement(cv2.MORPH_RECT, (7, 7))
        thresh = cv2.dilate(thresh, dilate, iterations=2)

        contours, _ = cv2.findContours(thresh, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        raw_boxes: list[tuple[int, int, int, int]] = []
        zones_triggered: set[int] = set()
        clean_zones = []
        for zone in zones or []:
            try:
                zx, zy, zw, zh = int(zone.get("x", 0)), int(zone.get("y", 0)), int(zone.get("w", 0)), int(zone.get("h", 0))
            except (TypeError, ValueError, AttributeError):
                continue
            if zw > 0 and zh > 0:
                clean_zones.append((zx, zy, zw, zh))
        min_area = max(20.0, float(min_area or 500))

        for contour in contours:
            area = cv2.contourArea(contour)
            x, y, w, h = cv2.boundingRect(contour)
            box_area = float(w * h)
            # Favor contour area for irregular shapes, but accept thin fast-moving blobs.
            effective_area = max(area, box_area * 0.28)
            if effective_area < min_area:
                continue
            cx, cy = x + w / 2.0, y + h / 2.0
            if clean_zones:
                matched_zone = False
                for zi, (zx, zy, zw, zh) in enumerate(clean_zones):
                    # Clip contour box to the zone; require its center to be inside.
                    if zx <= cx <= zx + zw and zy <= cy <= zy + zh:
                        matched_zone = True
                        zones_triggered.add(zi)
                if not matched_zone:
                    continue
            raw_boxes.append((int(x), int(y), int(w), int(h)))

        raw_boxes.sort(key=lambda b: b[2] * b[3], reverse=True)
        raw_boxes = raw_boxes[:12]

        covered = 0.0
        boxes: list[dict[str, Any]] = []
        for x, y, w, h in raw_boxes:
            ix1, iy1 = max(0, x), max(0, y)
            ix2, iy2 = min(width, x + w), min(height, y + h)
            clipped = max(0, ix2 - ix1) * max(0, iy2 - iy1)
            if clean_zones:
                # Only count the part of each box that intersects a zone.
                clipped = 0
                for zx, zy, zw, zh in clean_zones:
                    ax1, ay1 = max(ix1, zx), max(iy1, zy)
                    ax2, ay2 = min(ix2, zx + zw), min(iy2, zy + zh)
                    clipped += max(0, ax2 - ax1) * max(0, ay2 - ay1)
            covered += clipped
            boxes.append({"x": x, "y": y, "w": w, "h": h, "area": int(w * h)})

        detected = bool(boxes)
        score = round(min(100.0, (covered / max(1, width * height)) * 100.0), 2) if detected else 0.0

        # ---------- tracking ----------
        active_ids: set[int] = set()
        ordered_boxes = sorted(boxes, key=lambda b: b["x"])
        unused_tracks = {
            tid: tr for tid, tr in self._tracks.items() if ts - tr["last_ts"] <= 1.5
        }
        current_tracks: list[dict[str, Any]] = []
        for box in ordered_boxes:
            cx = box["x"] + box["w"] / 2.0
            cy = box["y"] + box["h"] / 2.0
            best_id: int | None = None
            best_dist = 110.0
            for candidate_id, candidate in unused_tracks.items():
                dist = math.hypot(cx - candidate["cx"], cy - candidate["cy"])
                if dist < best_dist:
                    best_dist = dist
                    best_id = candidate_id
            if best_id is not None:
                tr = unused_tracks.pop(best_id)
                track_id = best_id
                elapsed = max(1e-3, ts - tr["last_ts"])
                raw_vx = (cx - tr["cx"]) / elapsed
                raw_vy = (cy - tr["cy"]) / elapsed
                vx = tr["vx"] * 0.55 + raw_vx * 0.45
                vy = tr["vy"] * 0.55 + raw_vy * 0.45
                tr.update(
                    x=box["x"], y=box["y"], w=box["w"], h=box["h"], cx=cx, cy=cy,
                    vx=vx, vy=vy, last_ts=ts, age=tr["age"] + 1,
                )
                active_ids.add(track_id)
            else:
                track_id = self._next_id
                self._next_id += 1
                tr = {
                    "id": track_id, "x": box["x"], "y": box["y"], "w": box["w"], "h": box["h"],
                    "cx": cx, "cy": cy, "vx": 0.0, "vy": 0.0, "last_ts": ts, "age": 1,
                }
                self._tracks[track_id] = tr
                active_ids.add(track_id)
            # Drop stale tracks.
            self._tracks = {
                tid_key: t for tid_key, t in self._tracks.items() if ts - t["last_ts"] <= 1.2 or tid_key in active_ids
            }
            track = self._tracks[track_id]
            speed = math.hypot(track["vx"], track["vy"])
            direction = _direction(track["vx"], track["vy"])
            current_tracks.append(
                {
                    "id": track["id"],
                    "x": track["x"],
                    "y": track["y"],
                    "w": track["w"],
                    "h": track["h"],
                    "dx": round(track["vx"] * dt, 2),
                    "dy": round(track["vy"] * dt, 2),
                    "speed": round(speed, 1),
                    "direction": direction,
                    "age": track["age"],
                }
            )

        overall_direction = None
        overall_speed = None
        if current_tracks:
            lead = max(current_tracks, key=lambda t: (t["speed"], t["w"] * t["h"]))
            if lead["speed"] >= 4.0 and lead["direction"] != "stationary":
                overall_direction = lead["direction"]
                overall_speed = round(lead["speed"], 1)
            elif current_tracks:
                overall_direction = "stationary"
                overall_speed = round(lead["speed"], 1)

        return {
            "detected": detected,
            "score": score,
            "boxes": boxes,
            "direction": overall_direction,
            "speed": overall_speed,
            "tracks": current_tracks,
            "zones_triggered": sorted(zones_triggered),
        }
