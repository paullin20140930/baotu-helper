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
