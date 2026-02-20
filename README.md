# clantern — Claude Code Session Monitor

Monitor all running Claude Code instances from a single terminal.

## Features

- Live TUI showing all active, waiting, and completed sessions
- Groups multiple conversations per terminal into a single row
- Arrow key navigation with inline rename and kill
- macOS desktop notifications with sound when Claude needs input or finishes a task
- Switch to any session's terminal window with Enter

## Install

### Quick (all-in-one)

```bash
git clone https://github.com/joey-ji/clantern.git
cd clantern
bash install.sh
```

### With pipx

```bash
pipx install clantern
bash install-hooks.sh
```

### With pip

```bash
pip install clantern
bash install-hooks.sh
```

The install scripts register lifecycle hooks in `~/.claude/settings.json` (existing hooks are preserved).

## Usage

```bash
cla             # Live TUI with 1-second refresh
cla --once      # Print session list once and exit
cla --json      # Dump raw sessions.json
cla --cleanup   # Remove stale/ended sessions
```

## Keyboard Shortcuts

| Key     | Action                      |
|---------|-----------------------------|
| `↑` `↓` | Navigate between sessions   |
| `Enter` | Switch to session terminal  |
| `r`     | Rename session              |
| `d`     | Kill session                |
| `c`     | Cleanup stale/ended sessions|
| `q`     | Quit                        |

## Session Statuses

| Status     | Meaning                             |
|------------|-------------------------------------|
| `Active`   | Claude is working                   |
| `Waiting`  | Claude needs input / approval       |
| `Done`     | Claude finished the task            |
| `Ended`    | Session exited                      |
| `Stale`    | PID dead or no update in 5+ minutes |

## Notifications

On macOS, clantern sends desktop notifications automatically:

- **Waiting** — "Needs your input in \<project\>" + Glass sound
- **Done** — "Task completed in \<project\>" + Hero sound

To disable notifications, set the environment variable before starting Claude Code:

```bash
export CLANTERN_NOTIFY=0
```

## Terminal Support

| Terminal     | Switch Method                      |
|--------------|------------------------------------|
| Cursor       | `open -a Cursor <folder>`          |
| VSCode       | `open -a "Visual Studio Code" <folder>` |
| iTerm2       | AppleScript (match session ID)     |
| Kitty        | `kitty @ focus-window`             |
| WezTerm      | `wezterm cli activate-pane`        |
| tmux         | `tmux select-pane`                 |
| Terminal.app | `open -a Terminal`                 |
| Ghostty      | Detected but no switch API yet     |

## Uninstall

```bash
bash uninstall.sh
```

Removes hooks, the package, and `~/.claude/clantern/`. Your other hooks are preserved.

## Requirements

- Python 3.8+
- macOS or Linux (notifications and terminal switching use macOS APIs where available)
- Claude Code with hooks support

## License

MIT
