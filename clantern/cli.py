#!/usr/bin/env python3
"""cla — clantern CLI.

A Rich-based terminal UI to monitor all running Claude Code instances.

Usage:
    cla             Live TUI with 1s refresh
    cla --once      Print table once and exit
    cla --json      Dump raw sessions.json
    cla --cleanup   Remove stale/ended sessions and exit
"""

import argparse
import json
import os
import select
import signal as signal_mod
import subprocess
import sys
import termios
import threading
import time
import tty
from datetime import datetime, timezone
from pathlib import Path

try:
    from rich.console import Console, Group
    from rich.live import Live
    from rich.text import Text
except ImportError:
    print("Error: 'rich' is required. Install with: pipx install clantern", file=sys.stderr)
    sys.exit(1)

console = Console(force_terminal=True)

MONITOR_DIR = Path.home() / ".claude" / "clantern"
SESSIONS_FILE = MONITOR_DIR / "sessions.json"
STALE_THRESHOLD = 300  # 5 minutes

STATUS_ORDER = {"waiting": 0, "active": 1, "stale": 2, "completed": 3, "ended": 4}

# Warm lantern theme
STATUS_STYLES = {
    "active":    {"dot": "bold #e8a85c",  "label": "active",    "row": "#d0d0d0"},
    "waiting":   {"dot": "bold #c0a060",  "label": "waiting",   "row": "#b0a070"},
    "completed": {"dot": "#6a8a6a",       "label": "done",      "row": "#6a8a6a"},
    "ended":     {"dot": "#555555",       "label": "ended",     "row": "#555555"},
    "stale":     {"dot": "bold #aa4444",  "label": "stale",     "row": "#aa4444"},
}

STATUS_DOTS = {
    "active":    "\u25c6",
    "waiting":   "\u25c7",
    "completed": "\u25cf",
    "ended":     "\u25cb",
    "stale":     "\u2715",
}

TERMINAL_NAMES = {
    "iterm2": "iTerm2", "kitty": "Kitty", "wezterm": "WezTerm",
    "tmux": "tmux", "cursor": "Cursor", "vscode": "VSCode",
    "ghostty": "Ghostty", "terminal": "Terminal", "unknown": "",
}


# --- Data ---


def load_sessions() -> dict:
    if not SESSIONS_FILE.exists():
        return {}
    try:
        return json.loads(SESSIONS_FILE.read_text())
    except (json.JSONDecodeError, OSError):
        return {}


def save_sessions(sessions: dict) -> None:
    import fcntl
    import tempfile

    MONITOR_DIR.mkdir(parents=True, exist_ok=True)
    lock_file = MONITOR_DIR / ".sessions.lock"
    lock_fd = open(lock_file, "w")
    try:
        fcntl.flock(lock_fd, fcntl.LOCK_EX)
        fd, tmp_path = tempfile.mkstemp(dir=MONITOR_DIR, suffix=".tmp")
        with os.fdopen(fd, "w") as f:
            json.dump(sessions, f, indent=2)
        os.replace(tmp_path, SESSIONS_FILE)
    finally:
        fcntl.flock(lock_fd, fcntl.LOCK_UN)
        lock_fd.close()


def is_pid_alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
        return True
    except (OSError, ProcessLookupError):
        return False


def detect_stale(session: dict) -> bool:
    status = session.get("status", "")
    if status not in ("active", "waiting"):
        return False
    pid = session.get("pid")
    if pid and not is_pid_alive(pid):
        return True
    updated = session.get("updated_at", "")
    if updated:
        try:
            updated_dt = datetime.fromisoformat(updated)
            age = (datetime.now(timezone.utc) - updated_dt).total_seconds()
            if age > STALE_THRESHOLD:
                return True
        except (ValueError, TypeError):
            pass
    return False


def get_effective_status(session: dict) -> str:
    if detect_stale(session):
        return "stale"
    return session.get("status", "unknown")


