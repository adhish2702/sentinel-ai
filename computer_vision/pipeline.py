"""Video analysis: detect, track, assign teams, measure movement, render an annotated copy.

The clip is read twice. The first pass detects and tracks; teams and joined ids are only known at its end.
The second pass draws them, so colours and ids never change inside the output video.
"""

from __future__ import annotations

import logging
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from pathlib import Path

import cv2
import numpy as np

from computer_vision.detection.detector import BALL, GOALKEEPER, REFEREE, Detections, Detector, YoloDetector
from computer_vision.detection.pitch import PitchRegion, find_pitch
from computer_vision.tracking.homography import (
    PITCH_LENGTH_M,
    PITCH_WIDTH_M,
    Calibration,
    fit_calibration,
)
from computer_vision.tracking.teams import assign_teams, torso_colour
from computer_vision.tracking.tracker import PlayerTracker, Track, stitch_tracks
from computer_vision.video_processing.camera import CameraMotion, transform_points
from computer_vision.video_processing.reader import iter_frames, probe_video
from computer_vision.video_processing.writer import VideoWriter
from computer_vision.visualization import draw
from shared.config import get_settings

__all__ = ["AnalysisCancelled", "VideoOptions", "analyse_video", "probe_video"]

log = logging.getLogger("sentinel.cv.pipeline")

GRID_X, GRID_Y = 12, 8
MAX_PATH_POINTS = 300
MAX_TIMELINE_POINTS = 300
MAX_SPEED_MPS = 12.0  # faster steps are tracking errors, not sprints
OUTPUT_MAX_WIDTH = 1920


class AnalysisCancelled(RuntimeError):
    """``should_cancel`` returned True. Partial output files have been removed."""


@dataclass
class VideoOptions:
    max_frames: int | None = None  # processed frames; default from settings
    frame_stride: int | None = None  # None: chosen so that about 25 frames per second are analysed
    confidence: float = 0.25  # needed to start a track; weaker detections can only continue one
    model: str | None = None  # official YOLO checkpoint name; None: fine-tuned model if active, else settings
    device: str | None = None  # auto | cpu | cuda:0
    image_size: int | None = None  # detector input size; None: 1280 on a GPU, 960 on a CPU
    # [((image x, image y), (pitch x, pitch y)), ...]: pixels of the first frame to metres on a 105 x 68 pitch
    calibration: Sequence[Sequence[Sequence[float]]] | None = None
    compensate_camera: bool = True

    def validate(self) -> None:
        if not 0.05 <= self.confidence <= 0.95:
            raise ValueError("confidence must be between 0.05 and 0.95.")
        if self.frame_stride is not None and not 1 <= self.frame_stride <= 30:
            raise ValueError("frame_stride must be between 1 and 30.")
        if self.max_frames is not None and self.max_frames < 2:
            raise ValueError("max_frames must be at least 2.")
        if self.image_size is not None and not 320 <= self.image_size <= 2560:
            raise ValueError("image_size must be between 320 and 2560.")


@dataclass
class _Pass:
    """Everything the first pass learns about the clip."""

    frames: int = 0
    source_index: list[int] = field(default_factory=list)
    to_first: list[np.ndarray] = field(default_factory=list)
    people: list[int] = field(default_factory=list)
    ball: dict[int, np.ndarray] = field(default_factory=dict)  # frame -> centre in source pixels
    tracks: dict[int, Track] = field(default_factory=dict)
    without_pitch: int = 0
    camera_failures: int = 0
    scene_cuts: int = 0


class _BallSelector:
    """At most one ball per frame: the most confident candidate that the last position makes possible."""

    def __init__(self, fps: float) -> None:
        self.fps = fps
        self.last: tuple[int, np.ndarray] | None = None

    def pick(self, frame: int, found: Detections, people: Detections, pitch: PitchRegion | None,
             to_first: np.ndarray) -> np.ndarray | None:
        if not len(found) or not len(people):
            return None
        body = float(np.median(people.boxes[:, 3] - people.boxes[:, 1]))
        size = np.max(found.boxes[:, 2:] - found.boxes[:, :2], axis=1)
        keep = (size < 0.45 * body) & (size > 0.03 * body)
        if pitch is not None:
            keep &= pitch.contains(found.centres, tolerance=0.3 * body)
        best, best_score = None, 0.0
        for centre, confidence in zip(found.centres[keep], found.confidence[keep], strict=True):
            score = float(confidence)
            if self.last is not None:
                gap = frame - self.last[0]
                moved = np.linalg.norm(transform_points(to_first, centre)[0] - self.last[1])
                # a hard shot covers roughly 17 body heights per second
                if gap <= self.fps and moved > body * (1.0 + 17 * gap / self.fps):
                    score *= 0.3
            if score > best_score:
                best, best_score = centre, score
        if best is None or best_score < 0.1:
            return None
        self.last = (frame, transform_points(to_first, best)[0])
        return best


