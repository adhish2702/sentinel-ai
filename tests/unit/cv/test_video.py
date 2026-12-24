"""Video analysis on drawn scenes, where the right answer is known. No detector weights are needed."""

import cv2
import numpy as np
import pytest

from computer_vision.detection.detector import BALL, PLAYER, Detections, pretrained_weights
from computer_vision.detection.pitch import find_pitch
from computer_vision.pipeline import AnalysisCancelled, VideoOptions, _distance, _smooth, analyse_video
from computer_vision.tracking.homography import fit_calibration
from computer_vision.tracking.teams import assign_teams
from computer_vision.tracking.tracker import Track, stitch_tracks
from computer_vision.video_processing.camera import CameraMotion
from computer_vision.video_processing.reader import iter_frames, probe_video
from computer_vision.video_processing.writer import VideoWriter

W, H, FPS, FRAMES = 640, 360, 25, 60
RED, BLUE, WHITE = (40, 40, 220), (210, 60, 30), (245, 245, 245)
# start x, foot y, pixels per frame, kit
PEOPLE = [(80, 180, 2.0, RED), (90, 250, 1.5, RED), (120, 330, 1.0, RED),
          (560, 170, -2.0, BLUE), (520, 240, -1.0, BLUE), (500, 320, -1.5, BLUE)]
BODY = (18, 44)
CORNERS = [((0, 0), (0, 0)), ((W, 0), (105, 0)), ((W, H), (105, 68)), ((0, H), (0, 68))]


def background() -> np.ndarray:
    rng = np.random.default_rng(1)
    scene = np.full((H, W, 3), (45, 130, 50), np.uint8)
    scene[:90] = cv2.resize(rng.integers(0, 255, (18, 128, 3), np.uint8), (W, 90), interpolation=cv2.INTER_NEAREST)
    for x in range(40, W, 90):
        cv2.line(scene, (x, 100), (x, H), (225, 235, 225), 2)
    return scene


def boxes(frame: int) -> np.ndarray:
    return np.array([[x + v * frame - BODY[0] / 2, y - BODY[1], x + v * frame + BODY[0] / 2, y]
                     for x, y, v, _ in PEOPLE], np.float32)


def ball(frame: int) -> np.ndarray:
    x, y = 300 + 1.2 * frame, 290
    return np.array([[x - 3, y - 3, x + 3, y + 3]], np.float32)


class DrawnScene:
    """Reports the boxes that were drawn, like a perfect detector."""

    name, device, knows_roles = "drawn-scene", "cpu", False

    def __init__(self) -> None:
        self.frame = -1

    def detect(self, frame, region=None) -> Detections:
        self.frame += 1
        people = boxes(self.frame)
        return Detections(np.vstack([people, ball(self.frame)]), np.append(np.full(len(people), 0.9), 0.6).astype(np.float32),
                          np.append(np.full(len(people), PLAYER), BALL))


@pytest.fixture(scope="module")
def clip(tmp_path_factory):
    folder = tmp_path_factory.mktemp("clip")
    scene = background()
    with VideoWriter(folder, "clip", FPS, (W, H), crf=12) as writer:
        for number in range(FRAMES):
            image = scene.copy()
            for (x1, y1, x2, y2), (*_, kit) in zip(boxes(number).astype(int), PEOPLE, strict=True):
                cv2.rectangle(image, (x1, y1), (x2, y2), kit, -1)
            x1, y1, x2, y2 = ball(number)[0].astype(int)
            cv2.rectangle(image, (x1, y1), (x2, y2), WHITE, -1)
            writer.write(image)
    return writer.path


@pytest.fixture(scope="module")
def analysed(clip, tmp_path_factory):
    out = tmp_path_factory.mktemp("out")
    stages: list[float] = []
    result = analyse_video(clip, out, VideoOptions(calibration=CORNERS), lambda share, _: stages.append(share),
                           detector=DrawnScene())
    return result, out, stages


