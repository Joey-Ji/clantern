#!/usr/bin/env python3
"""Claude Code lifecycle hook handler for clantern.

Called by Claude Code hooks on SessionStart, Notification, Stop,
UserPromptSubmit, and SessionEnd events. Reads JSON from stdin,
updates ~/.claude/clantern/sessions.json.
"""

import fcntl
import json
import os
import platform
import subprocess
import sys
import tempfile
import time
import traceback
from datetime import datetime, timezone
from pathlib import Path

MONITOR_DIR = Path.home() / ".claude" / "clantern"
SESSIONS_FILE = MONITOR_DIR / "sessions.json"
ERROR_LOG = MONITOR_DIR / "hook-errors.log"
LOCK_FILE = MONITOR_DIR / ".sessions.lock"
LOCK_TIMEOUT = 5  # seconds

TERMINAL_ENV_ORDER = [
    ("ITERM_SESSION_ID", "iterm2"),
    ("KITTY_WINDOW_ID", "kitty"),
    ("WEZTERM_PANE", "wezterm"),
    ("TMUX_PANE", "tmux"),
    ("CURSOR_TRACE_ID", "cursor"),
    ("VSCODE_IPC_HOOK_CLI", "vscode"),
    ("GHOSTTY_WINDOW_ID", "ghostty"),
    ("TERM_SESSION_ID", "terminal"),
]


def _detect_vscode_like() -> tuple[str, str]:
    """Distinguish Cursor from VSCode when TERM_PROGRAM=vscode."""
    cursor_id = os.environ.get("CURSOR_TRACE_ID")
    if cursor_id:
        return "cursor", cursor_id
    vscode_ipc = os.environ.get("VSCODE_IPC_HOOK_CLI", "")
    if vscode_ipc:
        return "vscode", vscode_ipc
    term_program = os.environ.get("TERM_PROGRAM", "")
    if term_program == "vscode":
        return "vscode", os.environ.get("VSCODE_GIT_IPC_HANDLE", "unknown")
    return "", ""


def log_error(msg: str) -> None:
    """Append error to log file. Never raise."""
    try:
        MONITOR_DIR.mkdir(parents=True, exist_ok=True)
        with open(ERROR_LOG, "a") as f:
            f.write(f"[{datetime.now().isoformat()}] {msg}\n")
    except Exception:
        pass


def detect_terminal() -> tuple[str, str]:
    """Return (terminal_type, terminal_id) from environment."""
    # Check explicit env vars first
    for env_var, term_type in TERMINAL_ENV_ORDER:
        value = os.environ.get(env_var)
        if value:
            return term_type, value
    # Fallback: check TERM_PROGRAM for vscode-like editors
    result = _detect_vscode_like()
    if result[0]:
        return result
    return "unknown", "unknown"


def extract_title(session_id: str) -> str:
    """Extract title from transcript JSONL — first user message, first line, max 80 chars."""
    try:
        claude_dir = Path.home() / ".claude" / "projects"
        if not claude_dir.exists():
            return ""
        for project_dir in claude_dir.iterdir():
            if not project_dir.is_dir():
                continue
            transcript = project_dir / f"{session_id}.jsonl"
            if transcript.exists():
                return _parse_transcript(transcript)
    except Exception:
        pass
    return ""


TITLE_SKIP_PREFIXES = (
    "[Request interrupted",
    "<system-reminder>",
    "<context>",
    "<human>",
)


def _clean_title(text: str) -> str:
    """Extract a clean, human-readable title from message text."""
    for line in text.split("\n"):
        line = line.strip()
        if not line:
            continue
        if any(line.startswith(p) for p in TITLE_SKIP_PREFIXES):
            continue
        if line.startswith("<") and ">" in line:
            continue
        return line[:80]
    return ""


def _parse_transcript(path: Path) -> str:
    """Parse a transcript JSONL file for the first user message."""
    try:
        with open(path) as f:
            for i, line in enumerate(f):
                if i >= 50:
                    break
                try:
                    entry = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if entry.get("type") == "user":
                    msg = entry.get("message", {})
                    if isinstance(msg, dict):
                        content = msg.get("content", "")
                        if isinstance(content, list):
                            for block in content:
                                if isinstance(block, dict) and block.get("type") == "text":
                                    title = _clean_title(block.get("text", ""))
                                    if title:
                                        return title
                        elif isinstance(content, str):
                            title = _clean_title(content)
                            if title:
                                return title
                    elif isinstance(msg, str):
                        title = _clean_title(msg)
                        if title:
                            return title
    except Exception:
        pass
    return ""


def load_sessions() -> dict:
    """Load sessions registry from disk."""
    if SESSIONS_FILE.exists():
        try:
            return json.loads(SESSIONS_FILE.read_text())
        except (json.JSONDecodeError, OSError):
            return {}
    return {}


def save_sessions(sessions: dict) -> None:
    """Atomically write sessions registry."""
    MONITOR_DIR.mkdir(parents=True, exist_ok=True)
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


