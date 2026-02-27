"""Shared session I/O for clantern.

Provides unified load_sessions, save_sessions, with_lock, and related
constants used by both cli.py and hook.py.
"""

import fcntl
import json
import os
import tempfile
import time
from pathlib import Path

MONITOR_DIR = Path.home() / ".claude" / "clantern"
SESSIONS_FILE = MONITOR_DIR / "sessions.json"
LOCK_FILE = MONITOR_DIR / ".sessions.lock"
LOCK_TIMEOUT = 5  # seconds


def load_sessions() -> dict:
    """Load sessions registry from disk."""
    if SESSIONS_FILE.exists():
        try:
            return json.loads(SESSIONS_FILE.read_text())
        except (json.JSONDecodeError, OSError):
            return {}
    return {}


def save_sessions(sessions: dict) -> None:
    """Atomically write sessions registry with file locking."""
    MONITOR_DIR.mkdir(parents=True, exist_ok=True)
    lock_file = LOCK_FILE
    lock_fd = open(lock_file, "w")
    try:
        fcntl.flock(lock_fd, fcntl.LOCK_EX)
        fd, tmp_path = tempfile.mkstemp(dir=MONITOR_DIR, suffix=".tmp")
        try:
            with os.fdopen(fd, "w") as f:
                json.dump(sessions, f, indent=2)
            os.replace(tmp_path, SESSIONS_FILE)
        except Exception:
            try:
                os.unlink(tmp_path)
            except OSError:
                pass
            raise
    finally:
        fcntl.flock(lock_fd, fcntl.LOCK_UN)
        lock_fd.close()


def with_lock(func):
    """Execute func while holding an exclusive file lock."""
    MONITOR_DIR.mkdir(parents=True, exist_ok=True)
    lock_fd = open(LOCK_FILE, "w")
    try:
        deadline = time.monotonic() + LOCK_TIMEOUT
        while True:
            try:
                fcntl.flock(lock_fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except (IOError, OSError):
                if time.monotonic() >= deadline:
                    raise TimeoutError("Could not acquire session lock")
                time.sleep(0.05)
        try:
            return func()
        finally:
            fcntl.flock(lock_fd, fcntl.LOCK_UN)
    finally:
        lock_fd.close()


def is_pid_alive(pid: int) -> bool:
    """Check if a process with the given PID is alive."""
    try:
        os.kill(pid, 0)
        return True
    except (OSError, ProcessLookupError):
        return False
