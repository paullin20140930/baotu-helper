import unittest
from unittest.mock import Mock, patch

from PIL import Image

from mhxy import game, game_exit
from tests.fixture_paths import TIANDI, STARS, NOTICES


def row(count):
    return (25 + 174 * count, 41), [(5 + 174 * i, 42) for i in range(1, count + 1)]


class ExitTabTests(unittest.TestCase):
    def test_four_tabs_in_recorded_windows(self):
        # Some fixtures include another window to the left of the game.
        for path, left in [(TIANDI/"dizhou_bottom.jpg", 0), (STARS/"rooster.jpg", 0),
                           (NOTICES/"demon_king.jpg", 680), (NOTICES/"yacha.jpg", 322),
                           (NOTICES/"stars.jpg", 678), (NOTICES/"disha_huaguoshan.jpg", 568)]:
            with self.subTest(path=path), Image.open(path) as image:
                plus, tabs = game._exit_strip(image.crop((left, 0, image.width, 85)))
                self.assertEqual(len(tabs), 4)
                self.assertAlmostEqual(plus[0] - tabs[-1][0], 20, delta=1)
                self.assertEqual([b[0]-a[0] for a,b in zip(tabs, tabs[1:])], [174]*3)

    def test_missed_icons_and_unsupported_counts(self):
        plus, tabs = row(4)
        for strip in [row(0), row(6), (plus, tabs[1:]), (plus, tabs[:-1]),
                      (plus, tabs[::3]), (plus, tabs[-1:])]:
            with patch.object(game, "tab_controls", return_value=strip):
                self.assertIsNone(game._exit_strip(None))

    def setUp(self):
        def mock(target, **kwargs):
            patcher = patch(target, **kwargs)
            self.addCleanup(patcher.stop)
            return patcher.start()

        self.user = mock("mhxy.game.ctypes.windll", create=True).user32
        self.user.GetForegroundWindow.return_value = 7
        self.user.IsIconic.return_value = False
        self.pid = mock("mhxy.game.window_pid", return_value=11)
        self.title = mock("mhxy.game.caption", return_value="A")
        mock("mhxy.game.identity", return_value="game")
        mock("mhxy.game.bounds", return_value=(10, 20, 1046, 851))
        mock("PIL.ImageGrab.grab")
        mock("mhxy.game.time.sleep")
        mock("mhxy.game.time.monotonic", side_effect=range(100))
        self.click = mock("mhxy.game.click_button", return_value=True)
        self.confirm = mock("mhxy.game.confirm", return_value=True)
        self.strip = mock("mhxy.game.tab_controls", return_value=row(4))

    def run_exit(self):
        self.debug = Mock()
        game.close_clients({7: ("game", 11, "A")}, "game", self.debug)
        self.assertFalse(any("异常" in args[0][0] for args in self.debug.record.call_args_list))

    def test_close_four_with_changing_titles(self):
        def confirm(*args, **kwargs):
            n = len(self.strip.return_value[1])
            self.title.return_value = str(n)
            self.strip.return_value = row(n-1)
            return False  # title changed during confirmation
        self.confirm.side_effect = confirm
        self.run_exit()
        self.assertEqual([c.args[5] for c in self.click.call_args_list],
                         [row(n)[1][-1] for n in (4, 3, 2)])
        self.assertEqual(self.confirm.call_count, 4)
        self.user.PostMessageW.assert_called_once()

    def test_immediate_close_without_dialog(self):
        self.strip.return_value = row(2)
        self.click.side_effect = lambda *a, **kw: setattr(self.strip, "return_value", row(1)) or True
        self.confirm.side_effect = [False, True]
        self.run_exit()
        self.assertEqual(self.confirm.call_count, 2)
        self.user.PostMessageW.assert_called_once()

    def test_no_progress(self):
        self.run_exit()
        self.click.assert_called_once()
        self.user.PostMessageW.assert_not_called()

    def test_unexpected_drop(self):
        self.confirm.side_effect = lambda *a, **kw: setattr(self.strip, "return_value", row(2))
        self.run_exit()
        self.click.assert_called_once()
        self.user.PostMessageW.assert_not_called()

    def test_window_reused(self):
        self.pid.return_value = 12
        self.run_exit()
        self.click.assert_not_called()
        self.user.PostMessageW.assert_not_called()

    def test_focus_lost(self):
        self.user.GetForegroundWindow.return_value = 123
        self.run_exit()
        self.click.assert_not_called()
        self.user.PostMessageW.assert_not_called()

    def test_strip_changed_before_click(self):
        self.strip.side_effect = [row(4), row(3)]
        self.run_exit()
        self.click.assert_not_called()
        self.user.PostMessageW.assert_not_called()

    def test_single_window(self):
        self.strip.return_value = row(1)
        self.run_exit()
        self.click.assert_not_called()
        self.user.PostMessageW.assert_called_once()
        self.confirm.assert_called_once()

    def test_click_refused(self):
        self.click.return_value = False
        self.run_exit()
        self.confirm.assert_not_called()
        self.user.PostMessageW.assert_not_called()

    @patch.object(game, "windows", return_value={7: "game", 8: "game"})
    def test_second_window_recovers_after_empty_foreground(self, windows):
        self.strip.return_value = row(1)
        def foreground():
            # First activation of the second window coincides with the
            # previous window disappearing, then the next attempt succeeds.
            return {1: 7, 2: None, 3: 8}[self.user.SetForegroundWindow.call_count]

        self.user.GetForegroundWindow.side_effect = foreground
        game.close_clients(dict.fromkeys((7, 8), ("game", 11, "A")), "game")
        self.assertEqual([c.args[0].value for c in self.user.PostMessageW.call_args_list], [7, 8])
        self.assertEqual(self.user.SetForegroundWindow.call_count, 3)

    def test_empty_foreground_retries_are_bounded(self):
        self.user.GetForegroundWindow.return_value = None
        self.run_exit()
        self.assertEqual(self.user.SetForegroundWindow.call_count, 4)
        self.click.assert_not_called()
        self.user.PostMessageW.assert_not_called()

    def test_other_window_takes_focus_during_wait(self):
        self.user.GetForegroundWindow.side_effect = [None, 99]
        self.run_exit()
        self.user.SetForegroundWindow.assert_called_once()
        self.click.assert_not_called()
        self.user.PostMessageW.assert_not_called()

    def test_unrecognized_strip_is_logged_without_clicking(self):
        self.strip.return_value = (None, [])
        self.run_exit()
        self.click.assert_not_called()
        self.user.PostMessageW.assert_not_called()
        self.debug.snapshot.assert_called_once()
        self.assertEqual(self.debug.snapshot.call_args.args[1], "unrecognized_tabs")
        self.assertTrue(any("count=0" in c.args[1] for c in self.debug.record.call_args_list))

    @patch.object(game_exit, "bounds", return_value=(10, 20, 1046, 851))
    @patch.object(game_exit, "exit_template_point")
    @patch.object(game_exit, "click_button")
    def test_exit_menu_masks_tab_strip(self, menu_click, template, bounds):
        self.strip.return_value = row(2)
        point = (345, 646)
        template.side_effect = [point, None, None, None]
        self.confirm.side_effect = game_exit.confirm

        def open_menu(*args, **kwargs):
            self.title.return_value = "B"
            self.strip.return_value = (None, [])
            return True

        def exit_account(*args, **kwargs):
            self.strip.return_value = row(1)
            return True

        self.click.side_effect = open_menu
        menu_click.side_effect = exit_account
        with patch("PIL.ImageGrab.grab", side_effect=lambda bbox, **kw:
                   Image.new("RGB", (bbox[2]-bbox[0], bbox[3]-bbox[1]))):
            self.run_exit()
        self.assertEqual(self.click.call_args.args[5], (353, 42))
        menu_click.assert_called_once()
        self.assertEqual(menu_click.call_args.args[5], point)
        self.assertTrue(menu_click.call_args.kwargs["exit_click"])
        self.user.PostMessageW.assert_called_once()

    @patch.object(game, "windows", return_value={8: "game"})
    def test_wait_for_hidden_window_and_stable_focus(self, windows):
        self.strip.return_value = row(1)
        self.user.IsWindowVisible.side_effect = [True, False, False, False, False]
        transition = iter([None, 12845376, 12845376])

        def foreground():
            if self.user.SetForegroundWindow.call_count == 2:
                self.assertEqual(windows.call_count, 5)
                return 8
            if windows.called:
                return next(transition)
            return 7

        self.user.GetForegroundWindow.side_effect = foreground
        with patch.object(game.time, "monotonic", side_effect=[i * .25 for i in range(24)]):
            game.close_clients(dict.fromkeys((7, 8), ("game", 11, "A")), "game")
        self.assertEqual([c.args[0].value for c in self.user.PostMessageW.call_args_list], [7, 8])
        self.assertEqual(self.user.SetForegroundWindow.call_count, 2)
