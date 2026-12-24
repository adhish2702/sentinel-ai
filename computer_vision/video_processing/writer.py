"""Write browser-playable video.

OpenCV's H.264 support depends on codecs installed on the machine (a missing OpenH264 DLL on Windows,
none in the Linux wheels), so frames are piped to the FFmpeg binary that ships with imageio-ffmpeg.
Without it, OpenCV's bundled VP9 encoder produces WebM, which every current browser also plays.
"""

from __future__ import annotations

import logging
import subprocess
import tempfile
from pathlib import Path

import cv2
import numpy as np

log = logging.getLogger("sentinel.cv.writer")


def ffmpeg_binary() -> str | None:
    try:
        import imageio_ffmpeg

        return imageio_ffmpeg.get_ffmpeg_exe()
    except (ImportError, RuntimeError) as error:
        log.warning("FFmpeg is not available (%s). Writing VP9/WebM with OpenCV instead.", error)
        return None


class VideoWriter:
    """Context manager. ``path`` holds the file name that was really written (.mp4 or .webm)."""

    def __init__(self, out_dir: Path, stem: str, fps: float, size: tuple[int, int], crf: int = 24) -> None:
        # yuv420p needs even sides
        self.size = (size[0] - size[0] % 2, size[1] - size[1] % 2)
        self._process: subprocess.Popen | None = None
        self._cv: cv2.VideoWriter | None = None
        self._errors = None
        binary = ffmpeg_binary()
        if binary:
            self.path = out_dir / f"{stem}.mp4"
            self._errors = tempfile.TemporaryFile()
            command = [
                binary, "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "bgr24",
                "-s", f"{self.size[0]}x{self.size[1]}", "-r", f"{fps:.6f}", "-i", "pipe:0", "-an",
                "-c:v", "libx264", "-preset", "veryfast", "-crf", str(crf), "-pix_fmt", "yuv420p",
                "-movflags", "+faststart", str(self.path),
            ]
            self._process = subprocess.Popen(  # noqa: S603 - fixed binary, no shell, own file name
                command, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=self._errors)
        else:
            self.path = out_dir / f"{stem}.webm"
            self._cv = cv2.VideoWriter(str(self.path), cv2.VideoWriter_fourcc(*"VP90"), fps, self.size)
            if not self._cv.isOpened():
                raise RuntimeError("No encoder for browser-playable video. Install imageio-ffmpeg.")

    def write(self, frame: np.ndarray) -> None:
        width, height = self.size
        if frame.shape[1] != width or frame.shape[0] != height:
            frame = frame[:height, :width]
        if self._process is not None:
            try:
                self._process.stdin.write(np.ascontiguousarray(frame).tobytes())
            except (BrokenPipeError, OSError) as error:
                raise RuntimeError(f"Video encoding failed: {self._stderr()}") from error
        else:
            self._cv.write(frame)

    def _stderr(self) -> str:
        self._errors.seek(0)
        return self._errors.read().decode("utf-8", "replace")[-500:].strip() or "unknown FFmpeg error"

    def close(self) -> None:
        if self._process is not None:
            self._process.stdin.close()
            code = self._process.wait(timeout=600)
            message = self._stderr() if code else ""
            self._errors.close()
            self._process = None
            if code:
                raise RuntimeError(f"Video encoding failed: {message}")
        if self._cv is not None:
            self._cv.release()
            self._cv = None

    def abort(self) -> None:
        """Stop without finishing the file, used on errors and cancellation."""
        if self._process is not None:
            self._process.kill()
            self._process.wait()
            self._process.stdin.close()
            self._errors.close()
            self._process = None
        if self._cv is not None:
            self._cv.release()
            self._cv = None
        self.path.unlink(missing_ok=True)

    def __enter__(self) -> VideoWriter:
        return self

    def __exit__(self, kind, value, traceback) -> None:
        if kind is None:
            self.close()
        else:
            self.abort()
