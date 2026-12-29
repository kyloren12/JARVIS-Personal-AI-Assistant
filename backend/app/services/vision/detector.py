"""YOLOv8n object detection with ONNX Runtime (real local inference)."""

from __future__ import annotations

import logging
import threading
from pathlib import Path
from typing import Any

import cv2
import numpy as np

logger = logging.getLogger("jarvis.vision.detector")

COCO_CLASSES = [
    "person", "bicycle", "car", "motorcycle", "airplane", "bus", "train", "truck", "boat", "traffic light",
    "fire hydrant", "stop sign", "parking meter", "bench", "bird", "cat", "dog", "horse", "sheep", "cow",
    "elephant", "bear", "zebra", "giraffe", "backpack", "umbrella", "handbag", "tie", "suitcase", "frisbee",
    "skis", "snowboard", "sports ball", "kite", "baseball bat", "baseball glove", "skateboard", "surfboard",
    "tennis racket", "bottle", "wine glass", "cup", "fork", "knife", "spoon", "bowl", "banana", "apple",
    "sandwich", "orange", "broccoli", "carrot", "hot dog", "pizza", "donut", "cake", "chair", "couch",
    "potted plant", "bed", "dining table", "toilet", "tv", "laptop", "mouse", "remote", "keyboard",
    "cell phone", "microwave", "oven", "toaster", "sink", "refrigerator", "book", "clock", "vase",
    "scissors", "teddy bear", "hair drier", "toothbrush",
]


