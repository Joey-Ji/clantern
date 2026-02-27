"""Hook registration logic for clantern.

Provides merge_hooks() to register clantern lifecycle hooks into
Claude Code's settings.json. Used by install.sh and install-hooks.sh.

Can also be run directly: python -m clantern.hooks_installer <hook_cmd>
"""

import json
import sys
from pathlib import Path

HOOK_DEFS = [
    ("SessionStart", ""),
    ("Notification", "*"),
    ("Stop", ""),
    ("UserPromptSubmit", ""),
    ("SessionEnd", ""),
]

MARKER = "clantern-hook"


def merge_hooks(settings: dict, hook_cmd: str) -> dict:
    """Merge clantern hooks into a settings dict. Returns the modified dict.

    Idempotent: if hooks are already present, they are not duplicated.
    """
    if "hooks" not in settings:
        settings["hooks"] = {}

    hooks = settings["hooks"]

    for event_name, matcher in HOOK_DEFS:
        if event_name not in hooks:
            hooks[event_name] = []

        already = False
        for group in hooks[event_name]:
            if isinstance(group, dict):
                for h in group.get("hooks", []):
                    if isinstance(h, dict) and MARKER in h.get("command", ""):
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

    return settings


def main() -> None:
    """CLI entry point: python -m clantern.hooks_installer <hook_cmd>"""
    if len(sys.argv) < 2:
        print("Usage: python -m clantern.hooks_installer <hook_cmd>", file=sys.stderr)
        sys.exit(1)

    hook_cmd = sys.argv[1]
    settings_path = Path.home() / ".claude" / "settings.json"

    if settings_path.exists():
        try:
            settings = json.loads(settings_path.read_text())
        except json.JSONDecodeError:
            print("Warning: could not parse settings.json, starting fresh", file=sys.stderr)
            settings = {}
    else:
        settings = {}

    settings = merge_hooks(settings, hook_cmd)
    settings_path.write_text(json.dumps(settings, indent=2) + "\n")


if __name__ == "__main__":
    main()
