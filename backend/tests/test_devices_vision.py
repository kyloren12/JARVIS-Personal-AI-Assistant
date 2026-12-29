"""Device pairing, real vision pipeline on synthetic frames, and gesture classification."""

from __future__ import annotations

import time

import cv2
import numpy as np

from app.services.vision.hands import classify_gesture


def test_device_pairing_flow(client) -> None:
    started = client.post("/api/devices/pairing/start")
    assert started.status_code == 200
    code = started.json()["code"]
    assert len(code) == 6 and code.isdigit()

    wrong = "000000" if code != "000000" else "111111"
    assert client.post("/api/devices/pair", json={"code": wrong, "name": "Wrong device"}).status_code == 400

    paired = client.post("/api/devices/pair", json={"code": code, "name": "Test phone"})
    assert paired.status_code == 200
    token = paired.json()["token"]
    device = paired.json()["device"]
    assert len(token) >= 32

    # The token is stored hashed, never in plain text.
    rows = client.get("/api/devices").json()["items"]
    assert any(d["id"] == device["id"] and d["name"] == "Test phone" for d in rows)
    assert token not in str(rows)
    ctx = client.app.state.ctx
    stored = ctx.db.one("SELECT token_hash FROM devices WHERE id = ?", (device["id"],))
    assert stored and stored["token_hash"] != token

    replay = client.post("/api/devices/pair", json={"code": code, "name": "Replay"})
    assert replay.status_code == 400

    assert ctx.devices.verify_token(token)["id"] == device["id"]
    assert client.delete(f"/api/devices/{device['id']}").status_code == 200
    assert ctx.devices.verify_token(token) is None
    assert client.get("/api/devices").json()["items"] == []


def _synthetic_frame(x: int) -> bytes:
    image = np.full((240, 400, 3), 18, dtype=np.uint8)
    cv2.rectangle(image, (x, 80), (x + 60, 140), (235, 235, 235), -1)
    ok, buffer = cv2.imencode(".jpg", image, [int(cv2.IMWRITE_JPEG_QUALITY), 95])
    assert ok
    return buffer.tobytes()


def _send_frame(client, x: int) -> dict:
    response = client.post(
        "/api/vision/analyze-frame",
        files={"file": ("frame.jpg", _synthetic_frame(x), "image/jpeg")},
        data={"browser_mode": "true"},
    )
    assert response.status_code == 200, response.text
    return response.json()


def test_browser_frame_pipeline_motion_snapshot_and_scene_answer(client) -> None:
    try:
        assert client.put("/api/settings", json={"privacy": {"save_snapshots": False}}).status_code == 200
        started = client.post("/api/vision/start", json={"browser_mode": True})
        assert started.status_code == 200
        assert started.json()["source"] == "browser"

        first = _send_frame(client, 40)
        assert first["motion"]["detected"] is False
        assert first["frame_size"] == [400, 240]
        assert isinstance(first["objects"], list)

        _send_frame(client, 65)
        moving = _send_frame(client, 95)
        assert moving["motion"]["detected"] is True
        assert len(moving["motion"]["boxes"]) >= 1
        assert moving["motion"]["direction"] == "right"
        assert moving["motion"]["speed"] and moving["motion"]["speed"] > 0
        assert moving["inactivity_seconds"] < 2

        # The scene answer is built from actual analysis state.
        answer = client.post("/api/chat", json={"message": "What is moving?"}).json()
        assert answer["route"] == "vision"
        assert "I detect movement" in answer["reply"]
        assert "moving right" in answer["reply"]

        _send_frame(client, 125)
        still = _send_frame(client, 125)
        assert still["motion"]["detected"] is False

        status = client.get("/api/vision/status").json()
        assert status["running"] is True and status["source"] == "browser"
        assert status["updated_at"]

        events = client.get("/api/vision/events?limit=50").json()["items"]
        assert any(e["type"] == "motion" for e in events)

        # Snapshot saving is blocked until the privacy setting allows it.
        blocked = client.post("/api/vision/save-snapshot")
        assert blocked.status_code == 400
        assert client.put("/api/settings", json={"privacy": {"save_snapshots": True}}).status_code == 200
        saved = client.post("/api/vision/save-snapshot")
        assert saved.status_code == 200
        snapshot = client.get("/api/vision/snapshot")
        assert snapshot.status_code == 200
        assert snapshot.headers["content-type"].startswith("image/jpeg")
        decoded = cv2.imdecode(np.frombuffer(snapshot.content, dtype=np.uint8), cv2.IMREAD_COLOR)
        assert decoded is not None and decoded.shape[0] > 0
    finally:
        client.post("/api/vision/stop")
        client.put("/api/settings", json={"privacy": {"save_snapshots": False}})

    stopped = client.get("/api/vision/status").json()
    assert stopped["running"] is False


