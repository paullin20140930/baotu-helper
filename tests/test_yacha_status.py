from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, patch

from mhxy import yacha_status as status
from mhxy.yacha_desktop import Yacha


class StatusTests(TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        temp = patch.object(status, "SETTINGS", Path(folder.name) / "keys.json")
        temp.start()
        self.addCleanup(temp.stop)
        self.foreground = Mock(return_value=(7, 101))
        self.keys = status.StatusKeys(self.foreground)

    def test_custom_bindings(self):
        self.keys.save([("ctrl+Shift+a", "战斗"), ("Alt+F3", "普通")])
        saved = status.StatusKeys(self.foreground)
        self.assertEqual(saved.mapping[(65, frozenset(("CTRL", "SHIFT")))], "战斗")
        for invalid in ("Shift+Ctrl+A", "Alt+F13", "Ctrl+Ctrl+A", "Ctrl+"):
            with self.assertRaises(ValueError):
                saved.save([("Ctrl+Shift+A", "战斗"), (invalid, "普通")])
        self.assertEqual(status.StatusKeys(self.foreground).mapping, self.keys.mapping)

    @patch.object(status.ctypes, "windll", create=True)
    def test_only_physical_chords_on_exact_target(self, dll):
        down = {0x12}
        dll.user32.GetAsyncKeyState.side_effect = lambda vk: 0x8000 if vk in down else 0
        self.keys.target = (7, 101)

        def press(vk, flags=0):
            data = SimpleNamespace(vkCode=vk, flags=flags)
            self.keys.handle(0x104, data)
            self.keys.handle(0x105, data)

        press(112)
        self.assertEqual(self.keys.text, "正常状态")
        for wrong in ((8, 101), (7, 102)):
            self.foreground.return_value = wrong
            press(113)
            self.assertEqual(self.keys.text, "正常状态")
        self.foreground.return_value = self.keys.target
        press(113, 0x10)
        down.add(0x11)
        press(113)
        self.assertEqual(self.keys.text, "正常状态")
        down.remove(0x11)
        press(113)
        self.assertEqual(self.keys.text, "夜叉状态")
        self.keys.stop()
        press(112)
        self.assertIsNone(self.keys.text)

    @patch("mhxy.yacha_desktop.create_engine")
    @patch("mhxy.yacha_desktop.chat_region", return_value=(0, 0, 800, 600))
    @patch("mhxy.game.caption", return_value="梦幻西游 ONLINE - 测试")
    def test_standalone_and_rebind(self, caption, region, engine):
        page = Yacha.__new__(Yacha)
        page.keys = self.keys
        page.key_hint, page.bind_button = Mock(), Mock()
        page.stop_monitor = Mock()
        page.stop_event = None
        keyboard = Mock()
        with patch.dict("sys.modules", pynput=SimpleNamespace(keyboard=keyboard)):
            page.attach_status((7, 101))
            self.assertEqual(page.keys.target, (7, 101))
            page.attach_status((8, 101))
            self.assertEqual(page.keys.target, (8, 101))
            keyboard.Listener.assert_called_once_with(win32_event_filter=self.keys.handle, suppress=False)
            self.assertTrue(page.leave())
            keyboard.Listener.return_value.stop.assert_not_called()
            self.assertEqual(page.keys.target, (8, 101))
            page.shutdown()
        keyboard.Listener.return_value.stop.assert_called_once()
        engine.assert_not_called()
        self.assertIsNone(page.keys.target)