def group_by_terminal(sessions: dict) -> list[tuple[str, dict]]:
    """Group sessions by terminal_id, returning one representative session per terminal.

    For each terminal, pick the "best" session:
      - Prefer active/waiting over completed/ended
      - Within same status tier, prefer most recently updated
    The representative session gets a `_session_count` field with total sessions in that terminal.
    """
    for s in sessions.values():
        s["_effective_status"] = get_effective_status(s)

    terminals: dict[str, list[tuple[str, dict]]] = {}
    for sid, s in sessions.items():
        tid = s.get("terminal_id", sid)
        cwd = s.get("cwd", "")
        group_key = f"{tid}:{cwd}"
        terminals.setdefault(group_key, []).append((sid, s))

    representatives = []
    for tid, group in terminals.items():
        group.sort(key=lambda x: (
            STATUS_ORDER.get(x[1]["_effective_status"], 99),
            -(datetime.fromisoformat(x[1].get("updated_at", "2000-01-01T00:00:00+00:00")).timestamp()
              if x[1].get("updated_at") else 0),
        ))
        best_sid, best_session = group[0]
        best_session["_session_count"] = len(group)
        representatives.append((best_sid, best_session))

    representatives.sort(key=lambda x: (
        STATUS_ORDER.get(x[1]["_effective_status"], 99),
        -(datetime.fromisoformat(x[1].get("updated_at", "2000-01-01T00:00:00+00:00")).timestamp()
          if x[1].get("updated_at") else 0),
    ))

    return representatives


# --- Formatting ---


def format_duration(started_at: str) -> str:
    try:
        started = datetime.fromisoformat(started_at)
        total_secs = int((datetime.now(timezone.utc) - started).total_seconds())
        if total_secs < 0:
            return "0s"
        hours, remainder = divmod(total_secs, 3600)
        minutes, seconds = divmod(remainder, 60)
        if hours > 0:
            return f"{hours}h{minutes:02d}m"
        elif minutes > 0:
            return f"{minutes}m{seconds:02d}s"
        else:
            return f"{seconds}s"
    except (ValueError, TypeError):
        return "?"


def format_ago(timestamp: str) -> str:
    try:
        dt = datetime.fromisoformat(timestamp)
        secs = int((datetime.now(timezone.utc) - dt).total_seconds())
        if secs < 0:
            return "now"
        if secs < 60:
            return f"{secs}s"
        mins = secs // 60
        if mins < 60:
            return f"{mins}m"
        return f"{mins // 60}h"
    except (ValueError, TypeError):
        return "?"


def display_path(path: str) -> str:
    """Show just the last directory component."""
    return Path(path).name or path


# --- Rendering ---


def render_row(session: dict, width: int, selected: bool = False) -> Text:
    """Render a single session as a styled text line."""
    eff = session.get("_effective_status", session.get("status", "unknown"))
    styles = STATUS_STYLES.get(eff, STATUS_STYLES["ended"])
    dot_char = STATUS_DOTS.get(eff, "\u25cb")

    cwd = display_path(session.get("cwd", "?"))
    title = session.get("title", "") or ""
    updated = format_ago(session.get("updated_at", ""))
    label = styles["label"]
    session_count = session.get("_session_count", 1)

    # Fixed-width columns: indicator(3) + dot+status(10) + sep(3) + updated(5) + pad(4)
    fixed = 3 + 10 + 3 + 5 + 4
    flexible = width - fixed

    count_str = f" +{session_count - 1}" if session_count > 1 else ""
    cwd_str = cwd + count_str
    cwd_width = len(cwd_str)
    title_width = flexible - cwd_width - 1
    if title_width < 0:
        title_width = 0

    line = Text()

    # Selection indicator
    if selected:
        line.append(" \u25b8 ", style="bold #e8a85c")
    else:
        line.append("   ", style="")

    # Status dot + label
    line.append(f"{dot_char} ", style=styles["dot"])
    line.append(f"{label:<8}", style=styles["dot"])

    # Separator
    line.append(" \u2502 ", style="#333333")

    # Working directory
    line.append(cwd, style="bold #e8a85c" if selected else "#b0b0b0")
    if session_count > 1:
        line.append(f" +{session_count - 1}", style="#777777")

    line.append(" ", style="")

    # Title (truncated with ellipsis)
    if title_width > 0:
        if len(title) > title_width and title_width > 3:
            title_display = title[:title_width - 1] + "\u2026"
        else:
            title_display = title[:title_width]
        line.append(f"{title_display:<{title_width}}", style="#d0d0d0" if selected else "#777777")

    # Updated ago
    line.append(f" {updated:>4}", style="#999999" if selected else "#555555")

    if selected:
        line.stylize("on #1e1a14")

    return line


