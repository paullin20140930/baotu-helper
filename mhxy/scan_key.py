"""Shared Windows scan shortcut. Check Caps Lock separately from Shift."""
import ctypes
import sys
import time


def caps_only():
    if sys.platform != "win32":
        return False
    user = ctypes.windll.user32
    # VK_CAPITAL toggle bit, then physical Shift, Ctrl, Alt and both Windows keys.
    return bool(user.GetKeyState(0x14) & 1) and not any(
        user.GetAsyncKeyState(vk) & 0x8000 for vk in (16, 17, 18, 91, 92)
    )


def is_scan_key(key):
    char = getattr(key, "char", None)
    if sys.platform != "win32":
        return char == "S"
    return (getattr(key, "vk", None) == ord("S") or char in ("s", "S")) and caps_only()


# GUITHREADINFO contains six HWNDs followed by a RECT, on both x86 and x64.
class _GuiInfo(ctypes.Structure):
    _fields_ = [("size", ctypes.c_uint32), ("flags", ctypes.c_uint32),
                ("active", ctypes.c_void_p), ("focus", ctypes.c_void_p),
                ("capture", ctypes.c_void_p), ("menu", ctypes.c_void_p),
                ("move", ctypes.c_void_p), ("caret", ctypes.c_void_p),
                ("rect", ctypes.c_int32 * 4)]


def text_focus():
    if sys.platform != "win32":
        return False
    user = ctypes.windll.user32
    info = _GuiInfo(size=ctypes.sizeof(_GuiInfo))
    if not user.GetGUIThreadInfo(0, ctypes.byref(info)):
        return False
    if info.caret:
        return True
    name = ctypes.create_unicode_buffer(128)
    if info.focus:
        user.GetClassNameW(ctypes.c_void_p(info.focus), name, len(name))
    return name.value.lower().startswith(("edit", "richedit", "scintilla"))


_TYPING_KEYS = (8, 13, 32, 229, *range(48, 58), *range(65, 91),
                *range(96, 106), *range(186, 193), *range(219, 223))


GAME_ALT_KEYS = {ord(c) for c in "DQT"}
_FUNCTION_KEYS = range(0x70, 0x78)  # VK_F1 through VK_F8


class TypingGuard:
    """Remember timing and key categories, never typed characters."""
    def __init__(self):
        self.until = 0.0
        self.after_function = False
        self.held_functions = set()
        self.held_game_letters = set()

    def function_pressed(self):
        self.until = 0.0
        self.after_function = True

    def blocked(self, command):
        after_function, self.after_function = self.after_function, False
        if command and after_function:
            return False
        now = time.monotonic()
        if not command or now < self.until or text_focus():
            self.until = now + 1.0
            return True
        return False

    def press(self, key, keyboard, command):
        vk = getattr(getattr(key, "value", key), "vk", None)
        if vk in _FUNCTION_KEYS:
            self.function_pressed()
            return False
        if key == keyboard.Key.esc:
            self.after_function = False
            return False
        if command:
            return self.blocked(True)
        self.after_function = False
        if (getattr(key, "char", None) or getattr(key, "vk", None) in _TYPING_KEYS
                or key in (keyboard.Key.backspace, keyboard.Key.enter)):
            self.blocked(False)
        return False

    def market_blocked(self, pressed):
        if sys.platform == "win32":
            down = ctypes.windll.user32.GetAsyncKeyState
            functions = {vk for vk in _FUNCTION_KEYS if down(vk) & 0x8000}
            if functions - self.held_functions:
                self.function_pressed()
            self.held_functions = functions
            letters = {vk for vk in GAME_ALT_KEYS if down(vk) & 0x8000}
            self.held_game_letters.intersection_update(letters)
            if down(18) & 0x8000 and letters - self.held_game_letters:
                self.held_game_letters.update(letters)
                self.function_pressed()
            if any(down(vk) & 0x8000 for vk in _TYPING_KEYS
                   if vk != 83 and vk not in self.held_game_letters):
                return self.blocked(False)
            if self.after_function and any(down(vk) & 0x8000 for vk in (9, 16, 17, 27, 120, 121, 122, 123)):
                self.after_function = False
        return pressed and self.blocked(caps_only())
