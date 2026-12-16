import unittest
from unittest import mock

from quicker import control, review
from quicker.command_runner import CommandRunner


class ReviewBypassTest(unittest.TestCase):
    def run_with(self, mode):
        prefs = {**control.DEFAULTS, "review": mode}
        runner = CommandRunner()
        with mock.patch.object(control, "preferences", return_value=prefs), \
                mock.patch.object(review, "reason", return_value="Run code"), \
                mock.patch.object(review, "confirm") as confirm, \
                mock.patch.object(review, "audit"):
            reply = runner.run_script("pwd")
        return reply, confirm

    def test_ask_mode_prompts(self):
        _, confirm = self.run_with("ask")
        confirm.assert_called_once()

    def test_always_mode_skips_prompt(self):
        reply, confirm = self.run_with("always")
        confirm.assert_not_called()
        self.assertFalse(reply.startswith("!"))

    def test_scripts_cannot_turn_on_bypass(self):
        reply = CommandRunner().run_script("review always")
        self.assertTrue(reply.startswith("!"))

    def test_allow_always_exit_code_saves_preference(self):
        proc = mock.MagicMock()
        proc.__enter__.return_value = proc
        proc.poll.return_value = review.ALLOW_ALWAYS
        proc.returncode = review.ALLOW_ALWAYS
        with mock.patch.object(review.subprocess, "Popen", return_value=proc), \
                mock.patch.object(control, "save") as save:
            review.confirm("Run code", "py x")
        self.assertEqual(save.call_args.args[0]["review"], "always")
