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
python3 -m clantern.hooks_installer "$HOOK_CMD"

info "Hooks registered in settings.json"
echo
echo "Done! Start a Claude Code session and run 'cla' to monitor it."
