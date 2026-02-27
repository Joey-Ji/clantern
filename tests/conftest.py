"""Shared test fixtures for clantern tests."""

import json
import os
import pytest
from datetime import datetime, timezone, timedelta
from pathlib import Path


@pytest.fixture
def tmp_session_dir(tmp_path, monkeypatch):
    """Create a temporary session directory and patch MONITOR_DIR/SESSIONS_FILE."""
    monitor_dir = tmp_path / "clantern"
    monitor_dir.mkdir()
    sessions_file = monitor_dir / "sessions.json"

    # Patch in sessions module (imported by cli and hook)
    import clantern.sessions as sessions_mod
    monkeypatch.setattr(sessions_mod, "MONITOR_DIR", monitor_dir)
    monkeypatch.setattr(sessions_mod, "SESSIONS_FILE", sessions_file)
    monkeypatch.setattr(sessions_mod, "LOCK_FILE", monitor_dir / ".sessions.lock")

    return monitor_dir, sessions_file


@pytest.fixture
def sample_sessions():
    """Return a dict of sample sessions for testing."""
    now = datetime.now(timezone.utc)
    return {
        "active-1": {
            "session_id": "active-1",
            "status": "active",
            "cwd": "/home/user/project-a",
            "project": "user/project-a",
            "title": "Working on feature",
            "terminal_type": "vscode",
            "terminal_id": "vscode-1",
            "started_at": (now - timedelta(minutes=10)).isoformat(),
            "updated_at": now.isoformat(),
            "pid": os.getpid(),  # use current PID so it's "alive"
        },
        "waiting-1": {
            "session_id": "waiting-1",
            "status": "waiting",
            "cwd": "/home/user/project-b",
            "project": "user/project-b",
            "title": "Needs input",
            "terminal_type": "iterm2",
            "terminal_id": "iterm-1",
            "started_at": (now - timedelta(minutes=5)).isoformat(),
            "updated_at": now.isoformat(),
            "pid": os.getpid(),
        },
        "ended-1": {
            "session_id": "ended-1",
            "status": "ended",
            "cwd": "/home/user/project-c",
            "project": "user/project-c",
            "title": "Old session",
            "terminal_type": "terminal",
            "terminal_id": "term-1",
            "started_at": (now - timedelta(hours=2)).isoformat(),
            "updated_at": (now - timedelta(hours=1)).isoformat(),
            "pid": 99999999,
        },
        "completed-1": {
            "session_id": "completed-1",
            "status": "completed",
            "cwd": "/home/user/project-d",
            "project": "user/project-d",
            "title": "Done task",
            "terminal_type": "cursor",
            "terminal_id": "cursor-1",
            "started_at": (now - timedelta(minutes=30)).isoformat(),
            "updated_at": (now - timedelta(minutes=20)).isoformat(),
            "pid": 99999998,
        },
    }
