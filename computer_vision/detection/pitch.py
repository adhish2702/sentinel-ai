"""Find the visible grass, so that crowd, bench and stand detections can be dropped."""

from __future__ import annotations

from dataclasses import dataclass

import cv2
import numpy as np

_WORK_WIDTH = 480
_MIN_SHARE = 0.10  # below this share of the frame the green area is not trusted as a pitch


@dataclass(frozen=True)
class PitchRegion:
    """Convex outline of the grass in source pixels, and the grass colour in Lab."""

    outline: np.ndarray  # (n, 2) float32
    share: float  # share of the frame
    lab_mean: np.ndarray
    lab_std: np.ndarray

    @property
    def bounds(self) -> tuple[int, int, int, int]:
        x1, y1 = self.outline.min(axis=0)
        x2, y2 = self.outline.max(axis=0)
        return int(x1), int(y1), int(np.ceil(x2)), int(np.ceil(y2))

    def contains(self, points: np.ndarray, tolerance: float = 0.0) -> np.ndarray:
        """True where a point is on the grass, or outside it by at most ``tolerance`` pixels."""
        contour = self.outline.reshape(-1, 1, 2)
        return np.array([cv2.pointPolygonTest(contour, (float(x), float(y)), True) >= -tolerance
                         for x, y in np.asarray(points, dtype=float).reshape(-1, 2)], dtype=bool)


def find_pitch(frame: np.ndarray) -> PitchRegion | None:
    """The largest grass-coloured area, or None when the frame shows no usable pitch (close-up, stands)."""
    scale = min(1.0, _WORK_WIDTH / frame.shape[1])
    small = cv2.resize(frame, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
    hsv = cv2.cvtColor(small, cv2.COLOR_BGR2HSV)
    green = cv2.inRange(hsv, (28, 45, 25), (92, 255, 255))
    if green.mean() / 255 < _MIN_SHARE:
        return None
    # floodlights, shade and grass type shift the hue, so keep a band around this frame's own peak
    histogram = cv2.calcHist([hsv], [0], green, [180], [0, 180]).ravel()
    peak = int(np.convolve(histogram, np.ones(7) / 7, mode="same").argmax())
    band = cv2.inRange(hsv, (max(20, peak - 14), 45, 25), (min(100, peak + 14), 255, 255))
    band = cv2.morphologyEx(band, cv2.MORPH_OPEN, np.ones((5, 5), np.uint8))
    band = cv2.morphologyEx(band, cv2.MORPH_CLOSE, np.ones((13, 13), np.uint8))
    count, labels, stats, _ = cv2.connectedComponentsWithStats(band)
    if count < 2:
        return None
    largest = 1 + int(stats[1:, cv2.CC_STAT_AREA].argmax())
    share = float(stats[largest, cv2.CC_STAT_AREA] / band.size)
    if share < _MIN_SHARE:
        return None
    component = (labels == largest).astype(np.uint8)
    contours, _ = cv2.findContours(component, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    # a pitch in perspective, cut by the frame, is always convex. The hull also bridges players on its edge
    hull = cv2.convexHull(max(contours, key=cv2.contourArea)).reshape(-1, 2).astype(np.float32)
    lab = cv2.cvtColor(small, cv2.COLOR_BGR2LAB)[component.astype(bool)].astype(np.float32)
    return PitchRegion(outline=hull / scale, share=share, lab_mean=lab.mean(axis=0), lab_std=lab.std(axis=0) + 1e-3)
