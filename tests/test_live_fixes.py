import json
import time
import unittest
from types import SimpleNamespace
from unittest import mock

from quicker import control, meter
from quicker.verbs import software_verbs, system_verbs


class LiveFixesTest(unittest.TestCase):
    def test_members_ignores_objects_without_quit(self):
        class Shell:
            def Quit(self):
                raise NameError("Name Quit not found")

        software_verbs.quit_if_application(Shell())  # must not raise

    def test_press_uses_the_whole_control_name(self):
        command = SimpleNamespace(arguments=("Open", "history", "flyout"))
        with mock.patch.object(software_verbs, "live_element") as live, \
                mock.patch.object(software_verbs.control_patterns, "press_element"):
            software_verbs.press(None, command)
        self.assertEqual(live.call_args.args[1], "Open history flyout")

    def test_start_app_id_prefers_exact_then_prefix(self):
        apps = [{"Name": "Calculator Plus", "AppID": "plus"}, {"Name": "Calculator", "AppID": "calc!App"}]
        done = SimpleNamespace(stdout=json.dumps(apps))
        with mock.patch("subprocess.run", return_value=done):
            self.assertEqual(system_verbs.start_app_id("calculator"), "calc!App")
            self.assertEqual(system_verbs.start_app_id("calc"), "plus")
            self.assertEqual(system_verbs.start_app_id("nothing"), "")

    def test_bypass_skips_call_limit_prompt(self):
        state = dict(start=time.time(), calls=5, last="x", limit=5, generation=control.generation())
        prefs = {**control.DEFAULTS, "review": "always"}
        with mock.patch.object(meter, "read", return_value=state), \
                mock.patch.object(meter, "store"), \
                mock.patch.object(control, "preferences", return_value=prefs), \
                mock.patch("quicker.review.confirm") as confirm:
            meter.count("see")
        confirm.assert_not_called()

    def test_hidden_page_is_brought_to_front_and_retried(self):
        from quicker.adapters.browser import Browser

        page = Browser.__new__(Browser)
        hidden = iter([None, True, True, False, [10, 20]])
        page.evaluate = mock.Mock(side_effect=lambda expr: next(hidden))
        page.call = mock.Mock()
        with mock.patch.object(control, "sleep"):
            self.assertEqual(page.evaluate_visible("center"), [10, 20])
        page.call.assert_called_once_with("Page.bringToFront")

    def test_watch_read_waits_for_a_fresh_sample(self):
        from quicker.watch import Watch

        w = Watch(frames=True)  # thread not started; simulate the sampler
        def sampler():
            time.sleep(0.1)
            with w.lock:
                w.changes.append("1.00 win 1 zoom 0 0 10 10")
                w.samples += 2
        import threading
        threading.Thread(target=sampler).start()
        self.assertIn("zoom", w.read())
