#!/usr/bin/env bash
set -euo pipefail

# clantern installer — Claude Code Session Monitor
# All-in-one: installs the package via pipx/pip + registers hooks.

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
SETTINGS_FILE="$HOME/.claude/settings.json"

GREEN='\033[0;32m'
YELLOW='\033[1;33m'
RED='\033[0;31m'
NC='\033[0m'

info()  { echo -e "${GREEN}[✓]${NC} $*"; }
warn()  { echo -e "${YELLOW}[!]${NC} $*"; }
error() { echo -e "${RED}[✗]${NC} $*"; exit 1; }

echo "=== clantern installer ==="
echo

# --- Check Python ---

if ! command -v python3 &>/dev/null; then
    error "python3 not found. Please install Python 3.9+."
fi

PY_VERSION=$(python3 -c 'import sys; print(f"{sys.version_info.major}.{sys.version_info.minor}")')
PY_MAJOR=$(echo "$PY_VERSION" | cut -d. -f1)
PY_MINOR=$(echo "$PY_VERSION" | cut -d. -f2)

if [ "$PY_MAJOR" -lt 3 ] || ([ "$PY_MAJOR" -eq 3 ] && [ "$PY_MINOR" -lt 9 ]); then
    error "Python 3.9+ required, found $PY_VERSION"
fi
info "Python $PY_VERSION found"

# --- Install package ---

if command -v pipx &>/dev/null; then
    info "Installing with pipx..."
    pipx install "$SCRIPT_DIR" --force || error "pipx install failed"
    info "Installed via pipx"
elif command -v pip3 &>/dev/null; then
    warn "pipx not found, falling back to pip3 install --user"
    pip3 install --user "$SCRIPT_DIR" || error "pip3 install failed"
    info "Installed via pip3"
else
    error "Neither pipx nor pip3 found. Please install one of them."
fi

# Verify cla is available
if ! command -v cla &>/dev/null; then
    warn "cla not found on PATH. You may need to add ~/.local/bin to your PATH."
fi

# --- Register hooks ---

mkdir -p "$HOME/.claude/clantern"

# Resolve hook command path
HOOK_CMD="$(command -v clantern-hook 2>/dev/null || echo "clantern-hook")"
info "Hook command: $HOOK_CMD"

# Backup settings
if [ -f "$SETTINGS_FILE" ]; then
    BACKUP="$SETTINGS_FILE.bak.$(date +%s)"
    cp "$SETTINGS_FILE" "$BACKUP"
    info "Backed up settings → $BACKUP"
fi

# Merge hooks into settings.json
python3 -m clantern.hooks_installer "$HOOK_CMD"

info "Hooks registered in settings.json"

# --- Done ---

echo
echo -e "${GREEN}=== Installation complete ===${NC}"
echo
echo "Usage:"
echo "  cla           — Live monitor (1s refresh)"
echo "  cla --once    — Print table once"
echo "  cla --json    — Dump raw session data"
echo "  cla --cleanup — Remove stale/ended sessions"
echo
echo "Keyboard shortcuts (live mode):"
echo "  ↑/↓    Navigate between sessions"
echo "  Enter  Switch to session terminal"
echo "  r      Rename session"
echo "  d      Kill session"
echo "  c      Cleanup stale/ended"
echo "  q      Quit"
echo
echo "To uninstall: bash $(dirname "$0")/uninstall.sh"