def with_lock(func):
    """Execute func while holding an exclusive file lock."""
    MONITOR_DIR.mkdir(parents=True, exist_ok=True)
    lock_fd = open(LOCK_FILE, "w")
    deadline = time.monotonic() + LOCK_TIMEOUT
    while True:
        try:
            fcntl.flock(lock_fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            break
        except (IOError, OSError):
            if time.monotonic() >= deadline:
                lock_fd.close()
                raise TimeoutError("Could not acquire session lock")
            time.sleep(0.05)
    try:
        return func()
    finally:
        fcntl.flock(lock_fd, fcntl.LOCK_UN)
        lock_fd.close()


def get_project_name(cwd: str) -> str:
    """Extract a short project name from the working directory."""
    parts = Path(cwd).parts
    if len(parts) >= 2:
        return "/".join(parts[-2:])
    return parts[-1] if parts else "unknown"


def handle_event(event: dict) -> None:
    """Process a single hook event."""
    hook_name = event.get("hook_event_name", "")
    session_id = event.get("session_id", "")
    if not session_id:
        return

    now = datetime.now(timezone.utc).isoformat()
    cwd = event.get("cwd", os.getcwd())

    def update():
        sessions = load_sessions()

        if hook_name == "SessionStart":
            terminal_type, terminal_id = detect_terminal()
            title = extract_title(session_id)
            ppid = os.getppid()
            sessions[session_id] = {
                "session_id": session_id,
                "status": "active",
                "cwd": cwd,
                "project": get_project_name(cwd),
                "title": title,
                "terminal_type": terminal_type,
                "terminal_id": terminal_id,
                "started_at": now,
                "updated_at": now,
                "pid": ppid,
            }
        elif session_id in sessions:
            entry = sessions[session_id]
            entry["updated_at"] = now
            if hook_name == "Notification":
                entry["status"] = "waiting"
            elif hook_name == "Stop":
                entry["status"] = "completed"
            elif hook_name == "UserPromptSubmit":
                entry["status"] = "active"
                if not entry.get("title"):
                    entry["title"] = extract_title(session_id)
            elif hook_name == "SessionEnd":
                entry["status"] = "ended"
        else:
            # Event for unknown session — create a minimal entry
            terminal_type, terminal_id = detect_terminal()
            status_map = {
                "Notification": "waiting",
                "Stop": "completed",
                "UserPromptSubmit": "active",
                "SessionEnd": "ended",
            }
            sessions[session_id] = {
                "session_id": session_id,
                "status": status_map.get(hook_name, "active"),
                "cwd": cwd,
                "project": get_project_name(cwd),
                "title": extract_title(session_id),
                "terminal_type": terminal_type,
                "terminal_id": terminal_id,
                "started_at": now,
                "updated_at": now,
                "pid": os.getppid(),
            }

        save_sessions(sessions)

    with_lock(update)


def log_event(event: dict) -> None:
    """Log incoming events for debugging."""
    try:
        MONITOR_DIR.mkdir(parents=True, exist_ok=True)
        log_path = MONITOR_DIR / "hook-events.log"
        hook_name = event.get("hook_event_name", "?")
        session_id = event.get("session_id", "?")[:8]
        with open(log_path, "a") as f:
            f.write(f"[{datetime.now().isoformat()}] {hook_name} session={session_id}\n")
    except Exception:
        pass


def _notify_macos(title: str, message: str, sound: str = "") -> None:
    """Send a macOS notification. Fails silently on non-macOS or errors."""
    if platform.system() != "Darwin":
        return
    try:
        script = f'display notification "{message}" with title "{title}"'
        subprocess.Popen(
            ["osascript", "-e", script],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
        if sound:
            sound_path = f"/System/Library/Sounds/{sound}.aiff"
            if os.path.exists(sound_path):
                subprocess.Popen(
                    ["afplay", sound_path],
                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                )
    except Exception:
        pass


def send_notification(hook_name: str, cwd: str) -> None:
    """Send desktop notification based on hook event."""
    # Check if notifications are disabled via env var
    if os.environ.get("CLANTERN_NOTIFY", os.environ.get("CCM_NOTIFY", "1")) == "0":
        return
    project = Path(cwd).name or "unknown"
    if hook_name == "Notification":
        _notify_macos("Claude Code", f"Needs your input in {project}", sound="Glass")
    elif hook_name == "Stop":
        _notify_macos("Claude Code", f"Task completed in {project}", sound="Hero")


def main() -> None:
    try:
        raw = sys.stdin.read()
        if not raw.strip():
            return
        event = json.loads(raw)
        log_event(event)
        handle_event(event)
        # Send desktop notifications for relevant events
        hook_name = event.get("hook_event_name", "")
        cwd = event.get("cwd", os.getcwd())
        send_notification(hook_name, cwd)
    except Exception as e:
        log_error(f"{e}\n{traceback.format_exc()}")


if __name__ == "__main__":
    main()