def test_backend_camera_start_without_hardware_or_with_camera(client) -> None:
    """On a machine without a webcam this must return a clear 503; with one it starts and stops."""
    response = client.post("/api/vision/start", json={"device_index": 0})
    if response.status_code == 503:
        assert "camera" in response.json()["detail"].lower()
        return
    assert response.status_code == 200
    assert response.json()["source"] == "backend"
    time.sleep(0.5)
    stopped = client.post("/api/vision/stop")
    assert stopped.status_code == 200 and stopped.json()["running"] is False


class _Point:
    def __init__(self, x: float, y: float) -> None:
        self.x = x
        self.y = y


def _landmarks() -> list[_Point]:
    points = [_Point(0.5, 0.5) for _ in range(21)]
    points[0] = _Point(0.0, 0.0)  # wrist
    return points


def test_gesture_classification_geometry() -> None:
    # Open palm: all four fingers extended.
    palm = _landmarks()
    for pip, tip in ((6, 8), (10, 12), (14, 16), (18, 20)):
        palm[pip] = _Point(0.4, 0.0)
        palm[tip] = _Point(0.8, 0.0)
    assert classify_gesture(palm) == "open_palm"

    # Closed fist: fingers curled and thumb tucked near the palm.
    fist = _landmarks()
    for pip, tip in ((6, 8), (10, 12), (14, 16), (18, 20)):
        fist[pip] = _Point(0.4, 0.0)
        fist[tip] = _Point(0.35, 0.0)
    fist[3] = _Point(0.04, 0.0)
    fist[4] = _Point(0.05, 0.0)
    fist[17] = _Point(0.4, 0.0)
    assert classify_gesture(fist) == "fist"

    # Pointing: only the index finger is extended.
    pointing = _landmarks()
    pointing[6], pointing[8] = _Point(0.4, 0.0), _Point(0.8, 0.0)
    for pip, tip in ((10, 12), (14, 16), (18, 20)):
        pointing[pip] = _Point(0.4, 0.0)
        pointing[tip] = _Point(0.35, 0.0)
    pointing[3] = _Point(0.04, 0.0)
    pointing[4] = _Point(0.05, 0.0)
    pointing[17] = _Point(0.4, 0.0)
    assert classify_gesture(pointing) == "pointing"

    # Thumbs up: all fingers curled, thumb extended upward.
    thumbs = _landmarks()
    for pip, tip in ((6, 8), (10, 12), (14, 16), (18, 20)):
        thumbs[pip] = _Point(0.4, 0.0)
        thumbs[tip] = _Point(0.35, 0.0)
    thumbs[2] = _Point(0.0, -0.05)
    thumbs[3] = _Point(0.0, -0.2)
    thumbs[4] = _Point(0.0, -0.4)
    thumbs[17] = _Point(0.4, 0.0)
    assert classify_gesture(thumbs) == "thumbs_up"

    assert classify_gesture(_landmarks()[:10]) == "unknown"