def test_every_person_gets_one_track_and_the_right_side(analysed):
    result, *_ = analysed
    assert result["summary"]["tracks"] == len(PEOPLE)
    assert [team["tracks"] for team in result["teams"]] == [3, 3]
    sides = {}
    for track in result["tracks"]:
        start = track["path"][0][1] / 105 * W
        sides.setdefault(track["team"], set()).add("left" if start < W / 2 else "right")
    assert len(sides) == 2 and all(len(side) == 1 for side in sides.values())


def test_distances_in_metres_match_the_drawn_movement(analysed):
    result, *_ = analysed
    found = sorted(track["distance"] for track in result["tracks"])
    drawn = sorted(abs(v) * (FRAMES - 1) / W * 105 for *_, v, _ in PEOPLE)
    assert found == pytest.approx(drawn, rel=0.02)
    assert result["coordinates"]["space"] == "pitch"


def test_ball_progress_files_and_heatmaps(analysed):
    result, out, stages = analysed
    assert result["summary"]["ball_detected_pct"] == 100
    assert result["summary"]["mean_players_per_frame"] == len(PEOPLE)
    assert stages == sorted(stages) and stages[-1] == 1.0
    annotated = probe_video(out / result["files"]["annotated"])
    assert (annotated["width"], annotated["height"], annotated["frames"]) == (W, H, FRAMES)
    assert (out / result["files"]["thumbnail"]).stat().st_size > 1000
    for grid in result["team_heatmaps"].values():
        assert np.sum(grid) == pytest.approx(1, abs=0.002)
    assert "Track ids are anonymous and are not player identities." in result["limitations"]


def test_without_calibration_nothing_is_called_metres(clip, tmp_path):
    result = analyse_video(clip, tmp_path, VideoOptions(max_frames=30), detector=DrawnScene())
    assert result["coordinates"]["distance_units"] == "frame widths"
    assert result["processing"]["frames_processed"] == 30
    assert any("not metres" in note for note in result["limitations"])
    assert any("Only the first" in note for note in result["limitations"])
    points = np.array([point[1:] for track in result["tracks"] for point in track["path"]])
    assert points.min() >= 0 and points.max() <= 1


def test_cancelling_stops_the_analysis(clip, tmp_path):
    with pytest.raises(AnalysisCancelled):
        analyse_video(clip, tmp_path, VideoOptions(), should_cancel=lambda: True, detector=DrawnScene())
    assert not list(tmp_path.glob("*.mp4"))


def test_smoothing_keeps_steady_movement_and_removes_jitter():
    line = np.column_stack([np.arange(50.0), np.arange(50.0) * 2])
    assert _smooth(line, 15) == pytest.approx(line)
    still = np.random.default_rng(0).normal(0, 1, (200, 2))
    assert _smooth(still, 15)[10:-10].std() < 0.4


def test_distance_counts_the_last_steps_and_drops_impossible_ones():
    line = np.column_stack([np.arange(48) * 0.2, np.zeros(48)])  # 5 metres a second at 25 frames a second
    assert _distance(line, 25, 12.0) == pytest.approx(47 * 0.2)
    jump = line.copy()
    jump[20:, 0] += 60
    assert _distance(jump, 25, 12.0) == pytest.approx(37 * 0.2)


def test_the_pan_of_a_camera_is_measured():
    wide = cv2.GaussianBlur(np.random.default_rng(3).integers(0, 255, (H, W + 200, 3), np.uint8), (0, 0), 2)
    camera = CameraMotion()
    for shift in range(0, 60, 6):
        camera.update(wide[:, shift:shift + W].copy(), np.zeros((0, 4)))
    # a point at the left edge now was 54 pixels further right in the first frame
    assert camera.to_first[0, 2] == pytest.approx(54, abs=1.5)
    assert camera.failures == 0


def test_the_pitch_is_found_and_stands_are_not():
    region = find_pitch(background())
    assert region is not None and region.share > 0.6
    assert region.contains([[320, 250]])[0] and not region.contains([[320, 40]])[0]
    assert find_pitch(np.full((H, W, 3), 128, np.uint8)) is None


