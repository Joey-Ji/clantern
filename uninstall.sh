#!/usr/bin/env bash
set -euo pipefail

# cla uninstaller — removes hooks, package, and session data.

MONITOR_DIR="$HOME/.claude/clantern"
SETTINGS_FILE="$HOME/.claude/settings.json"

GREEN='\033[0;32m'
YELLOW='\033[1;33m'
NC='\033[0m'

info() { echo -e "${GREEN}[✓]${NC} $*"; }
warn() { echo -e "${YELLOW}[!]${NC} $*"; }

echo "=== cla uninstaller ==="
echo

# --- Remove hooks from settings.json ---

if [ -f "$SETTINGS_FILE" ]; then
    python3 << 'PYTHON_REMOVE'
import json
from pathlib import Path

settings_path = Path.home() / ".claude" / "settings.json"
marker = "clantern-hook"

try:
    settings = json.loads(settings_path.read_text())
except (json.JSONDecodeError, FileNotFoundError):
    print("Could not read settings.json, skipping hook removal")
    exit(0)

hooks = settings.get("hooks", {})
removed = 0

for event_name in list(hooks.keys()):
    original = hooks[event_name]
    filtered = []
    for group in original:
        if isinstance(group, dict):
            inner = group.get("hooks", [])
            has_ours = any(
                isinstance(h, dict) and marker in h.get("command", "")
                for h in inner
            )
            if not has_ours:
                filtered.append(group)
            else:
                removed += 1
        else:
            filtered.append(group)
    hooks[event_name] = filtered
    if not hooks[event_name]:
        del hooks[event_name]

if not hooks and "hooks" in settings:
    del settings["hooks"]

settings_path.write_text(json.dumps(settings, indent=2) + "\n")
print(f"  Removed {removed} hook(s) from settings.json")
PYTHON_REMOVE
    info "Hooks removed from settings.json"
else
    warn "settings.json not found, skipping"
fi

# --- Uninstall package ---

if command -v pipx &>/dev/null && pipx list 2>/dev/null | grep -q clantern; then
    pipx uninstall clantern
    info "Uninstalled clantern via pipx"
elif pip3 show clantern &>/dev/null 2>&1; then
    pip3 uninstall -y clantern
    info "Uninstalled clantern via pip3"
else
    warn "clantern package not found, skipping"
fi

# --- Remove session data ---

if [ -d "$MONITOR_DIR" ]; then
    rm -rf "$MONITOR_DIR"
    info "Removed session data: $MONITOR_DIR"
else
    warn "$MONITOR_DIR not found, skipping"
fi

echo
echo -e "${GREEN}=== Uninstall complete ===${NC}"
echo "Your existing Claude Code hooks (notifications, sounds, etc.) have been preserved."
