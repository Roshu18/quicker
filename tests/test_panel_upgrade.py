import io
import json
import os
from pathlib import Path
import tempfile
import threading
import tomllib
import unittest
from unittest.mock import patch, Mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PyQt6.QtWidgets import QApplication, QDialog
from PyQt6.QtCore import Qt
from PyQt6.QtTest import QTest
from quicker import control, meter, assistant
from quicker.panel import Panel
from quicker.review_card import ReviewCard
import quicker_mcp


class Transport(unittest.TestCase):
    def test_mcp_negotiation(self):
        for ver in (*quicker_mcp.SUPPORTED, "unknown"):
            with patch("sys.stdout", new_callable=io.StringIO) as reply:
                quicker_mcp.handle(dict(method="initialize", id=5, params=dict(protocolVersion=ver)))
                data = json.loads(reply.getvalue())
            expected = quicker_mcp.PROTOCOL_VERSION if ver == "unknown" else ver
            self.assertEqual(data["result"]["protocolVersion"], expected)

    def test_config_formats_point_to_same_bridge(self):
        base = json.loads(assistant.mcp_config())["mcpServers"]["quicker"]
        code = json.loads(assistant.mcp_config("VS Code"))["servers"]["quicker"]
        toml = tomllib.loads(assistant.mcp_config("TOML"))["mcp_servers"]["quicker"]
        self.assertEqual(toml, base)
        self.assertEqual(code["args"], base["args"])
        for name in (base["command"], base["args"][0]):
            self.assertTrue(Path(name).is_file())

    def test_web_targets_open_only_known_urls(self):
        for site, url in assistant.WEB.items():
            copy, launch = Mock(), Mock()
            assistant.handoff(site, "Act", "example text", 144, copy, launch)
            launch.assert_called_once_with(url)
            self.assertNotIn("144", copy.call_args.args[0])
            self.assertIn("example text", copy.call_args.args[0])
        with self.assertRaises(ValueError):
            assistant.handoff("invalid", "Act", "example", 0, copy, launch)

    def test_clipboard_failure_keeps_destination_closed(self):
        launch = Mock()
        with self.assertRaises(OSError):
            assistant.handoff("ChatGPT", "Ask", "hey", 0, lambda _: False, launch)
        launch.assert_not_called()


class Desktop(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        cls.app.setQuitOnLastWindowClosed(False)

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        folder = Path(tmp.name)
        for module, key, value in [
            (control, "PREFS", folder / "prefs"),
            (control, "HOME", folder),
            (control, "SIGNAL", folder / "stop"),
            (meter, "FILE", folder / "task"),
        ]:
            ctx = patch.object(module, key, value)
            ctx.start()
            self.addCleanup(ctx.stop)
        self.panel = Panel(preview=True)
        self.panel.reveal()
        self.app.processEvents()
        self.addCleanup(self.panel.deleteLater)
        self.addCleanup(self.panel.hide_panel)

    def test_default_compact_and_expansion(self):
        p = self.panel
        self.assertTrue(p.compact)
        self.assertEqual(p.destination.text(), "Claude Code")
        self.assertEqual(p.mode, "Auto")
        QTest.keyClicks(p.quick, "a")
        self.assertFalse(p.compact)
        self.assertEqual(p.entry.toPlainText(), "a")
        QTest.keyClicks(p.entry, "bc")
        p.hide_panel()
        p.reveal()
        self.assertFalse(p.compact)
        self.assertEqual(p.entry.toPlainText(), "abc")

    def test_multiline_and_copy(self):
        p = self.panel
        p.select_destination("Any AI")
        p.choose("Ask")
        p.navigate("composer")
        QTest.keyClicks(p.entry, "hello")
        QTest.keyClick(p.entry, Qt.Key.Key_Return, Qt.KeyboardModifier.ShiftModifier)
        QTest.keyClicks(p.entry, "world")
        with patch.object(p, "copy", return_value=True) as copy, patch("os.startfile") as launch:
            p.submit()
            copy.assert_called_once_with("hello\nworld")
            launch.assert_not_called()
        self.assertEqual(p.previous_text, "hello\nworld")
        self.assertEqual(p.entry.toPlainText(), "")

    def test_limits_and_destination_persist(self):
        p = self.panel
        p.navigate("settings")
        p.set_pref("turns", 100)
        p.step(1)
        self.assertEqual(control.preferences()["turns"], 100)
        p.select_destination("ChatGPT")
        self.assertEqual(control.preferences()["destination"], "ChatGPT")
        p.reset()
        self.assertEqual(p.destination.text(), "ChatGPT")
        p.reset()
        self.assertEqual(p.destination.text(), "Claude Code")
        self.assertEqual(control.preferences(), control.DEFAULTS)

    def test_stale_voice_input_ignored_and_mute_on_hide(self):
        p = self.panel
        p.navigate("composer")
        p.mic = threading.Event()
        token = p.mic
        p.handle(token, "phrase", "one")
        p.hide_panel()
        p.handle(token, "phrase", "two")
        self.assertTrue(token.is_set())
        self.assertEqual(p.entry.toPlainText(), "one ")

    def test_review_early_and_enter_rejected(self):
        card = ReviewCard("Review", "key enter")
        card.show()
        card.approve()
        self.assertFalse(card.allow.isEnabled())
        card.deadline = 0
        card.update_countdown()
        QTest.keyClick(card, Qt.Key.Key_Return)
        self.assertTrue(card.isVisible())
        card.reject()
        self.assertEqual(card.result(), QDialog.DialogCode.Rejected)

    def test_settings_can_return_and_copy_configs(self):
        p = self.panel
        p.navigate("settings")
        p.navigate("connect")
        p.format("TOML")
        self.assertIn("mcp_servers", p.code.toPlainText())
        p.go_back()
        self.assertEqual(p.page, "settings")
        p.go_back()
        self.assertEqual(p.page, "composer")
