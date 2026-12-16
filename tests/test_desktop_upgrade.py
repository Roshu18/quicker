import json
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch, Mock
from urllib.parse import urlparse, parse_qs

import numpy as np

from quicker import control, meter, review
from quicker.adapters import windows_desktop as windows, input_device as device
from quicker.assistant import desktop_link
from quicker.command_runner import CommandRunner
from quicker.script_parser import parse_script
from quicker.visual_delta import to_gray
from quicker.watch import Watch


class Upgrade(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        for module, key, value in (
            (control, "HOME", self.folder),
            (control, "SIGNAL", self.folder / "stop"),
            (control, "PREFS", self.folder / "preferences.json"),
            (meter, "FILE", self.folder / "task.json"),
        ):
            active = patch.object(module, key, value)
            active.start()
            self.addCleanup(active.stop)
        self.runner = CommandRunner()
        self.runq = self.runner.run_script
        control.begin()
        self.addCleanup(control.local.__dict__.clear)

    def test_desktop_handoff_quotes_user_text(self):
        query = "How? &q=2\n; café 💜"
        link = urlparse(desktop_link("Guide", query, 123))
        self.assertEqual((link.scheme, link.netloc, link.path), ("claude", "claude.ai", "/new"))
        self.assertEqual(list(parse_qs(link.query)), ["q"])
        (prompt,) = parse_qs(link.query)["q"]
        self.assertTrue(prompt.endswith(query))
        self.assertNotIn("123", prompt)
        self.assertLess(len(prompt) - len(query), 120)
        self.assertNotIn("123", desktop_link("Ask", query, 123))
        with self.assertRaises(ValueError):
            desktop_link("Act", "x" * 15000)

    def test_stop_interrupts_wait_and_aborts_batch(self):
        mock = self.runner.verbs["marker"] = Mock()
        thread = threading.Timer(0.08, control.stop)
        thread.start()
        result = self.runq("wait 5; marker")
        thread.join()
        self.assertIn("stopped by user", result)
        mock.assert_not_called()
        self.assertEqual(self.runq("done"), "ok")

    def test_nested_scripts_check_stop(self):
        self.runner.session.macros["steps"] = "cancel; marker"
        self.runner.verbs["cancel"] = lambda *_: control.stop()
        mock = self.runner.verbs["marker"] = Mock()
        self.assertIn("stopped", self.runq("run steps; marker"))
        mock.assert_not_called()

    def test_open_wrong_app_does_not_type(self):
        ticks = iter(range(0, 1000, 10))
        fake = windows.DesktopWindow(8, "Claude")
        with (
            patch.object(windows, "open_target"),
            patch.object(windows, "list_windows", return_value=[fake]),
            patch("quicker.verbs.system_verbs.time.monotonic", side_effect=lambda: next(ticks)),
            patch.object(device, "type_text") as send,
        ):
            self.assertIn("could not verify", self.runq("open notepad; type incorrect"))
            self.assertIn("target closed", self.runq("type incorrect"))
            send.assert_not_called()

    def test_open_activates_new_matching_window(self):
        old = windows.DesktopWindow(1, "Claude")
        new = windows.DesktopWindow(2, "Untitled")
        with (
            patch.object(windows, "open_target"),
            patch.object(windows, "list_windows", side_effect=[[old], [old, new]]),
            patch.object(windows, "is_shown", return_value=True),
            patch.object(windows, "process_of", return_value=22),
            patch.object(windows, "foreground_window", side_effect=[old, new]),
            patch.object(windows, "focus_window") as focus,
            patch("quicker.verbs.system_verbs.executable_name", return_value="notepad"),
            patch("quicker.verbs.system_verbs.came_to_front", return_value=True),
        ):
            self.assertIn("focused 2", self.runq("open notepad.exe"))
            focus.assert_called_once_with(new)
            self.assertEqual(self.runner.session.target_pid, 22)
            self.assertEqual(self.runq("target off"), "unpinned")

    def test_guard_fails_on_focus_change(self):
        control.local.expected = 101
        with (
            patch.object(device.user32, "GetForegroundWindow", return_value=202),
            patch.object(device.user32, "SendInput") as send,
        ):
            with self.assertRaises(RuntimeError):
                device.type_text("oops")
            send.assert_not_called()

    def test_fast_unicode_batches(self):
        self.runq("speed fast; pointer smooth")
        with patch.object(device, "send_inputs") as send:
            device.type_text("a" * 511 + "💜" + "c")
            self.assertEqual([len(row.args[0]) for row in send.call_args_list], [1026, 2])
        self.assertEqual(control.preferences()["pointer"], "smooth")
        self.assertTrue(self.runq("speed invalid").startswith("!"))

    def test_overlay_payload_is_not_executed(self):
        with patch("quicker.overlays.show", return_value="") as show:
            self.assertEqual(self.runq('answer "two; commands"; point 2 3; highlight 10 20 45 32; clear'), "ok")
            self.assertEqual(show.call_count, 4)
            self.assertEqual(show.call_args_list[0].kwargs, {"text": "two; commands"})
            self.assertEqual(show.call_args_list[1].args, ("point", (2, 3), ""))
        self.assertNotIn("commands", (self.folder / "actions.jsonl").read_text())
        self.assertTrue(self.runq("highlight 2 2 -1 20").startswith("!"))

    def test_sensitive_commands_block_before_input(self):
        self.runner.session.desktop_snapshots.previous.lines_by_ref["3"] = "3 btn Send"
        with patch.object(review, "confirm", side_effect=PermissionError("declined")) as confirm:
            for script in (
                "click 3",
                "key shift+delete",
                "ps Remove-Item",
                "click Send",
                "py print(1)",
                "click 100 300",
            ):
                self.assertIn("declined", self.runq(script))
            self.assertEqual(confirm.call_count, 6)
        self.assertFalse(review.reason(self.runner.session, parse_script("point Send")[0]))

    def test_meter_limit_and_end(self):
        control.save(dict(control.DEFAULTS, turns=2))
        meter.start()
        with patch.object(review, "confirm") as approve, patch("quicker.overlays.show", return_value=""):
            self.runq("done; done")
            self.runq("done")
            approve.assert_not_called()
            self.runq("answer testing")
            approve.assert_called_once()
            self.runq("done")
        self.assertEqual(meter.read()["calls"], 3)
        self.assertIn("end", meter.read())

    def test_cache_is_fresh_and_window_bound(self):
        watch = Watch()
        with patch.object(windows.user32, "GetForegroundWindow", return_value=4):
            watch.snapshot = 4, time.monotonic(), ["item"]
            self.assertEqual(watch.get(4), ["item"])
            self.assertIsNone(watch.get(2))
            watch.snapshot = 4, time.monotonic() - 1, ["item"]
            self.assertIsNone(watch.get(4))
            watch.invalidate()
            self.assertIsNone(watch.snapshot)

    def test_corrupt_settings_are_safe(self):
        control.PREFS.write_text(json.dumps({"pointer": "oops", "turns": False, "paper": "blue"}))
        self.assertEqual(control.preferences(), control.DEFAULTS)

    def test_grayscale_exact_including_strided_pixels(self):
        frame = np.random.default_rng(12).integers(0, 256, (67, 79, 4), dtype=np.uint8)
        for sample in (frame, frame[::4, ::4]):
            np.testing.assert_array_equal(to_gray(sample), sample[..., :3].mean(axis=2).astype(np.int16))
