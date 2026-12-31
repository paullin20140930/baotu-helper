import unittest
from unittest.mock import Mock, patch

from mhxy import game


class ExitWaitTests(unittest.TestCase):
    @patch.object(game.ctypes, "windll", create=True)
    @patch.object(game.time, "monotonic")
    def test_final_count(self, clock, dll):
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
                controls.check_exit(worker, {1: (), 2: ()}, "game", Mock())
                for _ in range(len(statuses) // 2 - 1):
                    controls.state.assert_not_called()
                    delay, callback, *args = controls.header.after.call_args[0]
                    self.assertEqual(delay, 250)
                    callback(*args)
                controls.state.assert_called_once()
                self.assertIn(f"已关闭 {count}/2", controls.state.call_args[0][1])
