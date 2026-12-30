"""Shared Windows scan shortcut. Check Caps Lock separately from Shift."""
import ctypes
import sys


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
