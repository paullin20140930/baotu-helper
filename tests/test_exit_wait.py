import unittest
from unittest.mock import Mock, patch

from mhxy import game


class ExitWaitTests(unittest.TestCase):
    @patch.object(game.ctypes, "windll", create=True)
    @patch.object(game.time, "monotonic")
    @patch.object(game, "windows", return_value={1: "game", 2: "game"})
    @patch.object(game, "window_pid", return_value=11)
    def test_final_count(self, pid, windows, clock, dll):
        for statuses, times, count in (
            ([False, False], [0], 2),
            ([True, True, False, True, False, False], [0, 0, 3], 2),
            ([False, True, False, True], [0, 0, 5], 1),
        ):
            with self.subTest(count=count, times=times):
                controls = game.GameControls.__new__(game.GameControls)
                controls.header = Mock()
                controls.state = Mock()
                worker = Mock()
                worker.is_alive.return_value = False
                clock.side_effect = times
                dll.user32.IsWindow.side_effect = statuses
                controls.check_exit(worker, dict.fromkeys((1, 2), ("game", 11, "A")), "game", Mock())
                for _ in range(len(statuses) // 2 - 1):
                    controls.state.assert_not_called()
                    delay, callback, *args = controls.header.after.call_args[0]
                    self.assertEqual(delay, 250)
                    callback(*args)
                controls.state.assert_called_once()
                self.assertIn(f"已关闭 {count}/2", controls.state.call_args[0][1])

    @patch.object(game.ctypes, "windll", create=True)
    @patch.object(game, "windows", return_value={2: "game"})
    @patch.object(game, "window_pid", return_value=11)
    def test_hidden_shared_process_and_reused_handle(self, pid, windows, dll):
        controls = game.GameControls.__new__(game.GameControls)
        controls.header = Mock()
        controls.state = Mock()
        worker = Mock()
        worker.is_alive.return_value = False
        user = dll.user32
        user.IsWindow.return_value = True
        user.IsWindowVisible.return_value = False
        selected = dict.fromkeys((1, 2), ("game", 11, "A"))
        controls.check_exit(worker, selected, "game", Mock())
        controls.state.assert_not_called()
        _, callback, *args = controls.header.after.call_args.args
        self.assertEqual(args[-1], {1})
        args[-2] = 0
        callback(*args)
        self.assertIn("已关闭 1/2", controls.state.call_args.args[1])
        user.IsWindowVisible.return_value = True
        callback(*args)
        self.assertIn("已关闭 0/2", controls.state.call_args.args[1])
        pid.return_value = 22
        callback(*args)
        self.assertIn("已关闭 2/2", controls.state.call_args.args[1])
