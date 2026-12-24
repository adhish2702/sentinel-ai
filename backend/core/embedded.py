"""Optional worker subprocess that lives and dies with the API (development only)."""

from __future__ import annotations

import logging
import os
import signal
import subprocess
import sys

from shared.config import REPO_ROOT

log = logging.getLogger("sentinel.api")


def start_worker() -> subprocess.Popen:
    # The worker also watches our pid: a hard-killed API cannot stop it any other way.
    command = [sys.executable, "-m", "backend.worker", "--parent-pid", str(os.getpid())]
    flags = subprocess.CREATE_NEW_PROCESS_GROUP if sys.platform == "win32" else 0
    process = subprocess.Popen(command, cwd=REPO_ROOT, creationflags=flags)  # noqa: S603
    log.info("embedded worker started", extra={"worker_pid": process.pid})
    return process


def stop_worker(process: subprocess.Popen) -> None:
    if process.poll() is None:
        process.send_signal(signal.CTRL_BREAK_EVENT if sys.platform == "win32" else signal.SIGTERM)
        try:
            process.wait(timeout=10)
        except subprocess.TimeoutExpired:
            process.kill()  # its job is marked as failed by the next worker
            process.wait()
    log.info("embedded worker stopped")
