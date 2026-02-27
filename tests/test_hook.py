"""Tests for clantern.hook — AppleScript escaping and notification building."""

from unittest.mock import patch, MagicMock

from clantern.hook import _escape_applescript, _notify_macos


class TestEscapeApplescript:
    def test_normal_string(self):
        assert _escape_applescript("hello world") == "hello world"

    def test_double_quotes(self):
        assert _escape_applescript('say "hello"') == 'say \\"hello\\"'

    def test_backslashes(self):
        assert _escape_applescript("path\\to\\file") == "path\\\\to\\\\file"

    def test_both_quotes_and_backslashes(self):
        result = _escape_applescript('a\\b"c')
        assert result == 'a\\\\b\\"c'

    def test_empty_string(self):
        assert _escape_applescript("") == ""


class TestNotifyMacos:
    @patch("clantern.hook.platform")
    def test_skips_non_darwin(self, mock_platform):
        mock_platform.system.return_value = "Linux"
        # Should not raise, just return
        _notify_macos("title", "message")

    @patch("clantern.hook.platform")
    @patch("clantern.hook.subprocess.Popen")
    def test_builds_correct_command(self, mock_popen, mock_platform):
        mock_platform.system.return_value = "Darwin"
        _notify_macos("Claude Code", "Task done")
        mock_popen.assert_called_once()
        cmd = mock_popen.call_args[0][0]
        assert cmd[0] == "osascript"
        assert cmd[1] == "-e"
        assert 'display notification "Task done" with title "Claude Code"' in cmd[2]

    @patch("clantern.hook.platform")
    @patch("clantern.hook.subprocess.Popen")
    def test_escapes_quotes_in_message(self, mock_popen, mock_platform):
        mock_platform.system.return_value = "Darwin"
        _notify_macos('My "App"', 'He said "hi"')
        cmd = mock_popen.call_args[0][0]
        script = cmd[2]
        # Quotes should be escaped in the AppleScript
        assert '\\"' in script
        assert 'He said \\"hi\\"' in script
        assert 'My \\"App\\"' in script
