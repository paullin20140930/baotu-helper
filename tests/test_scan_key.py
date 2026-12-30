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


class TypingTests(unittest.TestCase):
    @patch.object(scan_key, "text_focus", return_value=False)
    @patch.object(scan_key.time, "monotonic")
    def test_typing_extends_guard_but_repeated_commands_do_not(self, clock, focus):
        guard = scan_key.TypingGuard()
        keyboard = SimpleNamespace(Key=SimpleNamespace(esc=object(), enter=object(), backspace=object()))
        clock.return_value = 10
        guard.press(SimpleNamespace(char="a"), keyboard, None)
        clock.return_value = 10.8
        self.assertTrue(guard.press(SimpleNamespace(char="S"), keyboard, "scan"))
        self.assertFalse(guard.press(keyboard.Key.esc, keyboard, "finish"))
        clock.return_value = 11.2
        self.assertTrue(guard.blocked(True))
        clock.return_value = 12.3
        self.assertFalse(guard.blocked(True))
        self.assertFalse(guard.blocked(True))
        focus.return_value = True
        self.assertTrue(guard.blocked(True))

    @patch.object(scan_key.sys, "platform", "win32")
    @patch.object(scan_key.ctypes, "windll", create=True)
    def test_market_caps_s_after_letter_and_in_edit(self, dll):
        user = dll.user32
        user.GetKeyState.return_value = 1
        user.GetGUIThreadInfo.return_value = 0
        keys = {65}
        user.GetAsyncKeyState.side_effect = lambda vk: 0x8000 if vk in keys else 0
        guard = scan_key.TypingGuard()
        guard.market_blocked(False)
        keys.clear()
        self.assertTrue(guard.market_blocked(True))
        self.assertFalse(scan_key.TypingGuard().market_blocked(True))

        def caret(thread, ptr):
            ptr._obj.caret = 1
            return 1
        user.GetGUIThreadInfo.side_effect = caret
        self.assertTrue(scan_key.TypingGuard().market_blocked(True))

    @patch.object(scan_key, "text_focus", return_value=True)
    def test_f1_to_f8_allow_the_next_treasure_command(self, focus):
        keyboard = SimpleNamespace(Key=SimpleNamespace(esc=object(), enter=object(), backspace=object()))
        letter = SimpleNamespace(char="a")
        for vk in range(112, 124):
            guard = scan_key.TypingGuard()
            guard.press(letter, keyboard, None)
            function = SimpleNamespace(value=SimpleNamespace(vk=vk))
            guard.press(function, keyboard, None)
            self.assertEqual(guard.press(SimpleNamespace(char="S"), keyboard, "scan"), vk >= 120)
            self.assertTrue(guard.press(SimpleNamespace(char="e"), keyboard, "edit"))
            guard.press(function, keyboard, None)
            guard.press(letter, keyboard, None)
            self.assertTrue(guard.press(SimpleNamespace(char="S"), keyboard, "scan"))

    @patch.object(scan_key.sys, "platform", "win32")
    @patch.object(scan_key.ctypes, "windll", create=True)
    def test_market_function_keys_do_not_rearm_while_held(self, dll):
        user = dll.user32
        user.GetKeyState.return_value = 1
        user.GetGUIThreadInfo.return_value = 0
        keys = set()
        user.GetAsyncKeyState.side_effect = lambda vk: 0x8000 if vk in keys else 0
        for vk in range(112, 124):
            guard = scan_key.TypingGuard()
            guard.blocked(False)
            keys.add(vk)
            guard.market_blocked(False)
            self.assertEqual(guard.market_blocked(True), vk >= 120)
            keys.add(65)
            guard.market_blocked(False)
            keys.remove(65)
            self.assertTrue(guard.market_blocked(True))
            keys.clear()

    @patch.object(scan_key.sys, "platform", "win32")
    @patch.object(scan_key.ctypes, "windll", create=True)
    def test_game_alt_keys(self, dll):
        from mhxy.baotu.desktop import physical_key
        user = dll.user32
        user.GetKeyState.return_value = 1
        user.GetGUIThreadInfo.return_value = 0
        for letter in "DQTA":
            vk = ord(letter)
            guard = scan_key.TypingGuard()
            guard.blocked(False)
            self.assertFalse(physical_key(0x104, SimpleNamespace(flags=0x20, vkCode=vk), guard))
            self.assertEqual(guard.after_function, letter != "A")
            guard.blocked(False)
            keys = {18, vk}
            user.GetAsyncKeyState.side_effect = lambda code: 0x8000 if code in keys else 0
            guard.market_blocked(False)
            keys.remove(18)
            guard.market_blocked(False)
            keys.clear()
            self.assertEqual(guard.market_blocked(True), letter == "A")
            keys.add(vk)
            guard.market_blocked(False)
            keys.clear()
            self.assertTrue(guard.market_blocked(True))
