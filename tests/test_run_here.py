import json
import threading
import unittest
from unittest import mock

from quicker import assistant


class RunHereTest(unittest.TestCase):
    def test_command_loads_only_quicker(self):
        with mock.patch.object(assistant, "claude_executable", return_value="claude.exe"):
            command = assistant.claude_command("do it", "haiku")
        self.assertIn("--strict-mcp-config", command)
        self.assertEqual(command[command.index("--allowedTools") + 1], "mcp__quicker__computer")
        self.assertEqual(command[command.index("--model") + 1], "haiku")
        self.assertIn("quicker", json.loads(command[command.index("--mcp-config") + 1])["mcpServers"])

    def test_default_model_adds_no_flag(self):
        with mock.patch.object(assistant, "claude_executable", return_value="claude.exe"):
            self.assertNotIn("--model", assistant.claude_command("x"))

    def test_stream_events_become_panel_events(self):
        step = {"type": "assistant", "message": {"content": [
            {"type": "tool_use", "name": "mcp__quicker__computer", "input": {"script": "open calc; click Seven"}}]}}
        self.assertEqual(assistant.describe_event(step), ("step", "open calc"))
        done = {"type": "result", "subtype": "success", "result": "It shows 42.", "is_error": False}
        self.assertEqual(assistant.describe_event(done), ("done", "It shows 42."))
        failed = {"type": "result", "subtype": "error_max_turns", "is_error": True}
        self.assertEqual(assistant.describe_event(failed)[0], "failed")
        self.assertIsNone(assistant.describe_event({"type": "system"}))

    def test_missing_claude_reports_failure(self):
        events = mock.Mock()
        with mock.patch.object(assistant, "claude_executable", return_value=""):
            assistant.run_task(events, threading.Event(), "Auto", "hi")
        kinds = [call.args[0][1] for call in events.put.call_args_list]
        self.assertEqual(kinds, ["failed"])

    def test_auto_mode_prompt(self):
        self.assertTrue(assistant.prompt_for("Auto", "open github").startswith("(Quicker · Auto)"))
