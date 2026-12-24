"""Annotated frames: foot ellipses in team colours, anonymous ids, motion trails, ball marker, mini pitch."""

from __future__ import annotations

import cv2
import numpy as np

from computer_vision.tracking.homography import PITCH_LENGTH_M, PITCH_WIDTH_M, Calibration

NEUTRAL = (205, 205, 205)  # people without a team: referees, goalkeepers, staff, unclear kits
BALL_COLOUR = (60, 220, 255)
_FONT = cv2.FONT_HERSHEY_SIMPLEX


def hex_to_bgr(value: str) -> tuple[int, int, int]:
    red, green, blue = (int(value[i:i + 2], 16) for i in (1, 3, 5))
    return blue, green, red


def _ink(colour: tuple[int, int, int]) -> tuple[int, int, int]:
    """Black or white, whichever reads better on ``colour``."""
    blue, green, red = colour
    return (20, 20, 20) if 0.114 * blue + 0.587 * green + 0.299 * red > 130 else (255, 255, 255)


def draw_person(frame: np.ndarray, box: np.ndarray, track_id: int, colour: tuple[int, int, int], scale: float) -> None:
    x1, y1, x2, y2 = (float(v) for v in box)
    centre = (int((x1 + x2) / 2), int(y2))
    half = max(8, int(0.62 * max(x2 - x1, 0.32 * (y2 - y1))))
    thick = max(1, round(2 * scale))
    for shade, extra in (((25, 25, 25), 2 * thick), (colour, thick)):  # dark rim keeps pale kits visible
        cv2.ellipse(frame, centre, (half, max(3, int(0.35 * half))), 0, -45, 235, shade, extra, cv2.LINE_AA)
    text, size = str(track_id), 0.42 * scale
    (width, height), _ = cv2.getTextSize(text, _FONT, size, thick)
    left, top = centre[0] - width // 2 - 3, centre[1] + int(0.35 * half) + 2
    cv2.rectangle(frame, (left, top), (left + width + 6, top + height + 6), colour, -1)
    cv2.putText(frame, text, (left + 3, top + height + 3), _FONT, size, _ink(colour), max(1, round(scale)), cv2.LINE_AA)


def draw_trail(frame: np.ndarray, points: np.ndarray, colour: tuple[int, int, int], scale: float) -> None:
    """``points`` are recent ground positions already projected into this frame, oldest first."""
    limit = 4 * max(frame.shape)
    points = points[np.isfinite(points).all(axis=1) & (np.abs(points) < limit).all(axis=1)]
    for i in range(1, len(points)):
        weight = i / len(points)  # fades out towards the past
        faded = tuple(int(c * weight + 60 * (1 - weight)) for c in colour)
        cv2.line(frame, tuple(points[i - 1].astype(int).tolist()), tuple(points[i].astype(int).tolist()), faded,
                 max(1, round(2 * scale * weight)), cv2.LINE_AA)


def draw_ball(frame: np.ndarray, centre: np.ndarray, scale: float) -> None:
    x, y = float(centre[0]), float(centre[1])
    tip = np.array([[x, y - 9 * scale], [x - 7 * scale, y - 22 * scale], [x + 7 * scale, y - 22 * scale]], np.int32)
    cv2.fillPoly(frame, [tip], BALL_COLOUR, cv2.LINE_AA)
    cv2.polylines(frame, [tip], True, (25, 25, 25), 1, cv2.LINE_AA)


def draw_legend(frame: np.ndarray, teams: list[dict], seconds: float, people: int, scale: float) -> None:
    entries = [(hex_to_bgr(t["color"]), f"Team {'AB'[t['id']]}") for t in teams] + [(NEUTRAL, "No team")]
    line = int(20 * scale)
    width, height = int(150 * scale), line * (len(entries) + 1) + int(12 * scale)
    panel = frame[8:8 + height, 8:8 + width]
    panel[:] = (panel * 0.35).astype(np.uint8)
    thick = max(1, round(scale))
    cv2.putText(frame, f"{seconds:5.1f} s   {people} tracked", (16, 8 + line), _FONT, 0.42 * scale, (255, 255, 255), thick,
                cv2.LINE_AA)
    for i, (colour, label) in enumerate(entries, 2):
        y = 8 + line * i
        cv2.rectangle(frame, (16, y - int(10 * scale)), (16 + int(12 * scale), y + int(2 * scale)), colour, -1)
        cv2.putText(frame, label, (16 + int(20 * scale), y), _FONT, 0.42 * scale, (255, 255, 255), thick, cv2.LINE_AA)


class MiniPitch:
    """Top-down inset. Only drawn when the user supplied a calibration, because positions need metres."""

    def __init__(self, frame_width: int) -> None:
        self.width = int(0.24 * frame_width)
        self.height = int(self.width * PITCH_WIDTH_M / PITCH_LENGTH_M)
        self.base = np.full((self.height, self.width, 3), (52, 92, 46), np.uint8)
        white = (225, 235, 225)

        def rect(x1: float, y1: float, x2: float, y2: float) -> None:
            cv2.rectangle(self.base, self._pixel((x1, y1)), self._pixel((x2, y2)), white, 1, cv2.LINE_AA)

        rect(0.4, 0.4, PITCH_LENGTH_M - 0.4, PITCH_WIDTH_M - 0.4)
        for x in (0.0, PITCH_LENGTH_M):
            sign = 1 if x == 0 else -1
            rect(x, 13.84, x + sign * 16.5, 54.16)
            rect(x, 24.84, x + sign * 5.5, 43.16)
        cv2.line(self.base, self._pixel((52.5, 0.4)), self._pixel((52.5, 67.6)), white, 1, cv2.LINE_AA)
        cv2.circle(self.base, self._pixel((52.5, 34)), int(9.15 / PITCH_LENGTH_M * self.width), white, 1, cv2.LINE_AA)

    def _pixel(self, point) -> tuple[int, int]:
        return (int(point[0] / PITCH_LENGTH_M * (self.width - 1)), int(point[1] / PITCH_WIDTH_M * (self.height - 1)))

    def draw(self, frame: np.ndarray, people: list[tuple[np.ndarray, tuple[int, int, int]]], ball: np.ndarray | None) -> None:
        inset = self.base.copy()
        for point, colour in people:
            if -2 <= point[0] <= PITCH_LENGTH_M + 2 and -2 <= point[1] <= PITCH_WIDTH_M + 2:
                cv2.circle(inset, self._pixel(point), max(3, self.width // 90), (25, 25, 25), -1, cv2.LINE_AA)
                cv2.circle(inset, self._pixel(point), max(2, self.width // 110), colour, -1, cv2.LINE_AA)
        if ball is not None and 0 <= ball[0] <= PITCH_LENGTH_M and 0 <= ball[1] <= PITCH_WIDTH_M:
            cv2.circle(inset, self._pixel(ball), max(2, self.width // 150), BALL_COLOUR, -1, cv2.LINE_AA)
        y = frame.shape[0] - self.height - 10
        x = 10
        frame[y:y + self.height, x:x + self.width] = cv2.addWeighted(
            frame[y:y + self.height, x:x + self.width], 0.15, inset, 0.85, 0)


def mini_pitch_positions(calibration: Calibration, ground: list[np.ndarray]) -> np.ndarray:
    return calibration.to_pitch(np.array(ground)) if ground else np.zeros((0, 2))
