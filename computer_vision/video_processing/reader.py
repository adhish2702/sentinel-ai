"""Validated access to uploaded videos. File names and extensions are never trusted."""

from __future__ import annotations

import math
from collections.abc import Iterator
from pathlib import Path

import cv2
import numpy as np

MIN_SIDE, MAX_SIDE = 160, 7680
MAX_FPS = 240.0
MAX_DURATION_SECONDS = 4 * 3600
FALLBACK_FPS = 25.0

# First bytes of the containers we accept. ISO media (MP4, MOV) carries "ftyp" or an atom name at offset 4.
_ISO_ATOMS = (b"ftyp", b"moov", b"mdat", b"wide", b"free", b"skip")


def _looks_like_video(head: bytes) -> bool:
    return (
        head[4:8] in _ISO_ATOMS
        or head.startswith(b"\x1a\x45\xdf\xa3")  # Matroska, WebM
        or (head.startswith(b"RIFF") and head[8:12] == b"AVI ")
        or head.startswith(b"OggS")
        or head.startswith((b"\x00\x00\x01\xba", b"\x00\x00\x01\xb3"))  # MPEG program and video streams
        or (len(head) > 188 and head[0] == 0x47 and head[188] == 0x47)  # MPEG transport stream
        or head.startswith(b"FLV\x01")
    )


def _open(path: Path) -> cv2.VideoCapture:
    # FFmpeg only: other OpenCV backends treat names such as "img_%03d.png" as image sequences
    capture = cv2.VideoCapture(str(path), cv2.CAP_FFMPEG)
    if not capture.isOpened():
        capture.release()
        raise ValueError("The file could not be opened as a video.")
    return capture


def probe_video(path: str | Path) -> dict:
    """``{width, height, fps, frames, duration_seconds}``. Raises ``ValueError`` for anything unusable."""
    path = Path(path)
    if not path.is_file():
        raise ValueError("The video file does not exist.")
    if path.stat().st_size == 0:
        raise ValueError("The video file is empty.")
    with path.open("rb") as handle:
        if not _looks_like_video(handle.read(512)):
            raise ValueError("The file is not a supported video (MP4, MOV, WebM, MKV, AVI, OGG, MPEG or FLV).")

    capture = _open(path)
    try:
        ok, first = capture.read()
        if not ok or first is None:
            raise ValueError("The video contains no readable frames.")
        height, width = first.shape[:2]
        fps = float(capture.get(cv2.CAP_PROP_FPS))
        frames = int(capture.get(cv2.CAP_PROP_FRAME_COUNT))
        if frames <= 0:  # streams written without an index: count by decoding
            frames = 1
            while capture.grab():
                frames += 1
    finally:
        capture.release()

    if not MIN_SIDE <= min(width, height) or max(width, height) > MAX_SIDE:
        raise ValueError(f"Unsupported frame size {width} x {height}. Sides must be {MIN_SIDE} to {MAX_SIDE} pixels.")
    if not math.isfinite(fps) or fps <= 0:
        fps = FALLBACK_FPS
    if fps > MAX_FPS:
        raise ValueError(f"Unsupported frame rate: {fps:.0f} frames per second.")
    duration = frames / fps
    if frames < 2:
        raise ValueError("The video has a single frame. Upload a clip of at least a second.")
    if duration > MAX_DURATION_SECONDS:
        raise ValueError("The video is longer than four hours. Upload a shorter clip.")
    return {"width": width, "height": height, "fps": round(fps, 3), "frames": frames,
            "duration_seconds": round(duration, 3)}


def iter_frames(path: str | Path, stride: int = 1, max_frames: int | None = None) -> Iterator[tuple[int, np.ndarray]]:
    """Yield ``(source frame index, BGR image)`` for every ``stride``-th frame."""
    if stride < 1:
        raise ValueError("frame_stride must be at least 1.")
    capture = _open(Path(path))
    try:
        index = emitted = 0
        while max_frames is None or emitted < max_frames:
            if not capture.grab():
                return
            if index % stride == 0:
                ok, frame = capture.retrieve()
                if not ok:
                    return
                yield index, frame
                emitted += 1
            index += 1
    finally:
        capture.release()
