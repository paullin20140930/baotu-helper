import unittest
from unittest.mock import Mock, patch

from mhxy import game


class TabClickTests(unittest.TestCase):
    @patch("mhxy.game_exit.bounds", return_value=(10, 20, 810, 620))
    def test_rejection_records_action_and_actual_foreground(self, bounds):
        user, log = Mock(), Mock()
        user.GetForegroundWindow.return_value = 99
        with self.assertRaisesRegex(game._TabClickRejected, "下一步 1/3.*前台窗口不匹配"):
            game._tab_click(user, 7, "game", lambda h: "game", bounds.return_value,
                            (500, 400), "下一步 1/3", log)
        key, detail = log.record.call_args.args
        self.assertEqual(key, "Tab 点击校验")
        for text in ("下一步 1/3", "HWND=7", "foreground=99", "拒绝点击", "point=(500, 400)"):
            self.assertIn(text, detail)
        user.mouse_event.assert_not_called()

    @patch.object(game, "click_button")
    def test_log_is_flushed_after_click(self, click):
        log = Mock()
        def send(*args, **kwargs):
            kwargs["audit"]("鼠标实际坐标=(50, 40)")
            log.record.assert_not_called()
            return True
        click.side_effect = send
        game._tab_click(Mock(), 7, "game", Mock(), (0, 0, 800, 600),
                        (50, 40), "新建 Tab 2/3", log)
        self.assertIn("鼠标实际坐标", log.record.call_args.args[1])
