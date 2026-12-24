"""Team assignment from kit colours.

Every track gets one colour (median over its torso crops). Tracks are then split into two groups. A track
whose colour fits neither group, typically a referee, goalkeeper or coach, stays without a team.
"""

from __future__ import annotations

import cv2
import numpy as np

from computer_vision.detection.pitch import PitchRegion
from computer_vision.tracking.tracker import Track

_MIN_PIXELS = 25


def torso_colour(frame: np.ndarray, box: np.ndarray, pitch: PitchRegion | None = None) -> np.ndarray | None:
    """Median Lab colour of the shirt, ignoring grass that shows around the body. None if too few pixels."""
    x1, y1, x2, y2 = box
    width, height = x2 - x1, y2 - y1
    left, right = int(x1 + 0.22 * width), int(np.ceil(x2 - 0.22 * width))
    top, bottom = int(y1 + 0.18 * height), int(np.ceil(y1 + 0.50 * height))
    crop = frame[max(0, top):max(0, bottom), max(0, left):max(0, right)]
    if crop.size == 0:
        return None
    lab = cv2.cvtColor(crop, cv2.COLOR_BGR2LAB).reshape(-1, 3).astype(np.float32)
    if pitch is not None:
        # tight around this pitch's own colour, so that a green kit on green grass survives
        distance = np.abs(lab - pitch.lab_mean) / np.maximum(pitch.lab_std, (6.0, 2.5, 2.5))
        kit = lab[distance.max(axis=1) > 2.0]
        if len(kit) >= max(_MIN_PIXELS, 0.15 * len(lab)):
            lab = kit
    return np.median(lab, axis=0) if len(lab) >= _MIN_PIXELS else None


def _scaled(lab: np.ndarray) -> np.ndarray:
    # brightness changes with floodlights and shadow more than hue does, so it counts for less
    return np.asarray(lab, dtype=float) * np.array([0.45, 1.0, 1.0])


def _to_hex(lab: np.ndarray) -> str:
    pixel = np.clip(np.round(lab), 0, 255).astype(np.uint8).reshape(1, 1, 3)
    blue, green, red = cv2.cvtColor(pixel, cv2.COLOR_LAB2BGR)[0, 0]
    return f"#{red:02x}{green:02x}{blue:02x}"


def assign_teams(tracks: list[Track], skip: set[int] | None = None, min_separation: float = 12.0) -> list[dict]:
    """Set ``track.team`` to 0, 1 or None. Returns ``[{id, color, tracks}]``, empty when kits cannot be told apart.

    ``skip`` holds ids that are known not to belong to an outfield team (from a detector with roles).
    """
    from sklearn.cluster import KMeans

    for track in tracks:
        track.team = None
    usable = [t for t in tracks if t.colour() is not None and t.id not in (skip or set())]
    if len(usable) < 4:
        return []
    raw = np.array([t.colour() for t in usable])
    points = _scaled(raw)
    weights = np.array([min(len(t.frames), 100) for t in usable], dtype=float)

    # more clusters than teams, so that a few odd colours form their own group instead of dragging a team's centre
    k = min(4, len(usable) - 1)
    labels = KMeans(n_clusters=k, n_init=10, random_state=0).fit(points, sample_weight=weights).labels_
    groups = [np.flatnonzero(labels == c) for c in range(k) if (labels == c).any()]
    centre = {i: np.average(points[g], axis=0, weights=weights[g]) for i, g in enumerate(groups)}
    size = {i: float(weights[g].sum()) for i, g in enumerate(groups)}
    # the best pair is large and clearly different in colour
    pairs = [(np.sqrt(size[a] * size[b]) * min(np.linalg.norm(centre[a] - centre[b]), 60.0), a, b)
             for a in centre for b in centre if a < b and np.linalg.norm(centre[a] - centre[b]) >= min_separation]
    if not pairs:
        return []
    _, a, b = max(pairs)
    centres = np.array([centre[a], centre[b]])
    separation = float(np.linalg.norm(centres[0] - centres[1]))
    for _ in range(5):  # refine on the tracks that fit
        distance = np.linalg.norm(points[:, None] - centres[None], axis=2)
        nearest = distance.argmin(axis=1)
        fits = distance.min(axis=1) < 0.45 * separation
        if any(not (fits & (nearest == c)).any() for c in (0, 1)):
            break
        centres = np.array([np.average(points[fits & (nearest == c)], axis=0, weights=weights[fits & (nearest == c)])
                            for c in (0, 1)])
    distance = np.linalg.norm(points[:, None] - centres[None], axis=2)
    nearest = distance.argmin(axis=1)
    fits = distance.min(axis=1) < 0.45 * separation

    members = [np.flatnonzero(fits & (nearest == c)) for c in (0, 1)]
    if any(len(m) == 0 for m in members):
        return []
    # brighter kit first: the same clip always gives the same team numbers
    order = sorted((0, 1), key=lambda c: -float(np.average(raw[members[c]], axis=0, weights=weights[members[c]])[0]))
    teams = []
    for number, c in enumerate(order):
        for i in members[c]:
            usable[i].team = number
        colour = np.average(raw[members[c]], axis=0, weights=weights[members[c]])
        teams.append({"id": number, "color": _to_hex(colour), "tracks": len(members[c])})
    return teams
