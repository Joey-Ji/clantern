"""Tests for clantern.sessions — load/save, locking, is_pid_alive."""

import json
import os
import threading

import pytest

from clantern.sessions import (
    is_pid_alive,
    load_sessions,
    save_sessions,
    with_lock,
)


class TestLoadSaveSessions:
    def test_load_empty(self, tmp_session_dir):
        """Load returns empty dict when no file exists."""
        assert load_sessions() == {}

    def test_save_and_load_roundtrip(self, tmp_session_dir):
        monitor_dir, sessions_file = tmp_session_dir
        data = {"s1": {"status": "active", "title": "test"}}
        save_sessions(data)
        loaded = load_sessions()
        assert loaded == data

    def test_load_corrupt_json(self, tmp_session_dir):
        """Load returns empty dict on corrupt JSON."""
        monitor_dir, sessions_file = tmp_session_dir
        sessions_file.write_text("not valid json{{{")
        assert load_sessions() == {}

    def test_save_creates_directory(self, tmp_path, monkeypatch):
        """save_sessions creates MONITOR_DIR if it doesn't exist."""
        import clantern.sessions as sessions_mod

        new_dir = tmp_path / "new" / "clantern"
        monkeypatch.setattr(sessions_mod, "MONITOR_DIR", new_dir)
        monkeypatch.setattr(sessions_mod, "SESSIONS_FILE", new_dir / "sessions.json")
        monkeypatch.setattr(sessions_mod, "LOCK_FILE", new_dir / ".sessions.lock")

        save_sessions({"s1": {"status": "active"}})
        assert (new_dir / "sessions.json").exists()


class TestWithLock:
    def test_basic_execution(self, tmp_session_dir):
        """with_lock executes the function and returns its result."""
        result = with_lock(lambda: 42)
        assert result == 42

    def test_lock_fd_closed_on_exception(self, tmp_session_dir):
        """Lock file descriptor is closed even when func raises."""
        with pytest.raises(ValueError, match="boom"):
            def raise_error():
                raise ValueError("boom")
            with_lock(raise_error)

        # Verify we can still acquire the lock (it was released)
        result = with_lock(lambda: "ok")
        assert result == "ok"

    def test_concurrent_save(self, tmp_session_dir):
        """Two threads saving sessions don't corrupt the file."""
        monitor_dir, sessions_file = tmp_session_dir
        save_sessions({})
        errors = []

        def writer(prefix):
            try:
                for i in range(5):
                    save_sessions({f"{prefix}-{i}": {"status": "active"}})
            except Exception as e:
                errors.append(e)

        t1 = threading.Thread(target=writer, args=("a",))
        t2 = threading.Thread(target=writer, args=("b",))
        t1.start()
        t2.start()
        t1.join()
        t2.join()

        assert not errors
        # File should be valid JSON
        final = load_sessions()
        assert isinstance(final, dict)


class TestIsPidAlive:
    def test_current_process(self):
        assert is_pid_alive(os.getpid()) is True

    def test_nonexistent_pid(self):
        # PID 99999999 is almost certainly not running
        assert is_pid_alive(99999999) is False
