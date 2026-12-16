import unittest

from quicker.action_followup import Surface, surface_acted_on
from quicker.adapters.windows_desktop import DesktopWindow, FileDialog, best_window_match, pick_file_dialog
from quicker.script_parser import parse_script
from quicker.verbs.screen_verbs import parse_filepick_arguments

MAIN = DesktopWindow(100, "Claude", 0, "Chrome_WidgetWin_1")
BROWSER = DesktopWindow(200, "Chat with Claude - Edge", 0, "Chrome_WidgetWin_1")
OPEN_DIALOG = DesktopWindow(300, "Open", 100, "#32770")
OPENAI_TAB = DesktopWindow(400, "OpenAI docs - Edge", 0, "Chrome_WidgetWin_1")


def file_dialog(handle: int, owners: tuple[int, ...], process_id: int) -> FileDialog:
    return FileDialog(DesktopWindow(handle, "Open", owners[0] if owners else 0, "#32770"), 1, 2, owners, process_id)


class WindowMatchTest(unittest.TestCase):
    def test_exact_title_beats_earlier_partial_match(self) -> None:
        self.assertEqual(best_window_match([BROWSER, MAIN], "claude"), MAIN)

    def test_partial_match_keeps_front_to_back_order(self) -> None:
        self.assertEqual(best_window_match([BROWSER, MAIN], "clau"), BROWSER)

    def test_owned_dialog_is_found_by_title_or_id(self) -> None:
        windows = [OPEN_DIALOG, MAIN]
        self.assertEqual(best_window_match(windows, "Open"), OPEN_DIALOG)
        self.assertEqual(best_window_match(windows, "300"), OPEN_DIALOG)

    def test_exact_dialog_title_beats_partial_main_window_title(self) -> None:
        self.assertEqual(best_window_match([OPENAI_TAB, OPEN_DIALOG, MAIN], "open"), OPEN_DIALOG)

    def test_main_window_beats_dialog_on_equal_partial_match(self) -> None:
        dialog = DesktopWindow(301, "Claude settings", 100, "#32770")
        main = DesktopWindow(101, "Claude app", 0, "Chrome_WidgetWin_1")
        self.assertEqual(best_window_match([dialog, main], "claude"), main)

    def test_no_match_is_none(self) -> None:
        self.assertIsNone(best_window_match([MAIN], "notepad"))


class FileDialogChoiceTest(unittest.TestCase):
    def test_pinned_window_takes_its_own_dialog_not_another_apps(self) -> None:
        other_app, mine = file_dialog(10, (900,), 9), file_dialog(11, (100,), 1)
        self.assertEqual(pick_file_dialog([other_app, mine], pinned=100, pinned_process=1, foreground=900), mine)

    def test_pinned_window_without_dialog_picks_nothing(self) -> None:
        self.assertIsNone(pick_file_dialog([file_dialog(10, (900,), 9)], pinned=100, pinned_process=1, foreground=0))

    def test_pinned_dialog_itself_is_preferred(self) -> None:
        sibling, pinned = file_dialog(10, (100,), 1), file_dialog(11, (100,), 1)
        self.assertEqual(pick_file_dialog([sibling, pinned], pinned=11, pinned_process=1, foreground=0), pinned)

    def test_same_app_dialog_without_owner_counts_for_pinned_window(self) -> None:
        ownerless = file_dialog(12, (), 1)
        self.assertEqual(pick_file_dialog([ownerless], pinned=100, pinned_process=1, foreground=0), ownerless)

    def test_unpinned_prefers_dialog_of_foreground_window(self) -> None:
        other_app, foreground_app = file_dialog(10, (900,), 9), file_dialog(11, (100,), 1)
        self.assertEqual(pick_file_dialog([other_app, foreground_app], pinned=0, pinned_process=0, foreground=100), foreground_app)

    def test_unpinned_takes_a_single_dialog_but_not_one_of_several(self) -> None:
        single = file_dialog(10, (900,), 9)
        self.assertEqual(pick_file_dialog([single], pinned=0, pinned_process=0, foreground=5), single)
        self.assertIsNone(pick_file_dialog([single, file_dialog(11, (800,), 8)], pinned=0, pinned_process=0, foreground=5))


class FilepickArgumentsTest(unittest.TestCase):
    def test_default_mode_is_open_and_spaces_are_kept(self) -> None:
        self.assertEqual(parse_filepick_arguments(("C:\\My", "Files\\a.png")), ("open", "C:\\My Files\\a.png"))

    def test_save_mode(self) -> None:
        self.assertEqual(parse_filepick_arguments(("save", "C:\\out\\b.txt")), ("save", "C:\\out\\b.txt"))

    def test_file_named_like_a_mode_is_a_path(self) -> None:
        self.assertEqual(parse_filepick_arguments(("save.txt",)), ("open", "save.txt"))

    def test_quoted_path_from_script(self) -> None:
        command = parse_script('filepick save "C:\\a b\\c.txt"')[0]
        self.assertEqual(parse_filepick_arguments(command.arguments), ("save", "C:\\a b\\c.txt"))

    def test_missing_path_is_an_error(self) -> None:
        for arguments in ((), ("save",), ("open",)):
            with self.assertRaises(ValueError):
                parse_filepick_arguments(arguments)


class DialogVerbSurfaceTest(unittest.TestCase):
    def test_filepick_settles_like_background_actions_and_forced_keys_like_keys(self) -> None:
        self.assertIs(surface_acted_on(parse_script("filepick C:\\a.png")[0]), Surface.BACKGROUND)
        self.assertIs(surface_acted_on(parse_script("type! hi")[0]), Surface.DESKTOP)
        self.assertIs(surface_acted_on(parse_script("key! enter")[0]), Surface.DESKTOP)
        self.assertIs(surface_acted_on(parse_script("wins!")[0]), Surface.NONE)


if __name__ == "__main__":
    unittest.main()