def _padded(region: PitchRegion, height: int, width: int) -> tuple[int, int, int, int]:
    """Search area: the grass plus head room for players on the far touchline."""
    x1, y1, x2, y2 = region.bounds
    return max(0, x1 - 10), max(0, y1 - int(0.07 * height)), min(width, x2 + 10), min(height, y2 + 10)


def _first_pass(source: Path, options: VideoOptions, stride: int, limit: int, fps: float, detector: Detector,
                report: Callable[[int], None], should_cancel: Callable[[], bool]) -> _Pass:
    out = _Pass()
    tracker = PlayerTracker(fps, options.confidence)
    camera = CameraMotion(options.compensate_camera)
    ball = _BallSelector(fps)
    colour_every = max(1, round(fps / 6))
    for index, frame in iter_frames(source, stride, limit):
        if should_cancel():
            raise AnalysisCancelled("The analysis was cancelled.")
        height, width = frame.shape[:2]
        pitch = find_pitch(frame)
        found = detector.detect(frame, _padded(pitch, height, width) if pitch else None)
        is_ball = found.kind == BALL
        people, balls = found.select(~is_ball), found.select(is_ball)
        if pitch is None:
            out.without_pitch += 1
        elif len(people):
            tall = people.boxes[:, 3] - people.boxes[:, 1]
            people = people.select(pitch.contains(people.feet, tolerance=0.15 * float(np.median(tall))))
        step = camera.update(frame, np.vstack([people.boxes, balls.boxes]))  # a rolling ball looks like a slow pan
        number = out.frames
        for track_id, i in tracker.update(people, step):
            track = out.tracks.setdefault(track_id, Track(track_id))
            track.add(number, people.boxes[i], people.confidence[i], people.kind[i], camera.to_first)
            if len(track.frames) % colour_every == 1 or colour_every == 1:
                colour = torso_colour(frame, people.boxes[i], pitch)
                if colour is not None:
                    track.colours.append(colour)
        position = ball.pick(number, balls, people, pitch, camera.to_first)
        if position is not None:
            out.ball[number] = position
        out.source_index.append(index)
        out.to_first.append(camera.to_first.copy())
        out.people.append(len(people))
        out.frames += 1
        report(out.frames)
    out.camera_failures, out.scene_cuts = camera.failures, camera.scene_cuts
    return out


