"""Optional manual calibration: at least four image points with known pitch positions give metres."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

import cv2
import numpy as np

PITCH_LENGTH_M, PITCH_WIDTH_M = 105.0, 68.0
MAX_MEAN_ERROR_M = 2.0


@dataclass(frozen=True)
class Calibration:
    """``matrix`` maps source pixels of the first analysed frame to metres (0..105, 0..68)."""

    matrix: np.ndarray
    mean_error_m: float
    points: int

    def to_pitch(self, image_points: np.ndarray) -> np.ndarray:
        points = np.asarray(image_points, dtype=np.float64).reshape(-1, 1, 2)
        return cv2.perspectiveTransform(points, self.matrix).reshape(-1, 2)

    def to_image(self, pitch_points: np.ndarray) -> np.ndarray:
        points = np.asarray(pitch_points, dtype=np.float64).reshape(-1, 1, 2)
        return cv2.perspectiveTransform(points, np.linalg.inv(self.matrix)).reshape(-1, 2)


def _largest_triangle_share(points: np.ndarray) -> float:
    """Area of the convex hull relative to the bounding square: near zero when points are on one line."""
    hull = cv2.convexHull(points.astype(np.float32))
    span = max(np.ptp(points[:, 0]), np.ptp(points[:, 1]), 1e-9)
    return float(cv2.contourArea(hull) / span**2)


def fit_calibration(pairs: Sequence[Sequence[Sequence[float]]]) -> Calibration:
    """``pairs`` is ``[((image x, image y), (pitch x, pitch y)), ...]``, pixels to metres.

    Raises ``ValueError`` with a message for the user when the points cannot define a usable mapping.
    """
    try:
        array = np.asarray(pairs, dtype=np.float64).reshape(len(pairs), 2, 2)
    except (TypeError, ValueError) as error:
        raise ValueError("Calibration needs pairs of an image point and a pitch point.") from error
    if len(array) < 4:
        raise ValueError("Calibration needs at least four point pairs.")
    if not np.isfinite(array).all():
        raise ValueError("Calibration points must be finite numbers.")
    image, pitch = array[:, 0], array[:, 1]
    if (pitch < -1).any() or (pitch[:, 0] > PITCH_LENGTH_M + 1).any() or (pitch[:, 1] > PITCH_WIDTH_M + 1).any():
        raise ValueError(f"Pitch points must lie on a {PITCH_LENGTH_M:.0f} x {PITCH_WIDTH_M:.0f} m pitch.")
    if _largest_triangle_share(image) < 0.005 or _largest_triangle_share(pitch) < 0.005:
        raise ValueError("Calibration points are almost on one line. Choose points that span an area.")
    matrix, _ = cv2.findHomography(image, pitch, 0)
    if matrix is None or abs(np.linalg.det(matrix)) < 1e-12:
        raise ValueError("Calibration points do not define a usable mapping.")
    # every calibration point must be on the same side of the horizon, otherwise the mapping folds over
    side = image @ matrix[2, :2] + matrix[2, 2]
    if not ((side > 0).all() or (side < 0).all()):
        raise ValueError("Calibration points contradict each other. Check that every pair matches.")
    calibration = Calibration(matrix, 0.0, len(array))
    error = float(np.linalg.norm(calibration.to_pitch(image) - pitch, axis=1).mean())
    if error > MAX_MEAN_ERROR_M:
        raise ValueError(f"Calibration points disagree by {error:.1f} m on average. Check that every pair matches.")
    return Calibration(matrix, error, len(array))
