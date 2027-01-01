"""Window-bound, passive monitor toggle shared by the two scene pages."""
import ctypes
from queue import Empty, Queue
import sys
from tkinter import simpledialog

from .dialogs import messagebox
from .scan_key import text_focus
from .yacha_status import KEYS, MODIFIERS, bindings, load_rows

DEFAULT = "Shift+S"


def parse_shortcut(value):
    """Keep game Alt shortcuts, bare S, and battle F1–F8 free."""
    if not isinstance(value, str):
        raise ValueError("请输入快捷键。")
    parts = [part.strip().upper() for part in value.split("+")]
    key, modifiers = parts[-1], parts[:-1]
    mods = frozenset(modifiers)
    if (len(modifiers) != len(mods) or not mods or not mods <= {"CTRL", "SHIFT"}
            or key not in KEYS or key in {f"F{i}" for i in range(1, 9)}
            or (mods == {"SHIFT"} and key not in "ABCDEFGHIJKLMNOPQRSTUVWXYZ")):
        raise ValueError("请使用 Shift+字母，或 Ctrl/Ctrl+Shift 搭配字母、数字、F9–F12。")
    return KEYS[key], mods


def valid_shortcut(value):
    try:
        parse_shortcut(value)
        return True
    except ValueError:
        return False


class MonitorControl:
    def __init__(self, app, foreground_fn=None, valid_target=None):
        if foreground_fn is None or valid_target is None:
            from .yacha_desktop import foreground, game_target
            foreground_fn = foreground_fn or foreground
            valid_target = valid_target or game_target
        self.app = app
        self.foreground = foreground_fn
        self.valid_target = valid_target
        self.bound = {}
        # The Windows hook sees only this immutable snapshot, not Tk or pages.
        self.targets = frozenset()
        self.events = Queue()
        self.held = set()
        self.listener = self.timer = None
        self.error = ""
        self.shortcut = DEFAULT
        self.chord = parse_shortcut(DEFAULT)
        # Preserve an existing custom status shortcut if it already uses Shift+S.
        occupied = self.status_mapping()
        for candidate in (DEFAULT, "Ctrl+S", "Ctrl+Shift+Y", "Ctrl+F10",
                          *("Ctrl+" + key for key in "ABCDEFGHIJKLMNOPQRSTUVWXYZ")):
            if parse_shortcut(candidate) not in occupied:
                self.shortcut = candidate
                self.chord = parse_shortcut(candidate)
                break

    def status_mapping(self):
        entry = self.app.pages.get("梦魇夜叉")
        if entry and entry[1].keys:
            return entry[1].keys.mapping
        return bindings(load_rows())

    def set_shortcut(self, value):
        chord = parse_shortcut(value)
        if chord in self.status_mapping():
            raise ValueError("该组合已用于夜叉状态快捷键，请选择其他组合。")
        key = next(name for name, code in KEYS.items() if code == chord[0])
        self.shortcut = "+".join([name.title() for name in ("CTRL", "SHIFT")
                                  if name in chord[1]] + [key])
        self.chord = chord
        for page, _ in self.bound.values():
            self.refresh_hint(page)
        for name in ("梦魇夜叉", "天地"):
            entry = self.app.pages.get(name)
            if entry:
                self.refresh_hint(entry[1])

    def edit(self, parent):
        value = simpledialog.askstring("监控快捷键", "Shift+字母，或 Ctrl/Ctrl+Shift + 字母、数字、F9–F12",
                                       initialvalue=self.shortcut, parent=parent)
        if value is None:
            return
        try:
            self.set_shortcut(value)
        except ValueError as exc:
            messagebox.showwarning("快捷键未修改", str(exc), parent=parent)

    def refresh_hint(self, page):
        entry = self.bound.get(page.mode)
        text = f"{self.shortcut} · 仅绑定游戏窗口内切换监控和已勾选公告"
        if not entry:
            text += "；先开始监控完成绑定"
        if self.error:
            text += "；" + self.error
        if getattr(page, "monitor_hint", None) is not None:
            page.monitor_hint.configure(text=text)

    def bind(self, page, target):
        # Rebinding only changes this mode, leaving the other mode untouched.
        self.bound.pop(page.mode, None)
        self.bound[page.mode] = (page, target)
        self.targets = frozenset(target for _, target in self.bound.values())
        self.ensure_listener()
        self.refresh_hint(page)

    def ensure_listener(self):
        if self.listener is not None:
            return
        if sys.platform != "win32":
            return
        try:
            from pynput import keyboard
            listener = keyboard.Listener(win32_event_filter=self.handle, suppress=False)
            listener.start()
            self.listener = listener
            self.error = ""
            self.timer = self.app.root.after(35, self.poll)
        except Exception as exc:
            self.error = "监控快捷键未启动：" + str(exc)

    def handle(self, message, data):
        """Low-level hook: physical, exact chord, one action per key press."""
        if data.flags & 0x10:
            return False
        key = data.vkCode
        if message in (0x101, 0x105):
            self.held.discard(key)
            return False
        chord = self.chord
        if message not in (0x100, 0x104) or key != chord[0] or key in self.held:
            return False
        self.held.add(key)
        down = ctypes.windll.user32.GetAsyncKeyState
        mods = {name for name, vk in MODIFIERS.items() if down(vk) & 0x8000}
        if down(0x5C) & 0x8000:
            mods.add("WIN")
        if mods == chord[1]:
            target = self.foreground()
            if target in self.targets and (mods != {"SHIFT"} or not text_focus()):
                self.events.put((target, chord))
        return False  # filter our listener's callbacks, never suppress game input

    def resolve(self, target):
        """Prefer the active matching mode, otherwise the latest binding."""
        entry = self.bound.get(self.app.active)
        if entry and entry[1] == target:
            return entry[0]
        return next((page for page, window in reversed(list(self.bound.values()))
                     if window == target), None)

    def display_page(self):
        if not self.bound:
            return None
        page = self.resolve(self.foreground())
        if page:
            return page
        entry = self.bound.get(self.app.active)
        return entry[0] if entry else next(reversed(self.bound.values()))[0]

    def dispatch(self, target, chord):
        # Revalidate the exact HWND/PID and foreground on the Tk thread.
        if (chord != self.chord or target != self.foreground() or not self.valid_target(target)
                or (chord[1] == {"SHIFT"} and text_focus())):
            return
        page = self.resolve(target)
        if page is not None:
            self.bound[page.mode] = self.bound.pop(page.mode)
            page.toggle(bound_target=target)

    def poll(self):
        self.timer = None
        if self.listener is None:
            return
        while True:
            try:
                target, chord = self.events.get_nowait()
            except Empty:
                break
            self.dispatch(target, chord)
        self.timer = self.app.root.after(35, self.poll)

    def close(self):
        if self.timer is not None:
            self.app.root.after_cancel(self.timer)
            self.timer = None
        if self.listener is not None:
            self.listener.stop()
            self.listener = None
        self.bound.clear()
        self.targets = frozenset()
        self.held.clear()
