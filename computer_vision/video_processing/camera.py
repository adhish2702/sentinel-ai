"""Camera-motion estimation, so that a pan does not look like eleven players running.

A camera that rotates or zooms from a fixed spot maps one frame onto the next with a homography. It is
estimated from corners on the static background (stands, lines, boards) with people masked out.
Chaining the steps gives, for every frame, the transform into the coordinates of the first frame.
"""

from __future__ import annotations

import cv2
import numpy as np

WORK_WIDTH = 960
MIN_INLIERS = 25
# LED boards change several times per second without moving. RANSAC treats them as outliers.
_RANSAC_PIXELS = 2.0


def _plausible(step: np.ndarray, width: int, height: int) -> bool:
    """Reject steps that no camera makes between two frames: big scale changes, folding, huge shifts."""
    corners = np.float32([[0, 0], [width, 0], [width, height], [0, height]]).reshape(-1, 1, 2)
    moved = cv2.perspectiveTransform(corners, step).reshape(-1, 2)
    area = cv2.contourArea(moved.astype(np.float32))
    ratio = area / (width * height)
    shift = np.abs(moved - corners.reshape(-1, 2)).max()
    return bool(cv2.isContourConvex(moved.astype(np.float32)) and 0.7 < ratio < 1.4 and shift < 0.35 * width)


class CameraMotion:
    """Feed frames in order. ``update`` returns the 3x3 step from the previous frame to this one."""

    def __init__(self, enabled: bool = True) -> None:
        self.enabled = enabled
        self._gray: np.ndarray | None = None
        self._mask: np.ndarray | None = None
        self.scale = 1.0
        self.to_first = np.eye(3)  # current frame -> first frame, in source pixels
        self.failures = 0
        self.scene_cuts = 0

    def _prepare(self, frame: np.ndarray) -> np.ndarray:
        self.scale = min(1.0, WORK_WIDTH / frame.shape[1])
        small = frame if self.scale == 1.0 else cv2.resize(frame, None, fx=self.scale, fy=self.scale,
                                                           interpolation=cv2.INTER_AREA)
        return cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)

    def _background(self, shape: tuple[int, int], boxes: np.ndarray) -> np.ndarray:
        mask = np.full(shape, 255, np.uint8)
        for x1, y1, x2, y2 in (np.asarray(boxes, dtype=float).reshape(-1, 4) * self.scale):
            cv2.rectangle(mask, (int(x1) - 4, int(y1) - 4), (int(x2) + 4, int(y2) + 4), 0, -1)
        return mask

    def _step(self, gray: np.ndarray) -> np.ndarray | None:
        points = cv2.goodFeaturesToTrack(self._gray, 700, 0.01, 9, mask=self._mask)
        if points is None or len(points) < MIN_INLIERS:
            return None
        moved, status, _ = cv2.calcOpticalFlowPyrLK(self._gray, gray, points, None, winSize=(21, 21), maxLevel=4)
        good = status.ravel() == 1
        source, target = points[good], moved[good]
        if len(source) < MIN_INLIERS:
            return None
        height, width = gray.shape
        homography, inliers = cv2.findHomography(source, target, cv2.RANSAC, _RANSAC_PIXELS)
        if homography is not None and int(inliers.sum()) >= max(MIN_INLIERS, 0.3 * len(source)) \
                and _plausible(homography, width, height):
            return homography
        # fewer usable points: a similarity has 4 unknowns instead of 8 and is harder to break
        affine, inliers = cv2.estimateAffinePartial2D(source, target, method=cv2.RANSAC,
                                                      ransacReprojThreshold=_RANSAC_PIXELS * 1.5)
        if affine is None or int(inliers.sum()) < max(MIN_INLIERS // 2, 0.2 * len(source)):
            return None
        full = np.vstack([affine, [0, 0, 1]])
        return full if _plausible(full, width, height) else None

    def _is_cut(self, gray: np.ndarray) -> bool:
        a = cv2.calcHist([self._gray], [0], None, [32], [0, 256])
        b = cv2.calcHist([gray], [0], None, [32], [0, 256])
        return cv2.compareHist(a, b, cv2.HISTCMP_CORREL) < 0.5

    def update(self, frame: np.ndarray, boxes: np.ndarray) -> np.ndarray:
        """``boxes`` are the people and the ball in this frame (source pixels). They are not background."""
        if not self.enabled:
            return np.eye(3)
        gray = self._prepare(frame)
        step = np.eye(3)
        if self._gray is not None:
            estimated = self._step(gray)
            if estimated is None:
                self.failures += 1
                if self._is_cut(gray):
                    self.scene_cuts += 1
            else:
                up = np.diag([1 / self.scale, 1 / self.scale, 1.0])
                step = up @ estimated @ np.diag([self.scale, self.scale, 1.0])
        self._gray, self._mask = gray, self._background(gray.shape, boxes)
        self.to_first = self.to_first @ np.linalg.inv(step)
        self.to_first /= self.to_first[2, 2]
        return step


def transform_points(matrix: np.ndarray, points: np.ndarray) -> np.ndarray:
    points = np.asarray(points, dtype=np.float64).reshape(-1, 1, 2)
    return cv2.perspectiveTransform(points, matrix).reshape(-1, 2)