def build_header(sessions: dict, width: int) -> Text:
    """Build the header line with title and status summary."""
    counts = {}
    for _, s in sessions.items():
        st = get_effective_status(s)
        counts[st] = counts.get(st, 0) + 1

    header = Text()
    header.append("  \u25c8 clantern ", style="bold #e8a85c")

    parts = []
    if counts.get("active"):
        parts.append(("bold #e8a85c", f"{counts['active']} active"))
    if counts.get("waiting"):
        parts.append(("bold #c0a060", f"{counts['waiting']} waiting"))
    if counts.get("completed"):
        parts.append(("#6a8a6a", f"{counts['completed']} done"))
    if counts.get("stale"):
        parts.append(("bold #aa4444", f"{counts['stale']} stale"))

    if parts:
        header.append("  ", style="")
        for i, (color, text) in enumerate(parts):
            if i > 0:
                header.append("  ", style="#444444")
            header.append(text, style=color)
    else:
        header.append(" no sessions", style="#555555")

    return header


def build_footer(status_msg: str = "", input_mode: str = "", input_buf: str = "") -> Text:
    """Build the footer with keybindings or input prompt."""
    footer = Text()
    footer.append("  ", style="")

    if input_mode == "rename":
        footer.append(" title ", style="bold #1a1a1a on #e8a85c")
        footer.append(" ", style="")
        footer.append(input_buf, style="#d0d0d0")
        footer.append("_", style="blink #e8a85c")
        footer.append("   ", style="")
        footer.append(" enter ", style="on #2a2a2a")
        footer.append(" confirm  ", style="#666666")
        footer.append(" esc ", style="on #2a2a2a")
        footer.append(" cancel", style="#666666")
        return footer

    if input_mode == "confirm_kill":
        footer.append(" kill session? ", style="bold #ffffff on #aa4444")
        footer.append("  ", style="")
        footer.append(" y ", style="on #2a2a2a")
        footer.append(" yes  ", style="#666666")
        footer.append(" n ", style="on #2a2a2a")
        footer.append(" no", style="#666666")
        return footer

    bindings = [
        ("\u2191\u2193", "navigate"),
        ("\u23ce", "switch"),
        ("r", "rename"),
        ("d", "kill"),
        ("c", "cleanup"),
        ("q", "quit"),
    ]
    for i, (key, desc) in enumerate(bindings):
        if i > 0:
            footer.append("  ", style="")
        footer.append(f" {key} ", style="bold #e8a85c on #2a2a2a")
        footer.append(f" {desc}", style="#666666")

    if status_msg:
        footer.append(f"   {status_msg}", style="bold #c0a060")

    return footer


def build_display(
    sessions: dict, selected_idx: int, width: int,
    status_msg: str = "", input_mode: str = "", input_buf: str = "",
) -> Group:
    """Build the full display."""
    sorted_items = group_by_terminal(sessions)
    lines = []

    # Header
    lines.append(Text(""))
    lines.append(build_header(sessions, width))
    sep = Text("  " + "\u2500" * (width - 4), style="#333333")
    lines.append(sep)

    if not sorted_items:
        lines.append(Text(""))
        lines.append(Text("   No active sessions", style="#666666"))
        lines.append(Text(""))
        lines.append(Text("   Waiting for Claude Code sessions to start...", style="#555555 italic"))
    else:
        for idx, (_, session) in enumerate(sorted_items):
            is_selected = (idx == selected_idx)
            lines.append(render_row(session, width, selected=is_selected))

    lines.append(Text(""))
    lines.append(build_footer(status_msg, input_mode, input_buf))

    return Group(*lines)


