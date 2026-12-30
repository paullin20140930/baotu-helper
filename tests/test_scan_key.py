import unittest
from types import SimpleNamespace
from unittest.mock import patch

from mhxy.baotu.desktop import command_for
from mhxy.market.watch import can_capture
from mhxy import scan_key


class ScanKeyTests(unittest.TestCase):
    @patch("mhxy.market.watch.window_program", return_value="game")
    @patch.object(scan_key.ctypes, "windll", create=True)
    @patch.object(scan_key.sys, "platform", "win32")
    def test_both_pages_require_caps_lock_without_modifiers(self, dll, program):
        keyboard = SimpleNamespace(Key=SimpleNamespace(space=object(), esc=object()))
        for caps in (0, 1):
            for modifier in (None, 16, 17, 18, 91, 92):
                with self.subTest(caps=caps, modifier=modifier):
                    dll.user32.GetKeyState.return_value = caps
                    dll.user32.GetAsyncKeyState.side_effect = lambda vk: 0x8000 if vk == modifier else 0
                    key = SimpleNamespace(vk=83, char="S" if bool(caps) != (modifier == 16) else "s")
                    expected = bool(caps and modifier is None)
                    self.assertEqual(command_for(key, keyboard) == "scan", expected)
                    self.assertEqual(can_capture("game", None), expected)
                    dll.user32.GetKeyState.assert_called_with(0x14)
