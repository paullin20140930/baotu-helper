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


class StableNextTests(unittest.TestCase):
    def setUp(self):
        self.target = (7, "game", (0, 0, 800, 600), (700, 550))
        self.moved = (7, "game", (10, 0, 810, 600), (701, 551))
        self.click, self.stop, self.check, self.log = Mock(), Mock(), Mock(), Mock()

    def run_samples(self, *samples):
        game._stable_tab_next(Mock(side_effect=samples), self.click, self.stop,
                              self.check, "下一步 1/3", self.log)

    def test_waits_for_new_position_and_fresh_match(self):
        shifted = self.moved[:3] + ((690, 540),)
        self.run_samples(self.target, self.moved, None, shifted, self.moved, self.moved)
        self.click.assert_called_once_with(*self.moved, "下一步 1/3 校验 1/3")
        self.assertEqual(self.stop.wait.call_count, 5)
        self.stop.wait.assert_called_with(.25)

    def test_rechecks_after_rejection(self):
        self.click.side_effect = [game._TabClickRejected("焦点变化"), None]
        self.run_samples(self.target, self.target, self.moved, self.moved)
        self.assertEqual(self.click.call_count, 2)
        self.assertEqual(self.click.call_args.args[:4], self.moved)

    def test_rejection_limit(self):
        self.click.side_effect = game._TabClickRejected("遮挡")
        with self.assertRaisesRegex(game._TabClickRejected, "遮挡"):
            self.run_samples(*([self.target] * 6))
        self.assertEqual(self.click.call_count, 3)

    def test_no_retry_on_replacement_or_stop(self):
        self.click.side_effect = game._TabClickRejected("焦点变化")
        with self.assertRaisesRegex(RuntimeError, "目标窗口已变化"):
            self.run_samples(self.target, self.target, (8,) + self.target[1:])
        self.click.assert_called_once()
        self.check.side_effect = [None, None, RuntimeError("停止")]
        with self.assertRaisesRegex(RuntimeError, "停止"):
            self.run_samples(self.target, self.target)
        self.click.assert_called_once()