# --- Terminal switching ---


def switch_to_terminal(session: dict) -> bool:
    """Switch to the terminal running this session."""
    term_type = session.get("terminal_type", "unknown")
    term_id = session.get("terminal_id", "")
    cwd = session.get("cwd", "")

    try:
        if term_type == "cursor":
            if cwd:
                return _run_cmd(["open", "-a", "Cursor", cwd])
            return _run_cmd(["open", "-a", "Cursor"])
        elif term_type == "vscode":
            if cwd:
                return _run_cmd(["open", "-a", "Visual Studio Code", cwd])
            return _run_cmd(["open", "-a", "Visual Studio Code"])
        elif term_type == "iterm2":
            return _run_osascript(_iterm2_script(term_id))
        elif term_type == "kitty":
            return _run_cmd(["kitty", "@", "focus-window", "--match", f"id:{term_id}"])
        elif term_type == "wezterm":
            return _run_cmd(["wezterm", "cli", "activate-pane", "--pane-id", term_id])
        elif term_type == "tmux":
            return _run_cmd(["tmux", "select-pane", "-t", term_id])
        elif term_type == "terminal":
            return _run_cmd(["open", "-a", "Terminal"])
        return False
    except Exception:
        return False


def _run_cmd(cmd: list[str]) -> bool:
    """Run a command with short timeout, detached from our terminal."""
    try:
        result = subprocess.run(
            cmd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL, timeout=2,
        )
        return result.returncode == 0
    except Exception:
        return False


def _run_osascript(script: str) -> bool:
    return _run_cmd(["osascript", "-e", script])


def _iterm2_script(session_id: str) -> str:
    return f'''
    tell application "iTerm2"
        activate
        repeat with w in windows
            repeat with t in tabs of w
                repeat with s in sessions of t
                    if unique ID of s is "{session_id}" then
                        select t
                        select s
                        return true
                    end if
                end repeat
            end repeat
        end repeat
    end tell
    '''


# --- Session actions ---


def kill_session(session: dict, sessions: dict, session_id: str) -> str:
    """Kill a Claude Code session by its PID."""
    pid = session.get("pid")
    if not pid:
        return "No PID for session"
    if not is_pid_alive(pid):
        del sessions[session_id]
        save_sessions(sessions)
        return "Session already dead, removed"
    try:
        os.kill(pid, signal_mod.SIGTERM)
        session["status"] = "ended"
        session["updated_at"] = datetime.now(timezone.utc).isoformat()
        save_sessions(sessions)
        return "Session killed"
    except OSError as e:
        return f"Failed to kill: {e}"


def rename_session(session_id: str, new_title: str) -> None:
    """Rename a session's title."""
    sessions = load_sessions()
    if session_id in sessions:
        sessions[session_id]["title"] = new_title
        sessions[session_id]["updated_at"] = datetime.now(timezone.utc).isoformat()
        save_sessions(sessions)


# --- Cleanup ---


def cleanup_sessions(sessions: dict) -> tuple[dict, int]:
    to_remove = [sid for sid, s in sessions.items() if get_effective_status(s) == "ended"]
    for sid in to_remove:
        del sessions[sid]
    return sessions, len(to_remove)


# --- Keyboard input ---

KEY_UP = "UP"
KEY_DOWN = "DOWN"
KEY_ENTER = "ENTER"
KEY_ESC = "ESC"
KEY_BACKSPACE = "BACKSPACE"


