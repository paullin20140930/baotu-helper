import unittest
from unittest.mock import Mock, patch

from mhxy.desktop import Hotkeys
from mhxy.floating import hot_color


class HotkeyStatusTests(unittest.TestCase):
    @patch("mhxy.desktop.ctypes.windll", create=True)
    def test_floating_state_and_toggle(self, dll):
        for state, label, color in [
            ("on", "快捷键已开启", "#65edb2"), ("off", "快捷键已暂停", "#ff9292"),
            ("typing", "打字保护中", "#ffd479"), ("focus", "输入框保护中", "#ffd479"),
            ("battle", "正在执行战斗", "#83caff"), ("team", "正在组队选人", "#83caff"),
        ]:
            with self.subTest(state=state):
                page = Hotkeys.__new__(Hotkeys)
                page.proc = Mock(pid=71)
                page.proc.poll.return_value = None
                page.status, page.toggle, page.frame = Mock(), Mock(), Mock()
                dll.user32.FindWindowW.side_effect = lambda _, title: 99 if title == "MHXY-71-" + state else None
                page.poll()
                self.assertEqual(page.hwnd, 99)
                self.assertEqual(page.status.configure.call_args.kwargs["text"], label)
                self.assertEqual(hot_color(label), color)
                action = "恢复快捷键" if state == "off" else "暂停快捷键"
                page.toggle.configure.assert_called_once_with(text=action, state="normal")


class FixedWindowTests(unittest.TestCase):
    def setUp(self):
        page = self.page = Hotkeys.__new__(Hotkeys)
        page.proc = page.hwnd = page.timer = None
        page.pair = {}
        page.status, page.pair_hint, page.toggle, page.frame = Mock(), Mock(), Mock(), Mock()

    @patch("mhxy.yacha_desktop.foreground")
    @patch("mhxy.game.identity")
    def test_capture_requires_distinct_game_windows(self, identity, foreground):
        page = self.page
        page.bind_game("A")
        page.frame.after.assert_called_once_with(3000, page.capture_game, "A")
        foreground.side_effect = [(10, 1), (10, 1), (20, 2), (30, 3), (40, 4)]
        identity.side_effect = ["game", "game", None, "other", "game"]
        page.capture_game("A")
        for _ in range(3):
            page.capture_game("B")
            self.assertNotIn("B", page.pair)
        page.capture_game("B")
        self.assertEqual(page.pair["B"], (40, 4, "game"))

    @patch("mhxy.game.window_pid", side_effect=[2, 1, 9])
    @patch("mhxy.desktop.subprocess.Popen")
    def test_pair_arguments_and_recycled_window(self, popen, pid):
        page = self.page
        page.poll = Mock()
        page.start()
        popen.assert_not_called()
        page.pair = {"B": (20, 2, "game"), "A": (10, 1, "game")}
        page.start()
        self.assertEqual(popen.call_args.args[0][-5:], ["--pair", "10", "1", "20", "2"])
        popen.return_value.poll.return_value = None
        self.assertEqual(page.update_mode(), "off")
        self.assertFalse(page.check_pair())
        self.assertIsNone(page.proc)
        self.assertNotIn("B", page.pair)
        self.assertIn("重新绑定", page.pair_hint.configure.call_args.kwargs["text"])
