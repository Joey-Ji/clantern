"""Tests for clantern.hooks_installer — hook merging and idempotency."""

import copy

from clantern.hooks_installer import merge_hooks, HOOK_DEFS


class TestMergeHooks:
    def test_adds_all_hooks_to_empty(self):
        settings = {}
        result = merge_hooks(settings, "/usr/local/bin/clantern-hook")
        assert "hooks" in result
        for event_name, _ in HOOK_DEFS:
            assert event_name in result["hooks"]
            assert len(result["hooks"][event_name]) == 1
            entry = result["hooks"][event_name][0]
            assert entry["hooks"][0]["command"] == "/usr/local/bin/clantern-hook"

    def test_idempotent(self):
        """Running merge_hooks twice should not duplicate hooks."""
        settings = {}
        merge_hooks(settings, "/usr/local/bin/clantern-hook")
        first_pass = copy.deepcopy(settings)
        merge_hooks(settings, "/usr/local/bin/clantern-hook")
        assert settings == first_pass

    def test_preserves_existing_hooks(self):
        """Existing non-clantern hooks should not be removed."""
        settings = {
            "hooks": {
                "SessionStart": [
                    {
                        "matcher": "",
                        "hooks": [{"type": "command", "command": "my-other-hook"}],
                    }
                ],
            }
        }
        merge_hooks(settings, "/usr/local/bin/clantern-hook")
        # Should have both the existing hook and the new clantern hook
        assert len(settings["hooks"]["SessionStart"]) == 2

    def test_preserves_non_hook_settings(self):
        """Other settings keys should not be modified."""
        settings = {"theme": "dark", "hooks": {}}
        merge_hooks(settings, "/usr/local/bin/clantern-hook")
        assert settings["theme"] == "dark"