def make_track(number: int, start: int, stop: int, x0: float, colour, speed: float = 2.0) -> Track:
    track = Track(number)
    for frame in range(start, stop):
        x = x0 + speed * frame
        track.add(frame, np.array([x, 100, x + 20, 150]), 0.8, PLAYER, np.eye(3))
        track.colours.append(np.array(colour, float))
    return track


def test_a_broken_track_is_joined_but_not_with_an_opponent():
    red, blue = (120, 190, 170), (110, 130, 70)
    assert [t.frames[-1] for t in stitch_tracks([make_track(1, 0, 20, 0, red), make_track(2, 28, 50, 0, red)], FPS)] == [49]
    assert len(stitch_tracks([make_track(1, 0, 20, 0, red), make_track(2, 28, 50, 0, blue)], FPS)) == 2
    assert len(stitch_tracks([make_track(1, 0, 20, 0, red), make_track(2, 28, 50, 400, red)], FPS)) == 2


def test_two_kits_and_a_referee():
    red, blue, black = (120, 190, 170), (110, 130, 70), (15, 128, 128)
    tracks = [make_track(i, 0, 30, i * 50, red) for i in range(5)] + [make_track(5 + i, 0, 30, i * 50, blue) for i in range(5)]
    referee = make_track(10, 0, 30, 700, black)
    teams = assign_teams([*tracks, referee])
    assert [team["tracks"] for team in teams] == [5, 5]
    assert {t.team for t in tracks[:5]} == {0} and {t.team for t in tracks[5:]} == {1} and referee.team is None
    assert assign_teams([make_track(i, 0, 30, i * 50, red) for i in range(8)]) == []


@pytest.mark.parametrize("pairs, message", [
    (CORNERS[:3], "at least four"), ([((i, i), (i, i)) for i in range(4)], "one line"),
    ([*CORNERS[:3], ((0, H), (300, 68))], "pitch"), ([*CORNERS[:3], ((0, float("nan")), (0, 68))], "finite"),
    ([CORNERS[0], (CORNERS[1][0], CORNERS[2][1]), (CORNERS[2][0], CORNERS[1][1]), CORNERS[3]], "contradict|disagree|usable")])
def test_unusable_calibration_is_refused(pairs, message):
    with pytest.raises(ValueError, match=message):
        fit_calibration(pairs)


def test_calibration_works_in_both_directions():
    calibration = fit_calibration(CORNERS)
    assert calibration.to_pitch([[W / 2, H / 2]])[0] == pytest.approx([52.5, 34])
    assert calibration.to_image([[52.5, 34]])[0] == pytest.approx([W / 2, H / 2])


def test_only_real_videos_are_opened(clip, tmp_path):
    info = probe_video(clip)
    assert info == {"width": W, "height": H, "fps": FPS, "frames": FRAMES, "duration_seconds": FRAMES / FPS}
    assert [index for index, _ in iter_frames(clip, stride=20)] == [0, 20, 40]
    fake = tmp_path / "clip.mp4"
    for content, message in ((b"", "empty"), (b"#!/bin/sh\necho hello\n" * 40, "not a supported video"),
                             (b"\x00\x00\x00\x18ftypmp42" + b"\x00" * 600, "opened|no readable")):
        fake.write_bytes(content)
        with pytest.raises(ValueError, match=message):
            probe_video(fake)


@pytest.mark.parametrize("name", ["../secret.pt", "C:/x.pt", "yolo11n.pt/../../x", "http://host/yolo.pt", "yolo11n"])
def test_a_model_name_never_becomes_a_path(name):
    with pytest.raises(ValueError):
        pretrained_weights(name)


@pytest.mark.parametrize("options", [{"confidence": 0.0}, {"frame_stride": 0}, {"max_frames": 1}, {"image_size": 100}])
def test_options_outside_their_range_are_refused(options):
    with pytest.raises(ValueError):
        VideoOptions(**options).validate()
