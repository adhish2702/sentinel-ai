"""ByteTrack with camera-motion compensation, plus a pass that joins broken tracklets."""

from __future__ import annotations

from dataclasses import dataclass, field
from types import SimpleNamespace

import numpy as np

from computer_vision.detection.detector import PLAYER, Detections, load_ultralytics
from computer_vision.video_processing.camera import transform_points


class _Boxes:
    """The small part of the Ultralytics result interface that BYTETracker reads."""

    def __init__(self, xyxy: np.ndarray, conf: np.ndarray, cls: np.ndarray) -> None:
        self.xyxy, self.conf, self.cls = xyxy, conf, cls

    @property
    def xywh(self) -> np.ndarray:
        out = self.xyxy.copy()
        out[:, 2:] = self.xyxy[:, 2:] - self.xyxy[:, :2]
        out[:, :2] = (self.xyxy[:, :2] + self.xyxy[:, 2:]) / 2
        return out

    def __getitem__(self, index) -> _Boxes:
        return _Boxes(self.xyxy[index], self.conf[index], self.cls[index])

    def __len__(self) -> int:
        return len(self.xyxy)


class PlayerTracker:
    """Wraps ``ultralytics.trackers.BYTETracker``. Predicted positions are moved with the camera first."""

    def __init__(self, fps: float, confidence: float = 0.25, max_gap_seconds: float = 1.2) -> None:
        load_ultralytics()
        from ultralytics.trackers.byte_tracker import BYTETracker, multi_gmc

        class CompensatedByteTracker(BYTETracker):
            warp: np.ndarray | None = None

            def _pre_first_associate(self, strack_pool, unconfirmed, img, results_high) -> None:
                if self.warp is not None:
                    multi_gmc(strack_pool, self.warp)
                    multi_gmc(unconfirmed, self.warp)

        self._tracker = CompensatedByteTracker(SimpleNamespace(
            track_high_thresh=confidence, track_low_thresh=min(0.1, confidence / 2), new_track_thresh=confidence,
            track_buffer=max(8, round(fps * max_gap_seconds)), match_thresh=0.85, fuse_score=True))

    def update(self, detections: Detections, camera_step: np.ndarray | None = None) -> list[tuple[int, int]]:
        """Return ``(track id, detection index)`` pairs for this frame."""
        if camera_step is not None:
            # between two frames the perspective terms are negligible, and ByteTrack's filter needs an affine map
            self._tracker.warp = (camera_step / camera_step[2, 2])[:2]
        boxes = _Boxes(detections.boxes.astype(np.float32), detections.confidence, detections.kind.astype(np.float32))
        rows = self._tracker.update(boxes)
        if len(rows) == 0:
            return []
        # tracks predicted through a gap keep their last index, so only accept matches made in this frame
        return [(int(row[4]), int(row[7])) for row in rows if int(row[7]) < len(detections)]


@dataclass
class Track:
    """One person. ``ground`` is the foot point in first-frame coordinates, i.e. with camera motion removed."""

    id: int
    frames: list[int] = field(default_factory=list)  # processed-frame numbers
    boxes: list[np.ndarray] = field(default_factory=list)
    confidence: list[float] = field(default_factory=list)
    kinds: list[int] = field(default_factory=list)
    ground: list[np.ndarray] = field(default_factory=list)
    colours: list[np.ndarray] = field(default_factory=list)
    team: int | None = None

    def add(self, frame: int, box: np.ndarray, confidence: float, kind: int, to_first: np.ndarray) -> None:
        foot = np.array([(box[0] + box[2]) / 2, box[3]])
        self.frames.append(frame)
        self.boxes.append(np.asarray(box, dtype=float))
        self.confidence.append(float(confidence))
        self.kinds.append(int(kind))
        self.ground.append(transform_points(to_first, foot)[0])

    @property
    def height(self) -> float:
        return float(np.median([b[3] - b[1] for b in self.boxes]))

    @property
    def role(self) -> int:
        """Most frequent detector class (always "player" with COCO weights)."""
        return int(np.bincount(self.kinds).argmax()) if self.kinds else PLAYER

    def colour(self) -> np.ndarray | None:
        return np.median(np.array(self.colours), axis=0) if self.colours else None

    def velocity(self, end: bool, span: int) -> np.ndarray:
        """Average movement per processed frame over the last (or first) ``span`` frames."""
        points, frames = np.array(self.ground), np.array(self.frames)
        chosen = frames >= frames[-1] - span if end else frames <= frames[0] + span
        if chosen.sum() < 3:
            return np.zeros(2)
        t = frames[chosen] - frames[chosen].mean()
        return (points[chosen] * t[:, None]).sum(axis=0) / (t**2).sum()

    def absorb(self, other: Track) -> None:
        for name in ("frames", "boxes", "confidence", "kinds", "ground", "colours"):
            getattr(self, name).extend(getattr(other, name))


def _colour_gap(a: Track, b: Track) -> float:
    ca, cb = a.colour(), b.colour()
    return 0.0 if ca is None or cb is None else float(np.linalg.norm(ca - cb))


def stitch_tracks(tracks: list[Track], fps: float, max_gap_seconds: float = 2.0, max_colour_gap: float = 28.0) -> list[Track]:
    """Join a track that ends with one that starts soon after, close to where the first was heading.

    Occlusions and missed detections cut one player into several ids. The search runs in camera-free
    coordinates and refuses pairs whose kit colours differ, so it does not join opponents.
    """
    tracks = sorted(tracks, key=lambda t: t.frames[0])
    span, candidates = max(3, round(fps * 0.6)), []
    for i, first in enumerate(tracks):
        for j, second in enumerate(tracks):
            gap = second.frames[0] - first.frames[-1]
            if i == j or gap <= 0 or gap > fps * max_gap_seconds:
                continue
            size = (first.height + second.height) / 2
            if not 0.6 < first.height / second.height < 1.6 or _colour_gap(first, second) > max_colour_gap:
                continue
            forward = first.ground[-1] + first.velocity(True, span) * gap
            backward = second.ground[0] - second.velocity(False, span) * gap
            miss = min(np.linalg.norm(forward - second.ground[0]), np.linalg.norm(backward - first.ground[-1]),
                       np.linalg.norm(second.ground[0] - first.ground[-1])) / size
            # allowed miss, in body heights, grows with the time out of sight
            if miss < 0.45 + 0.55 * gap / fps:
                candidates.append((miss + 0.3 * gap / fps, i, j))
    following, preceding = {}, {}
    for _, i, j in sorted(candidates):
        if i not in following and j not in preceding:
            following[i], preceding[j] = j, i
    out = []
    for i, track in enumerate(tracks):
        if i in preceding:
            continue
        while i in following:
            i = following[i]
            track.absorb(tracks[i])
        out.append(track)
    return out