class KeyReader:
    def __init__(self):
        self._keys: list[str] = []
        self.lock = threading.Lock()
        self.quit_event = threading.Event()
        self.key_event = threading.Event()
        self._old_settings = None
        self._fd = None

    def start(self):
        self._fd = sys.stdin.fileno()
        self._old_settings = termios.tcgetattr(self._fd)
        threading.Thread(target=self._read_loop, daemon=True).start()

    def _read_loop(self):
        fd = self._fd
        try:
            tty.setcbreak(fd)
            while not self.quit_event.is_set():
                if select.select([sys.stdin], [], [], 0.01)[0]:
                    ch = os.read(fd, 1).decode("utf-8", errors="ignore")
                    if not ch or ch == "\x03":
                        self.quit_event.set()
                        break

                    if ch == "\x1b":
                        buf = ch
                        if select.select([sys.stdin], [], [], 0.005)[0]:
                            buf += os.read(fd, 1).decode("utf-8", errors="ignore")
                            if len(buf) == 2 and buf[1] == "[":
                                if select.select([sys.stdin], [], [], 0.005)[0]:
                                    buf += os.read(fd, 1).decode("utf-8", errors="ignore")
                        if buf == "\x1b[A":
                            self._push(KEY_UP)
                        elif buf == "\x1b[B":
                            self._push(KEY_DOWN)
                        elif len(buf) == 1:
                            self._push(KEY_ESC)
                        continue

                    if ch in ("\r", "\n"):
                        self._push(KEY_ENTER)
                    elif ch in ("\x7f", "\x08"):
                        self._push(KEY_BACKSPACE)
                    else:
                        self._push(ch)
        except Exception:
            self.quit_event.set()
        finally:
            self.restore_terminal()

    def _push(self, key: str):
        with self.lock:
            self._keys.append(key)
        self.key_event.set()

    def restore_terminal(self):
        if self._old_settings and self._fd is not None:
            try:
                termios.tcsetattr(self._fd, termios.TCSADRAIN, self._old_settings)
            except Exception:
                pass

    def consume_all(self) -> list[str]:
        with self.lock:
            keys = self._keys[:]
            self._keys.clear()
            self.key_event.clear()
            return keys


# --- Modes ---


def mode_once():
    sessions = load_sessions()
    width = console.width
    console.print(build_display(sessions, -1, width))


def mode_json():
    print(json.dumps(load_sessions(), indent=2))


def mode_cleanup():
    sessions = load_sessions()
    sessions, removed = cleanup_sessions(sessions)
    save_sessions(sessions)
    console.print(f"Removed {removed} session(s).")


