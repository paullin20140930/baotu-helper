"""Exit orchestration regression: the selected window list stays authoritative."""
import unittest
from unittest.mock import Mock, patch

from mhxy import game


class ExitRetryTests(unittest.TestCase):
    def setUp(self):
        def mocked(name, **kwargs):
            p = patch.object(game, name, **kwargs)
            self.addCleanup(p.stop)
            return p.start()
        dll = patch.object(game.ctypes, "windll", create=True)
        self.addCleanup(dll.stop)
        self.user = dll.start().user32
        mocked("window_pid", return_value=11)
        mocked("identity", return_value="game")
        mocked("caption", return_value="A")
        self.split = mocked("_split_exit_window")
        self.close = mocked("_close_window")
        self.status = mocked("_exit_status", side_effect=lambda user, selected, *a: (
            set(), set(), {h: "closed" for h in selected}))
        sleep = patch.object(game.time, "sleep")
        self.addCleanup(sleep.stop)
        sleep.start()
        self.target = ("game", 11, "A")
        self.debug = Mock()

    def test_retries_after_other_selected_windows_close(self):
        # Reproduce the log: one 4-tab group succeeds; the other source's
        # initial read fails until its neighbors are closed.
        def split(user, hwnd, target, tracked, log, *args):
            if hwnd == 7:
                tracked.update({h: self.target for h in (9, 10, 11)})
            elif hwnd == 8 and not self.close.call_count:
                raise game._ExitRetryable("无法确认完整 Tab 栏")
        self.split.side_effect = split
        tracked = dict.fromkeys((7, 8), self.target)
        game.close_clients(tracked.copy(), "game", self.debug, tracked)
        self.assertEqual([c.args[1] for c in self.split.call_args_list], [7, 8, 8])
        self.assertEqual([c.args[1] for c in self.close.call_args_list], [7, 9, 10, 11, 8])
        self.assertEqual(set(tracked), {7, 8, 9, 10, 11})

    def test_retry_is_bounded_when_no_progress(self):
        self.split.side_effect = game._ExitRetryable("无安全拖出空间")
        game.close_clients({7: self.target}, "game", self.debug)
        self.assertEqual(self.split.call_count, 2)
        self.close.assert_not_called()
        self.assertTrue(any("连续两轮" in c.args[1] for c in self.debug.record.call_args_list))

    def test_unsafe_post_drag_failure_is_never_retried(self):
        def split(user, hwnd, *args):
            if hwnd == 7:
                raise game._ExitInterrupted("拆分新增窗口未确认")
        self.split.side_effect = split
        game.close_clients(dict.fromkeys((7, 8), self.target), "game", self.debug)
        self.assertEqual([c.args[1] for c in self.split.call_args_list], [7, 8])
        self.assertEqual([c.args[1] for c in self.close.call_args_list], [8])

    def test_retry_after_successful_close_frees_drag_space(self):
        def split(user, hwnd, *args):
            if hwnd == 7 and not self.close.called:
                raise game._ExitRetryable("无安全拖出空间")
        self.split.side_effect = split
        game.close_clients(dict.fromkeys((7, 8), self.target), "game", self.debug)
        self.assertEqual([c.args[1] for c in self.close.call_args_list], [8, 7])

    def test_identity_mismatch_does_not_click(self):
        game.window_pid.side_effect = lambda h: 99 if h == 7 else 11
        game.close_clients(dict.fromkeys((7, 8), self.target), "game", self.debug)
        self.assertEqual([c.args[1] for c in self.split.call_args_list], [8])
        self.assertEqual([c.args[1] for c in self.close.call_args_list], [8])


class ExitInitialReadTests(unittest.TestCase):
    def test_initial_strip_failure_saves_diagnostics_without_click(self):
        user = Mock()
        user.GetForegroundWindow.return_value = 7
        user.IsIconic.return_value = False
        debug, log = Mock(), Mock()
        with patch.object(game, "window_pid", return_value=11), \
             patch.object(game, "identity", return_value="game"), \
             patch.object(game, "bounds", return_value=(10,20,810,680)), \
             patch.object(game, "tab_controls", return_value=(None, [])), \
             patch.object(game.time, "sleep"), patch("PIL.ImageGrab.grab") as grab:
            with self.assertRaises(game._ExitRetryable):
                game._split_exit_window(user, 7, ("game",11,"A"), {}, log, debug)
            debug.snapshot.assert_called_once_with(7, "split_unrecognized_tabs", grab.return_value)
        user.mouse_event.assert_not_called()
        user.PostMessageW.assert_not_called()
        self.assertIn("count=0", log.call_args.args[1])
