"""Tests for clantern.cli — cleanup, grouping, formatting, version flag."""

import copy
import os
import subprocess
import sys
from datetime import datetime, timezone, timedelta

import pytest

from clantern.cli import (
    cleanup_sessions,
    detect_stale,
    format_ago,
    format_duration,
    get_effective_status,
    group_by_terminal,
)


class TestCleanupSessions:
    def test_removes_ended(self, sample_sessions):
        sessions = copy.deepcopy(sample_sessions)
        result, removed = cleanup_sessions(sessions)
        assert "ended-1" not in result
        assert removed >= 1

    def test_removes_stale(self):
        """Stale sessions (dead PID + active status) should be cleaned up."""
        now = datetime.now(timezone.utc)
        sessions = {
            "stale-1": {
                "session_id": "stale-1",
                "status": "active",
                "cwd": "/tmp",
                "updated_at": (now - timedelta(minutes=10)).isoformat(),
                "pid": 99999999,  # dead PID
            },
            "active-1": {
                "session_id": "active-1",
                "status": "active",
                "cwd": "/tmp",
                "updated_at": now.isoformat(),
                "pid": os.getpid(),  # alive
            },
        }
        result, removed = cleanup_sessions(sessions)
        assert "stale-1" not in result
        assert "active-1" in result
        assert removed == 1

    def test_preserves_active_and_waiting(self, sample_sessions):
        sessions = copy.deepcopy(sample_sessions)
        result, _ = cleanup_sessions(sessions)
        # Active and waiting sessions (with alive PIDs) should remain
        assert "active-1" in result
        assert "waiting-1" in result


class TestGroupByTerminal:
    def test_does_not_mutate_original(self, sample_sessions):
        """group_by_terminal should not modify the original sessions dict."""
        original = copy.deepcopy(sample_sessions)
        group_by_terminal(sample_sessions)
        # Verify no _effective_status or _session_count keys were added
        for sid, session in sample_sessions.items():
            assert "_effective_status" not in session, f"{sid} was mutated with _effective_status"
            assert "_session_count" not in session, f"{sid} was mutated with _session_count"
        # Verify values are unchanged
        assert sample_sessions == original

    def test_groups_same_terminal(self):
        now = datetime.now(timezone.utc)
        sessions = {
            "s1": {
                "status": "active",
                "terminal_id": "t1",
                "cwd": "/project",
                "updated_at": now.isoformat(),
                "pid": os.getpid(),
            },
            "s2": {
                "status": "ended",
                "terminal_id": "t1",
                "cwd": "/project",
                "updated_at": (now - timedelta(minutes=5)).isoformat(),
                "pid": os.getpid(),
            },
        }
        result = group_by_terminal(sessions)
        # Should be grouped into one representative
        assert len(result) == 1
        _, rep = result[0]
        assert rep["_session_count"] == 2


class TestFormatDuration:
    def test_seconds(self):
        now = datetime.now(timezone.utc)
        result = format_duration((now - timedelta(seconds=30)).isoformat())
        assert result == "30s"

    def test_minutes(self):
        now = datetime.now(timezone.utc)
        result = format_duration((now - timedelta(minutes=5, seconds=10)).isoformat())
        assert result == "5m10s"

    def test_hours(self):
        now = datetime.now(timezone.utc)
        result = format_duration((now - timedelta(hours=2, minutes=15)).isoformat())
        assert result == "2h15m"

    def test_invalid(self):
        assert format_duration("not-a-date") == "?"


class TestFormatAgo:
    def test_recent(self):
        now = datetime.now(timezone.utc)
        result = format_ago((now - timedelta(seconds=5)).isoformat())
        assert result.endswith("s")

    def test_invalid(self):
        assert format_ago("not-a-date") == "?"


class TestVersionFlag:
    def test_version_output(self):
        result = subprocess.run(
            [sys.executable, "-m", "clantern.cli", "--version"],
            capture_output=True, text=True,
        )
        assert result.returncode == 0
        assert "clantern" in result.stdout
        assert "0.1.0" in result.stdout
