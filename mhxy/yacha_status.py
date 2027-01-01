"""Window-scoped, passive shortcut labels. No screenshots or input injection."""
import ctypes
import json
import os
from pathlib import Path

DEFAULTS = (("Alt+F1", "正常状态"), ("Alt+F2", "夜叉状态"))
SETTINGS = Path(os.environ.get("APPDATA") or Path.home()) / "MHXY" / "yacha_status.json"
MODIFIERS = {"CTRL": 0x11, "ALT": 0x12, "SHIFT": 0x10, "WIN": 0x5B}
KEYS = {f"F{i}": 111+i for i in range(1, 13)}
KEYS.update({c: ord(c) for c in "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789"})


def bindings(rows):
    result = {}
    for shortcut, text in rows:
        parts = [part.strip().upper() for part in shortcut.split("+")]
        key = parts.pop()
        if key not in KEYS or not set(parts) <= MODIFIERS.keys() or len(parts) != len(set(parts)):
            raise ValueError("请使用 Ctrl、Alt、Shift、Win 与 F1–F12、字母或数字组合。")
        chord = KEYS[key], frozenset(parts)
        if chord in result:
            raise ValueError("快捷键不能重复。")
        if not 1 <= len(text.strip()) <= 12:
            raise ValueError("状态文字请填写 1 到 12 个字。")
        result[chord] = text.strip()
    if not 2 <= len(result) <= 6:
        raise ValueError("请设置 2 到 6 个状态。")
    return result


def load_rows():
    try:
        rows = json.loads(SETTINGS.read_text(encoding="utf-8"))
        bindings(rows)
        return rows
    except (OSError, TypeError, ValueError, AttributeError):
        return DEFAULTS


class StatusKeys:
    def __init__(self, foreground, reserved=None):
        self.foreground = foreground
        self.reserved = reserved
        self.rows = load_rows()
        self.mapping = bindings(self.rows)
        self.listener = self.target = self.text = None
        self.held = set()

    def save(self, rows):
        mapping = bindings(rows)
        if self.reserved and self.reserved() in mapping:
            raise ValueError("该组合已用于监控总开关，请选择其他状态快捷键。")
        SETTINGS.parent.mkdir(parents=True, exist_ok=True)
        temp = SETTINGS.with_suffix(".tmp")
        temp.write_text(json.dumps(rows, ensure_ascii=False), encoding="utf-8")
        temp.replace(SETTINGS)
        self.rows, self.mapping = rows, mapping
        if self.target:
            self.text = "等待按键"

    def handle(self, message, data):
        # pynput's filter only filters listener callbacks. Never suppress OS events.
        key = data.vkCode
        if data.flags & 0x10:
            return False
        if message in (0x101, 0x105):
            self.held.discard(key)
        elif (message in (0x100, 0x104) and self.target and key not in self.held
              and any(code == key for code, _ in self.mapping)):
            self.held.add(key)
            down = ctypes.windll.user32.GetAsyncKeyState
            mods = {name for name, vk in MODIFIERS.items() if down(vk) & 0x8000}
            if down(0x5C) & 0x8000:
                mods.add("WIN")
            text = self.mapping.get((key, frozenset(mods)))
            if text and self.foreground() == self.target:
                self.text = text
        return False

    def bind(self, target):
        from pynput import keyboard
        if self.target != target:
            self.text = "等待按键"
        self.target = target
        if self.listener is None:
            self.listener = keyboard.Listener(win32_event_filter=self.handle, suppress=False)
            self.listener.start()

    def stop(self):
        self.target = self.text = None
        if self.listener:
            self.listener.stop()
            self.listener = None
        self.held.clear()


def edit_status(parent, keys):
    import tkinter as tk
    from tkinter import ttk
    from .dialogs import center_dialog, messagebox

    win = tk.Toplevel(parent)
    win.title("夜叉状态快捷键")
    win.transient(parent.winfo_toplevel())
    win.resizable(False, False)
    form = ttk.Frame(win, padding=16)
    form.pack()
    ttk.Label(form, text="快捷键").grid(row=0, column=0, sticky="w")
    ttk.Label(form, text="悬浮窗文字").grid(row=0, column=1, sticky="w")
    entries = []
    for i in range(6):
        pair = []
        for col in range(2):
            entry = ttk.Entry(form, width=22)
            entry.grid(row=i+1, column=col, padx=(0, 8), pady=3)
            if i < len(keys.rows):
                entry.insert(0, keys.rows[i][col])
            pair.append(entry)
        entries.append(pair)
    ttk.Label(form, text="例如 Alt+F1、Ctrl+Shift+A。整行留空可删除，至少保留两行。",
              wraplength=340).grid(row=7, columnspan=2, sticky="w", pady=8)

    def save():
        rows = [(a.get().strip(), b.get().strip()) for a, b in entries]
        try:
            keys.save([row for row in rows if any(row)])
        except (ValueError, OSError) as exc:
            messagebox.showwarning("无法保存状态快捷键", str(exc), parent=win)
            return
        win.destroy()

    ttk.Button(form, text="取消", command=win.destroy).grid(row=8, column=0, sticky="e", padx=8)
    ttk.Button(form, text="保存", command=save).grid(row=8, column=1, sticky="w")
    win.bind("<Escape>", lambda _: win.destroy())
    center_dialog(win, parent)
    win.grab_set()
