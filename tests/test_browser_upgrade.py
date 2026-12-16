import unittest
from unittest.mock import patch, Mock

from quicker.adapters.browser import Browser, BrowserError
from quicker.command_runner import CommandRunner


class BrowserUpgrade(unittest.TestCase):
    def test_expected_result_replaces_generic_wait(self):
        runner = CommandRunner()
        browser = runner.session.browser = Mock()
        runner.session.page_snapshots.previous.targets_by_ref["w1"] = "item"
        with patch("quicker.command_runner.review.audit"), patch("quicker.command_runner.meter.count"):
            self.assertEqual(runner.run_script('click w1; wait page "Item ready"; done'), "ok")
            browser.wait_text.assert_called_once_with("item ready", 10)
            browser.settle.assert_not_called()
            self.assertEqual(runner.run_script("click w1; done"), "ok")
            browser.settle.assert_called_once()

    def test_wait_timeout_aborts_remaining_actions(self):
        runner = CommandRunner()
        browser = runner.session.browser = Mock()
        browser.wait_text.side_effect = TimeoutError("missing result")
        with patch("quicker.command_runner.review.audit"), patch("quicker.command_runner.meter.count"):
            self.assertIn("missing result", runner.run_script("wait page ready; wtype forbidden"))
        browser.insert_text.assert_not_called()

    def test_blocked_click_sends_no_input(self):
        browser = Browser()
        with patch.object(browser, "evaluate", return_value=None), patch.object(browser, "call") as send:
            with self.assertRaises(BrowserError):
                browser.click_element("stale")
            send.assert_not_called()

    def test_disconnected_send_is_not_replayed(self):
        browser = Browser()
        conn = Mock()
        conn.send.side_effect = OSError("disconnected")
        with patch.object(browser, "ensure_connection", return_value=conn) as connect:
            with self.assertRaises(BrowserError):
                browser.call("Input.insertText", {"text": "test"})
        self.assertEqual(connect.call_count, 1)
        self.assertEqual(conn.send.call_count, 1)

    def test_failed_navigation_does_not_read_prior_document(self):
        browser = Browser()
        with (
            patch.object(browser, "call", return_value={"errorText": "failed"}),
            patch.object(browser, "evaluate") as read,
        ):
            with self.assertRaises(BrowserError):
                browser.go_to("https://example.invalid")
            read.assert_not_called()