def mode_live():
    key_reader = KeyReader()
    key_reader.start()

    def cleanup_handler(signum, frame):
        key_reader.quit_event.set()
        key_reader.restore_terminal()
        sys.exit(0)

    signal_mod.signal(signal_mod.SIGINT, cleanup_handler)
    signal_mod.signal(signal_mod.SIGTERM, cleanup_handler)

    selected_idx = 0
    status_msg = ""
    status_clear_time = 0.0
    input_mode = ""
    input_buf = ""

    try:
        sessions = load_sessions()
        sorted_items = group_by_terminal(sessions)
        num_sessions = len(sorted_items)
        width = console.width
        last_reload = time.monotonic()
        needs_redraw = True
        display = build_display(sessions, selected_idx, width)

        with Live(display, console=console, refresh_per_second=30, screen=True) as live:
            while not key_reader.quit_event.is_set():
                key_reader.key_event.wait(timeout=0.1)

                keys = key_reader.consume_all()
                now = time.monotonic()

                # Reload session data from disk every 1s
                if now - last_reload >= 1.0:
                    sessions = load_sessions()
                    sorted_items = group_by_terminal(sessions)
                    num_sessions = len(sorted_items)
                    width = console.width
                    last_reload = now
                    needs_redraw = True

                if not keys and not needs_redraw:
                    continue

                for key in keys:
                    needs_redraw = True

                    # --- Rename input mode ---
                    if input_mode == "rename":
                        if key == KEY_ENTER:
                            if input_buf.strip() and 0 <= selected_idx < num_sessions:
                                sid, _ = sorted_items[selected_idx]
                                rename_session(sid, input_buf.strip())
                                sessions = load_sessions()
                                sorted_items = group_by_terminal(sessions)
                                num_sessions = len(sorted_items)
                                status_msg = "Renamed"
                                status_clear_time = time.time() + 2
                            input_mode = ""
                            input_buf = ""
                        elif key == KEY_ESC:
                            input_mode = ""
                            input_buf = ""
                        elif key == KEY_BACKSPACE:
                            input_buf = input_buf[:-1]
                        elif len(key) == 1 and key.isprintable():
                            input_buf += key
                        continue

                    # --- Kill confirmation mode ---
                    if input_mode == "confirm_kill":
                        if key == "y":
                            if 0 <= selected_idx < num_sessions:
                                sid, session = sorted_items[selected_idx]
                                msg = kill_session(session, sessions, sid)
                                sessions = load_sessions()
                                sorted_items = group_by_terminal(sessions)
                                num_sessions = len(sorted_items)
                                status_msg = msg
                                status_clear_time = time.time() + 2
                            input_mode = ""
                        elif key in ("n", KEY_ESC):
                            input_mode = ""
                        continue

                    # --- Normal mode ---
                    if key == KEY_UP:
                        if num_sessions > 0:
                            selected_idx = (selected_idx - 1) % num_sessions
                    elif key == KEY_DOWN:
                        if num_sessions > 0:
                            selected_idx = (selected_idx + 1) % num_sessions
                    elif key == KEY_ENTER:
                        if 0 <= selected_idx < num_sessions:
                            _, session = sorted_items[selected_idx]
                            if not switch_to_terminal(session):
                                status_msg = "Could not switch terminal"
                                status_clear_time = time.time() + 3
                    elif key == "r":
                        if 0 <= selected_idx < num_sessions:
                            _, session = sorted_items[selected_idx]
                            input_mode = "rename"
                            input_buf = session.get("title", "") or ""
                    elif key == "d":
                        if 0 <= selected_idx < num_sessions:
                            input_mode = "confirm_kill"
                    elif key == "c":
                        sessions, removed = cleanup_sessions(sessions)
                        save_sessions(sessions)
                        sorted_items = group_by_terminal(sessions)
                        num_sessions = len(sorted_items)
                        status_msg = f"Cleaned {removed} session(s)"
                        status_clear_time = time.time() + 3
                        selected_idx = 0
                    elif key == "q":
                        key_reader.quit_event.set()
                        break

                # Clamp selection
                if num_sessions > 0:
                    selected_idx = min(selected_idx, num_sessions - 1)
                else:
                    selected_idx = 0

                # Clear expired status
                msg = ""
                if status_msg and time.time() < status_clear_time:
                    msg = status_msg
                elif status_msg:
                    status_msg = ""

                if needs_redraw:
                    live.update(build_display(
                        sessions, selected_idx, width, msg, input_mode, input_buf,
                    ))
                    needs_redraw = False
    except (KeyboardInterrupt, SystemExit):
        pass
    finally:
        key_reader.quit_event.set()
        key_reader.restore_terminal()


def main():
    parser = argparse.ArgumentParser(
        prog="cla",
        description="clantern \u2014 Claude Code Session Monitor",
    )
    parser.add_argument("--once", action="store_true", help="Print table once and exit")
    parser.add_argument("--json", action="store_true", help="Dump raw sessions.json")
    parser.add_argument("--cleanup", action="store_true", help="Remove stale/ended sessions")
    args = parser.parse_args()

    if args.json:
        mode_json()
    elif args.once:
        mode_once()
    elif args.cleanup:
        mode_cleanup()
    else:
        mode_live()


if __name__ == "__main__":
    main()
