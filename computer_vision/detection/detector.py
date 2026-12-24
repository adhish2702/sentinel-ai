"""Person and ball detection with YOLO.

The default weights are trained on COCO, which knows "person" and "sports ball" but nothing about
football roles. If a fine-tuned ``football_detector`` is active in the model registry it is used instead
and also supplies goalkeeper and referee classes.
"""

from __future__ import annotations

import logging
import os
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

import numpy as np

from shared.config import get_settings

log = logging.getLogger("sentinel.cv.detector")

PLAYER, BALL, GOALKEEPER, REFEREE = 0, 1, 2, 3
KIND_BY_NAME = {"person": PLAYER, "player": PLAYER, "goalkeeper": GOALKEEPER, "referee": REFEREE,
                "ball": BALL, "sports ball": BALL}
REGISTRY_NAME = "football_detector"
# weights are fetched by name from the Ultralytics release, so a free-form value must not become a path
_WEIGHTS_NAME = re.compile(r"^yolo[a-z0-9]{1,8}\.pt$")


@dataclass
class Detections:
    """Boxes of one frame in source pixels (x1, y1, x2, y2)."""

    boxes: np.ndarray
    confidence: np.ndarray
    kind: np.ndarray

    @classmethod
    def empty(cls) -> Detections:
        return cls(np.zeros((0, 4), np.float32), np.zeros(0, np.float32), np.zeros(0, int))

    def __len__(self) -> int:
        return len(self.boxes)

    def select(self, mask: np.ndarray) -> Detections:
        return Detections(self.boxes[mask], self.confidence[mask], self.kind[mask])

    @property
    def feet(self) -> np.ndarray:
        """Bottom centre of each box: where a standing person touches the ground."""
        return np.column_stack([(self.boxes[:, 0] + self.boxes[:, 2]) / 2, self.boxes[:, 3]])

    @property
    def centres(self) -> np.ndarray:
        return (self.boxes[:, :2] + self.boxes[:, 2:]) / 2


class Detector(Protocol):
    """What the pipeline needs. Tests pass a stub with the same shape."""

    name: str
    device: str
    knows_roles: bool

    def detect(self, frame: np.ndarray, region: tuple[int, int, int, int] | None = None) -> Detections: ...


def load_ultralytics():
    """Import Ultralytics with its settings file in our runtime directory and usage reporting switched off."""
    os.environ.setdefault("YOLO_CONFIG_DIR", str(get_settings().runtime_dir / "ultralytics"))
    Path(os.environ["YOLO_CONFIG_DIR"]).mkdir(parents=True, exist_ok=True)
    import ultralytics

    wanted = {"sync": False, "mlflow": False}  # runs are logged through shared.tracking instead
    if any(ultralytics.settings.get(key) != value for key, value in wanted.items()):
        ultralytics.settings.update(wanted)
    return ultralytics


def resolve_device(requested: str = "auto") -> str:
    import torch

    if requested in ("", "auto"):
        return "cuda:0" if torch.cuda.is_available() else "cpu"
    if requested.startswith("cuda") and not torch.cuda.is_available():
        log.warning("CUDA was requested but is not available. Using the CPU.")
        return "cpu"
    return requested


def pretrained_weights(name: str) -> Path:
    """Local path of an official checkpoint, downloaded on first use into ``models_dir/yolo``."""
    if not _WEIGHTS_NAME.match(name):
        raise ValueError(f"Unknown YOLO model '{name}'. Use an official name such as yolo11n.pt or yolo11s.pt.")
    path = get_settings().models_dir / "yolo" / name
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        load_ultralytics()
        from ultralytics.utils.downloads import attempt_download_asset

        attempt_download_asset(str(path))
        if not path.exists():
            raise RuntimeError(f"The YOLO weights {name} could not be downloaded.")
    return path


def _active_football_detector() -> tuple[Path, str] | None:
    from sqlalchemy.exc import OperationalError

    from shared import registry

    try:
        row = registry.active_version(REGISTRY_NAME)
    except registry.ModelNotTrained:
        return None
    except OperationalError as error:
        log.warning("Model registry not reachable (%s). Using the COCO detector.", type(error).__name__)
        return None
    return registry.artifact_path(row), f"{REGISTRY_NAME} {row.version}"


class YoloDetector:
    """Ultralytics YOLO restricted to people and balls."""

    def __init__(self, model: str | None = None, device: str = "auto", confidence: float = 0.1,
                 image_size: int | None = None) -> None:
        import torch

        ultralytics = load_ultralytics()
        custom = None if model else _active_football_detector()
        if custom:
            path, self.name = custom
        else:
            self.name = model or get_settings().yolo_model
            path = pretrained_weights(self.name)
        self.device = resolve_device(device)
        self.confidence = confidence
        # distant players are about 40 px tall in 1080p. Small inputs lose them, but a CPU cannot afford more
        self.image_size = image_size or (1280 if self.device.startswith("cuda") else 960)
        self._half = self.device.startswith("cuda") and torch.cuda.is_available()
        self._model = ultralytics.YOLO(str(path))
        self._kinds = {i: KIND_BY_NAME[n.lower()] for i, n in self._model.names.items() if n.lower() in KIND_BY_NAME}
        self.knows_roles = REFEREE in self._kinds.values()
        if PLAYER not in self._kinds.values():
            raise RuntimeError(f"Detector {self.name} has no person or player class.")

    def detect(self, frame: np.ndarray, region: tuple[int, int, int, int] | None = None) -> Detections:
        """``region`` limits the search to a crop, which shows distant players at a higher resolution."""
        x0, y0 = 0, 0
        if region is not None:
            height, width = frame.shape[:2]
            x0, y0 = max(0, region[0]), max(0, region[1])
            frame = frame[y0:min(height, region[3]), x0:min(width, region[2])]
        if min(frame.shape[:2]) < 32:
            return Detections.empty()
        extra = {"half": True} if self._half else {}
        result = self._model.predict(frame, conf=self.confidence, iou=0.6, imgsz=self.image_size, device=self.device,
                                     classes=list(self._kinds), agnostic_nms=False, max_det=120, verbose=False, **extra)[0]
        boxes = result.boxes.xyxy.cpu().numpy().astype(np.float32).reshape(-1, 4)
        boxes += np.array([x0, y0, x0, y0], dtype=np.float32)
        classes = result.boxes.cls.cpu().numpy().astype(int)
        return Detections(boxes, result.boxes.conf.cpu().numpy().astype(np.float32),
                          np.array([self._kinds[c] for c in classes], dtype=int))