def _smooth(values: np.ndarray, window: int) -> np.ndarray:
    """Centred moving average. Near the ends the window gets narrower but stays centred: a one-sided
    window would pull both ends inwards and make every path too short."""
    if window < 3 or len(values) < 3:
        return values
    index = np.arange(len(values))
    half = np.minimum(window // 2, np.minimum(index, index[::-1]))
    total = np.vstack([np.zeros(values.shape[1]), np.cumsum(values, axis=0)])
    return (total[index + half + 1] - total[index - half]) / (2 * half + 1)[:, None]


def _movement(track: Track, fps: float, project: Callable[[np.ndarray], np.ndarray]) -> tuple[np.ndarray, np.ndarray]:
    """``(frame numbers, smoothed positions)``. Detector jitter would otherwise count as running."""
    frames = np.array(track.frames)
    dense = np.arange(frames[0], frames[-1] + 1)
    ground = np.array(track.ground)
    filled = np.column_stack([np.interp(dense, frames, ground[:, c]) for c in (0, 1)])
    return dense, project(_smooth(filled, max(3, round(fps * 0.6))))


def _distance(points: np.ndarray, fps: float, max_speed: float | None) -> float:
    hop = max(1, round(fps * 0.4))
    chosen = np.unique(np.append(np.arange(0, len(points), hop), len(points) - 1))  # the last step may be shorter
    steps = np.linalg.norm(np.diff(points[chosen], axis=0), axis=1)
    if max_speed is not None:
        steps = steps[steps <= max_speed * np.diff(chosen) / fps]
    return float(steps.sum())


def _heatmap(points: np.ndarray, area: tuple[float, float, float, float]) -> np.ndarray:
    x1, y1, x2, y2 = area
    grid, _, _ = np.histogram2d(points[:, 0], points[:, 1], bins=(GRID_X, GRID_Y), range=((x1, x2), (y1, y2)))
    return grid


def _normalised(grid: np.ndarray) -> list[list[float]]:
    total = grid.sum()
    return np.round(grid / total if total else grid, 5).tolist()


def _keep_track(track: Track, fps: float) -> bool:
    """Drop flickers: shorter than half a second, or seen in few of the frames they span."""
    span = track.frames[-1] - track.frames[0] + 1
    return len(track.frames) >= max(5, round(0.5 * fps)) and len(track.frames) / span > 0.3


def _limitations(options: VideoOptions, info: dict, state: _Pass, stride: int, teams: list[dict],
                 calibration: Calibration | None, detector: Detector) -> list[str]:
    notes = ["Track ids are anonymous and are not player identities.",
             "A player who is hidden or leaves the picture can come back under a new id, so there can be more tracks than players."]
    if calibration is None:
        notes.append("Without calibration points, positions are relative to the picture and are not metres. "
                     "Movement far from the camera looks shorter than movement close to it.")
    else:
        notes.append(f"Metres come from {calibration.points} calibration points marked by hand "
                     f"(average error {calibration.mean_error_m:.1f} m on those points). Errors grow away from them.")
    if not detector.knows_roles:
        notes.append("The detector knows people, not football roles. Referees, coaches and goalkeepers are only separated "
                     "when their clothing differs from both kits.")
    if not teams:
        notes.append("Two kits could not be told apart in this clip, so no teams were assigned.")
    seen = 100 * len(state.ball) / max(1, state.frames)
    if seen < 60:
        notes.append(f"The ball was found in {seen:.0f}% of the frames. It is small and often hidden, and gaps are not filled in.")
    if state.without_pitch > 0.05 * state.frames:
        notes.append(f"No pitch was recognised in {100 * state.without_pitch / state.frames:.0f}% of the frames. "
                     "People outside the pitch may be counted there.")
    if state.camera_failures > 0.05 * state.frames:
        notes.append("Camera movement could not be measured in part of the clip, so some movement there is camera movement.")
    if state.scene_cuts:
        notes.append(f"The clip contains {state.scene_cuts} cut(s). Positions before and after a cut are not comparable.")
    if state.source_index and state.source_index[-1] + stride < info["frames"] - 1:
        notes.append(f"Only the first {(state.source_index[-1] + 1) / info['fps']:.0f} seconds were analysed (frame limit).")
    return notes


def analyse_video(source: Path, out_dir: Path, options: VideoOptions | None = None,
                  on_progress: Callable[[float, str], None] | None = None,
                  should_cancel: Callable[[], bool] | None = None, *, detector: Detector | None = None) -> dict:
    """Analyse ``source``, write the annotated video and a thumbnail to ``out_dir``, return ``VideoResult``.

    Raises ``ValueError`` for unusable input (message is safe to show) and ``AnalysisCancelled``.
    """
    started = time.perf_counter()
    options = options or VideoOptions()
    options.validate()
    progress = on_progress or (lambda fraction, stage: None)
    cancelled = should_cancel or (lambda: False)
    source, out_dir = Path(source), Path(out_dir)
    settings = get_settings()

    progress(0.0, "Checking the video")
    info = probe_video(source)
    calibration = fit_calibration(options.calibration) if options.calibration else None
    stride = options.frame_stride or max(1, round(info["fps"] / 25))
    limit = options.max_frames or settings.cv_max_frames
    expected = max(1, min(limit, (info["frames"] + stride - 1) // stride))
    fps = info["fps"] / stride
    out_dir.mkdir(parents=True, exist_ok=True)

    progress(0.01, "Loading the detector")
    detector = detector or YoloDetector(options.model, options.device or settings.cv_device,
                                        confidence=min(0.1, options.confidence / 2), image_size=options.image_size)
    every = max(1, expected // 100)

    def report(done: int) -> None:
        if done % every == 0:
            progress(0.03 + 0.67 * min(1.0, done / expected), f"Detecting and tracking ({done} of {expected} frames)")

    state = _first_pass(source, options, stride, limit, fps, detector, report, cancelled)
    if state.frames < 2:
        raise ValueError("The video contains too few readable frames.")

    progress(0.71, "Assigning teams")
    tracks = [t for t in stitch_tracks(list(state.tracks.values()), fps) if _keep_track(t, fps)]
    tracks.sort(key=lambda t: (t.frames[0], -len(t.frames)))
    for number, track in enumerate(tracks, 1):
        track.id = number
    officials = {t.id for t in tracks if t.role in (REFEREE, GOALKEEPER)}
    teams = assign_teams(tracks, skip=officials)

    result = _measure(info, state, tracks, teams, fps, calibration)
    video_name, thumbnail_name = _render(source, out_dir, stride, fps, state, tracks, teams, calibration, progress, cancelled)
    seconds = time.perf_counter() - started
    result["processing"] = {
        "model": detector.name, "device": detector.device, "tracker": "bytetrack", "frames_processed": state.frames,
        "frame_stride": stride, "seconds": round(seconds, 2), "fps": round(state.frames / seconds, 2),
        "camera_compensation": options.compensate_camera,
    }
    result["files"] = {"annotated": video_name, "thumbnail": thumbnail_name}
    result["limitations"] = _limitations(options, info, state, stride, teams, calibration, detector)
    progress(1.0, "Finished")
    return result


def _measure(info: dict, state: _Pass, tracks: list[Track], teams: list[dict], fps: float,
             calibration: Calibration | None) -> dict:
    """Paths, distances and heatmaps. Metres with a calibration, otherwise relative to the picture."""
    width = info["width"]
    project = calibration.to_pitch if calibration else (lambda points: points)
    moves = {t.id: _movement(t, fps, project) for t in tracks}
    ball_frames = sorted(state.ball)
    ball = np.array([transform_points(state.to_first[f], state.ball[f])[0] for f in ball_frames]).reshape(-1, 2)
    if calibration and len(ball):
        ball = calibration.to_pitch(ball)

    if calibration:
        area = (0.0, 0.0, PITCH_LENGTH_M, PITCH_WIDTH_M)
        coordinates = {"space": "pitch", "units": "metres", "distance_units": "metres",
                       "x_range": [0, PITCH_LENGTH_M], "y_range": [0, PITCH_WIDTH_M],
                       "aspect": round(PITCH_LENGTH_M / PITCH_WIDTH_M, 4),
                       "note": "Metres on a 105 x 68 m pitch, from the calibration points supplied with this clip."}
    else:
        everything = np.vstack([p for _, p in moves.values()]) if moves else np.array([[0.0, 0.0], [width, info["height"]]])
        low, high = everything.min(axis=0), everything.max(axis=0)
        margin = 0.04 * np.maximum(high - low, 1.0)
        low, high = low - margin, high + margin
        area = (low[0], low[1], high[0], high[1])
        coordinates = {"space": "image", "units": "normalised frame units", "distance_units": "frame widths",
                       "x_range": [0, 1], "y_range": [0, 1],
                       "aspect": round(float((high[0] - low[0]) / (high[1] - low[1])), 4),
                       "note": "0 to 1 across the part of the picture where players moved, with camera movement removed. "
                               "This is a perspective view, not a pitch map, and distances are in frame widths, not metres."}

    span = np.array([area[2] - area[0], area[3] - area[1]])

    def present(points: np.ndarray) -> np.ndarray:
        return points if calibration else (points - np.array(area[:2])) / span

    hop = max(1, round(fps / 5), int(np.ceil(state.frames / MAX_PATH_POINTS)))
    rows, team_grids = [], {t["id"]: np.zeros((GRID_X, GRID_Y)) for t in teams}
    for track in tracks:
        frames, points = moves[track.id]
        grid = _heatmap(points, area)
        if track.team is not None:
            team_grids[track.team] += grid
        distance = _distance(points, fps, MAX_SPEED_MPS if calibration else None)
        chosen = np.unique(np.append(np.arange(0, len(frames), hop), len(frames) - 1))
        shown = present(points[chosen])
        rows.append({
            "id": track.id, "team": track.team, "frames": len(track.frames),
            "first_seconds": round(track.frames[0] / fps, 2), "last_seconds": round(track.frames[-1] / fps, 2),
            "mean_confidence": round(float(np.mean(track.confidence)), 3),
            "distance": round(distance if calibration else distance / width, 3 if not calibration else 1),
            "path": [[round(float(f / fps), 2), round(float(x), 4), round(float(y), 4)]
                     for f, (x, y) in zip(frames[chosen], shown, strict=True)],
            "heatmap": _normalised(grid),
        })
    ball_shown = present(ball) if len(ball) else ball
    ball_hop = max(1, int(np.ceil(len(ball_frames) / (2 * MAX_PATH_POINTS))))
    bucket = max(1, int(np.ceil(state.frames / MAX_TIMELINE_POINTS)))
    return {
        "video": info,
        "summary": {"tracks": len(tracks), "mean_players_per_frame": round(float(np.mean(state.people)), 1),
                    "ball_detected_pct": round(100 * len(state.ball) / state.frames, 1)},
        "teams": teams,
        "tracks": rows,
        "ball_path": [[round(float(f / fps), 2), round(float(x), 4), round(float(y), 4)]
                      for f, (x, y) in list(zip(ball_frames, ball_shown, strict=True))[::ball_hop]],
        "team_heatmaps": {str(k): _normalised(g) for k, g in team_grids.items()},
        "coordinates": coordinates,
        "detections_timeline": [
            {"t": round(i / fps, 2), "players": round(float(np.mean(state.people[i:i + bucket]))),
             "ball": any(f in state.ball for f in range(i, min(i + bucket, state.frames)))}
            for i in range(0, state.frames, bucket)],
    }


def _render(source: Path, out_dir: Path, stride: int, fps: float, state: _Pass, tracks: list[Track], teams: list[dict],
            calibration: Calibration | None, progress: Callable[[float, str], None],
            cancelled: Callable[[], bool]) -> tuple[str, str]:
    colours = {t["id"]: draw.hex_to_bgr(t["color"]) for t in teams}
    present: dict[int, list[tuple[Track, int]]] = {}
    for track in tracks:
        for position, frame_number in enumerate(track.frames):
            present.setdefault(frame_number, []).append((track, position))
    busiest = max(range(state.frames), key=lambda f: (len(present.get(f, [])), f in state.ball))
    trail = max(2, round(1.6 * fps))
    every = max(1, state.frames // 50)
    writer, mini, thumbnail = None, None, None
    try:
        for number, (_, frame) in enumerate(iter_frames(source, stride, state.frames)):
            if cancelled():
                raise AnalysisCancelled("The analysis was cancelled.")
            shrink = min(1.0, OUTPUT_MAX_WIDTH / frame.shape[1])
            if shrink < 1.0:
                frame = cv2.resize(frame, None, fx=shrink, fy=shrink, interpolation=cv2.INTER_AREA)
            scale = max(0.6, frame.shape[1] / 1280)
            if writer is None:
                writer = VideoWriter(out_dir, "annotated", fps, (frame.shape[1], frame.shape[0]))
                mini = draw.MiniPitch(frame.shape[1]) if calibration else None
            from_first = np.linalg.inv(state.to_first[number])
            here = present.get(number, [])
            for track, position in here:
                colour = colours.get(track.team, draw.NEUTRAL)
                recent = [track.ground[i] for i in range(max(0, position - trail), position + 1)
                          if track.frames[i] >= number - trail]
                if len(recent) > 2:
                    points = _smooth(np.array(recent), 5)
                    draw.draw_trail(frame, transform_points(from_first, points) * shrink, colour, scale)
            for track, position in here:
                draw.draw_person(frame, track.boxes[position] * shrink, track.id, colours.get(track.team, draw.NEUTRAL), scale)
            ball = state.ball.get(number)
            if ball is not None:
                draw.draw_ball(frame, ball * shrink, scale)
            draw.draw_legend(frame, teams, number / fps, len(here), scale)
            if mini is not None:
                spots = calibration.to_pitch(np.array([t.ground[p] for t, p in here])) if here else []
                ball_spot = None if ball is None else calibration.to_pitch(transform_points(state.to_first[number], ball))[0]
                mini.draw(frame, [(spot, colours.get(t.team, draw.NEUTRAL)) for spot, (t, _) in zip(spots, here, strict=True)],
                          ball_spot)
            writer.write(frame)
            if number == busiest:
                thumbnail = frame.copy()
            if number % every == 0:
                progress(0.73 + 0.25 * number / state.frames, f"Drawing the annotated video ({number} of {state.frames} frames)")
    except BaseException:
        if writer is not None:
            writer.abort()
        raise
    progress(0.98, "Encoding")
    writer.close()
    small = min(1.0, 960 / thumbnail.shape[1])
    thumbnail = cv2.resize(thumbnail, None, fx=small, fy=small, interpolation=cv2.INTER_AREA)
    if not cv2.imwrite(str(out_dir / "thumbnail.jpg"), thumbnail, [cv2.IMWRITE_JPEG_QUALITY, 85]):
        raise RuntimeError("The thumbnail could not be written.")
    return writer.path.name, "thumbnail.jpg"