class ObjectDetector:
    """Loads backend/models/yolov8n.onnx (input 1x3x480x640, output 1x84x6300)."""

    def __init__(self, model_dir: Path, confidence: float = 0.35, iou: float = 0.45):
        self.model_dir = Path(model_dir)
        self.model_path = self.model_dir / "yolov8n.onnx"
        self.labels_path = self.model_dir / "coco.names"
        self.confidence = confidence
        self.iou = iou
        self.available = False
        self.reason: str | None = None
        self.model_name = self.model_path.name
        self._session: Any = None
        self._input_name = "images"
        self._input_h = 480
        self._input_w = 640
        self._lock = threading.Lock()
        self._labels = list(COCO_CLASSES)
        self._load()

    def _load(self) -> None:
        try:
            import onnxruntime as ort
        except Exception as exc:  # noqa: BLE001
            self.reason = f"onnxruntime is not installed: {exc}"
            return
        if not self.model_path.exists():
            self.reason = f"Model file not found: {self.model_path}"
            return
        if self.labels_path.exists():
            names = [line.strip() for line in self.labels_path.read_text(encoding="utf-8").splitlines() if line.strip()]
            if len(names) >= 80:
                self._labels = names
        try:
            options = ort.SessionOptions()
            options.log_severity_level = 3
            options.intra_op_num_threads = 2
            options.inter_op_num_threads = 1
            options.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL
            session = ort.InferenceSession(str(self.model_path), sess_options=options, providers=["CPUExecutionProvider"])
            inp = session.get_inputs()[0]
            shape = inp.shape
            self._input_name = inp.name or "images"
            if len(shape) == 4 and isinstance(shape[2], int) and isinstance(shape[3], int):
                self._input_h, self._input_w = int(shape[2]), int(shape[3])
            self._session = session
            self.available = True
            self.reason = None
        except Exception as exc:  # noqa: BLE001
            self.reason = f"Could not load YOLO ONNX model: {exc}"
            self.available = False

    def status(self) -> dict[str, Any]:
        return {"available": self.available, "model": self.model_name, "reason": self.reason}

    def detect(self, frame: np.ndarray, confidence: float | None = None) -> list[dict[str, Any]]:
        if not self.available or self._session is None or frame is None or frame.size == 0:
            return []
        conf_threshold = float(confidence if confidence is not None else self.confidence)
        height, width = frame.shape[:2]
        in_w, in_h = self._input_w, self._input_h
        scale = min(in_w / width, in_h / height)
        new_w, new_h = int(round(width * scale)), int(round(height * scale))
        pad_x = (in_w - new_w) // 2
        pad_y = (in_h - new_h) // 2
        resized = cv2.resize(frame, (new_w, new_h), interpolation=cv2.INTER_LINEAR)
        canvas = np.full((in_h, in_w, 3), 114, dtype=np.uint8)
        canvas[pad_y : pad_y + new_h, pad_x : pad_x + new_w] = resized
        rgb = cv2.cvtColor(canvas, cv2.COLOR_BGR2RGB).astype(np.float32) / 255.0
        blob = np.transpose(rgb, (2, 0, 1))[np.newaxis, ...]
        try:
            with self._lock:
                outputs = self._session.run(None, {self._input_name: blob})
        except Exception as exc:  # noqa: BLE001 - leave service alive if inference fails
            logger.warning("YOLO inference failed: %s", exc)
            return []
        if not outputs:
            return []
        raw = np.asarray(outputs[0])
        if raw.ndim == 3:
            raw = raw[0]
        # YOLOv8 output is [84, anchors]; end-to-end exports may be [N, 6].
        if raw.ndim == 2 and raw.shape[0] < raw.shape[1] and raw.shape[0] >= 5:
            preds = raw.T  # (anchors, 84)
        elif raw.ndim == 2 and raw.shape[1] == 6:
            preds = raw
        else:
            preds = raw

        boxes_xywh: list[list[float]] = []
        scores: list[float] = []
        class_ids: list[int] = []
        if preds.ndim == 2 and preds.shape[1] == 6 and raw.shape != (6300, 84):
            # End-to-end format: x1, y1, x2, y2, score, class_id
            for row in preds:
                score = float(row[4])
                if score < conf_threshold:
                    continue
                cls = int(row[5])
                x1 = float(np.clip((row[0] - pad_x) / scale, 0, width - 1))
                y1 = float(np.clip((row[1] - pad_y) / scale, 0, height - 1))
                x2 = float(np.clip((row[2] - pad_x) / scale, 0, width))
                y2 = float(np.clip((row[3] - pad_y) / scale, 0, height))
                if x2 - x1 < 2 or y2 - y1 < 2:
                    continue
                boxes_xywh.append([x1, y1, x2 - x1, y2 - y1])
                scores.append(score)
                class_ids.append(cls)
        else:
            if preds.shape[0] < 5 or preds.shape[1] < 5:
                return []
            # Rows: 4 box coords + class scores; no separate objectness in YOLOv8.
            if preds.shape[1] == 84:
                boxes_raw = preds[:, :4]
                class_scores = preds[:, 4:]
            else:
                boxes_raw = preds[:, :4]
                class_scores = preds[:, 5:] if preds.shape[1] > 84 + 1 else preds[:, 4:]
            cls_ids = np.argmax(class_scores, axis=1)
            cls_conf = class_scores[np.arange(class_scores.shape[0]), cls_ids]
            keep = cls_conf >= conf_threshold
            for row, cls, score in zip(boxes_raw[keep], cls_ids[keep], cls_conf[keep]):
                cx, cy, bw, bh = [float(v) for v in row]
                x1 = (cx - bw / 2.0 - pad_x) / scale
                y1 = (cy - bh / 2.0 - pad_y) / scale
                x2 = (cx + bw / 2.0 - pad_x) / scale
                y2 = (cy + bh / 2.0 - pad_y) / scale
                x1 = float(np.clip(x1, 0, width - 1))
                y1 = float(np.clip(y1, 0, height - 1))
                x2 = float(np.clip(x2, 0, width))
                y2 = float(np.clip(y2, 0, height))
                if x2 - x1 < 2 or y2 - y1 < 2:
                    continue
                boxes_xywh.append([x1, y1, x2 - x1, y2 - y1])
                scores.append(float(score))
                class_ids.append(int(cls))

        if not boxes_xywh:
            return []
        try:
            indices = cv2.dnn.NMSBoxes(boxes_xywh, scores, conf_threshold, self.iou)
        except cv2.error:
            indices = list(range(len(boxes_xywh)))
        flat: list[int] = []
        if indices is not None:
            arr = np.asarray(indices).flatten().tolist()
            flat = [int(i) for i in arr]
        detections: list[dict[str, Any]] = []
        for idx in flat[:25]:
            x, y, w, h = boxes_xywh[idx]
            cls = class_ids[idx]
            if 0 <= cls < len(self._labels):
                label = self._labels[cls]
            elif 0 <= cls < len(COCO_CLASSES):
                label = COCO_CLASSES[cls]
            else:
                label = f"class_{cls}"
            detections.append(
                {
                    "label": label,
                    "confidence": round(float(scores[idx]), 3),
                    "box": {"x": int(round(x)), "y": int(round(y)), "w": int(round(w)), "h": int(round(h))},
                }
            )
        detections.sort(key=lambda d: d["confidence"], reverse=True)
        return detections
