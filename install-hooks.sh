#!/usr/bin/env bash
set -euo pipefail

# Register clantern hooks in Claude Code settings.
# Run this after installing clantern via pipx/pip.

SETTINGS_FILE="$HOME/.claude/settings.json"

GREEN='\033[0;32m'
YELLOW='\033[1;33m'
RED='\033[0;31m'
NC='\033[0m'

info()  { echo -e "${GREEN}[✓]${NC} $*"; }
warn()  { echo -e "${YELLOW}[!]${NC} $*"; }
error() { echo -e "${RED}[✗]${NC} $*"; exit 1; }

# Verify clantern-hook is available
if ! command -v clantern-hook &>/dev/null; then
    error "clantern-hook not found on PATH. Install clantern first: pipx install clantern"
fi

# Resolve full path to the hook command
HOOK_CMD="$(command -v clantern-hook)"
info "Found hook command: $HOOK_CMD"

# Create sessions directory
mkdir -p "$HOME/.claude/clantern"

# Backup settings
if [ -f "$SETTINGS_FILE" ]; then
    BACKUP="$SETTINGS_FILE.bak.$(date +%s)"
    cp "$SETTINGS_FILE" "$BACKUP"
    info "Backed up settings → $BACKUP"
fi

# Merge hooks
python3 - "$HOOK_CMD" << 'PYTHON_MERGE'
import json
import sys
from pathlib import Path

settings_path = Path.home() / ".claude" / "settings.json"
hook_cmd = sys.argv[1]

if settings_path.exists():
    try:
        settings = json.loads(settings_path.read_text())
    except json.JSONDecodeError:
        settings = {}
else:
    settings = {}

if "hooks" not in settings:
    settings["hooks"] = {}

hooks = settings["hooks"]
marker = "clantern-hook"

hook_defs = [
    ("SessionStart", ""),
    ("Notification", "*"),
    ("Stop", ""),
    ("UserPromptSubmit", ""),
    ("SessionEnd", ""),
]

for event_name, matcher in hook_defs:
    if event_name not in hooks:
        hooks[event_name] = []

    # Check if our hook is already installed (search nested hooks arrays)
    already = False
    for group in hooks[event_name]:
        if isinstance(group, dict):
            for h in group.get("hooks", []):
                if isinstance(h, dict) and marker in h.get("command", ""):
                    already = True
                    break

    if not already:
        entry = {
            "matcher": matcher if matcher else "",
            "hooks": [{"type": "command", "command": hook_cmd}],
        }
        hooks[event_name].append(entry)
        print(f"  Added hook for {event_name}")
    else:
        print(f"  Hook for {event_name} already exists, skipping")

settings_path.write_text(json.dumps(settings, indent=2) + "\n")
PYTHON_MERGE

info "Hooks registered in settings.json"
echo
echo "Done! Start a Claude Code session and run 'cla' to monitor it."
