"""Shared always-on-top controls for the Windows suite."""
import ctypes
import sys
import time
import tkinter as tk


def valid_position(value):
    return (isinstance(value, list) and len(value) == 2
            and all(type(v) is int and -32768 <= v <= 32767 for v in value))


class Hold:
    def __init__(self):
        self.start = None
        self.handled = False

    def update(self, down, allowed, now):
        if not down:
            self.start = None
            self.handled = False
        elif not allowed:
            # Esc used to dismiss a selection must be released before another hold.
            self.handled = True
        elif self.start is None:
            self.start = now
        elif not self.handled and now - self.start >= 1:
            self.handled = True
            return True
        return False


def hot_color(title):
    if "暂停" in title:
        return "#ff9292"
    if "保护" in title:
        return "#ffd479"
    if "正在" in title:
        return "#83caff"
    return "#65edb2"


class Floating:
    def __init__(self, app):
        self.app = app
        self.hold = Hold()
        self.position_value = None
        self.dragging = False
        self.window = win = tk.Toplevel(app.root)
        win.withdraw()
        win.overrideredirect(True)
        win.attributes("-topmost", True)
        win.configure(bg="#142a39", padx=3, pady=3)
        win.geometry("-16+16")
        self.hot = self.row(self.toggle_hot)
        self.calculator = None
        icon = tk.Canvas(self.hot, width=24, height=24, bg="#142a39",
                         highlightthickness=0, cursor="hand2")
        icon.place(relx=1, rely=.5, anchor="e")
        icon.create_rectangle(5, 3, 19, 21, outline="#83caff")
        icon.create_rectangle(8, 6, 16, 9, fill="#83caff", outline="")
        for x in (8, 12, 16):
            for y in (13, 17):
                icon.create_rectangle(x-1, y-1, x+1, y+1, fill="#83caff", outline="")
        icon.bind("<Button-1>", self.show_calculator)
        self.market = self.row(self.toggle_market)
        self.yacha = self.row(None)
        self.key_status = self.row(None)
        self.spawn = self.row(app.spawns.show_history)
        self.spawn.configure(wraplength=190, fg="#ffea87")
        self.notice = self.row(None)
        self.notice.configure(wraplength=190)
        self.last = None
        self.refresh()

    def position(self):
        value = getattr(self, "position_value", None)
        return list(value) if value is not None else None

    def screen_bounds(self):
        if sys.platform == "win32":
            user = ctypes.windll.user32
            left, top = user.GetSystemMetrics(76), user.GetSystemMetrics(77)
            width, height = user.GetSystemMetrics(78), user.GetSystemMetrics(79)
            if width > 0 and height > 0:
                return left, top, left + width, top + height
        return 0, 0, int(self.window.winfo_screenwidth()), int(self.window.winfo_screenheight())

    def accepts(self, value):
        if not valid_position(value):
            return False
        left, top, right, bottom = self.screen_bounds()
        x, y = value
        # Keep enough of the top-left corner visible to drag it again after
        # a monitor is removed or the desktop resolution changes.
        return left <= x <= right - 24 and top <= y <= bottom - 16

    def set_position(self, value):
        x, y = value
        self.window.geometry(f"+{x}+{y}")
        self.position_value = (x, y)

    def remember_position(self):
        state = getattr(getattr(self, "app", None), "ui_state", None)
        if state is not None:
            state.save()

    def row(self, action):
        win = self.window
        row = tk.Label(win, bg="#142a39", font=("Microsoft YaHei UI", 10, "bold"),
                       width=25, pady=5, cursor="hand2" if action else "fleur")
        def press(event):
            self.origin = event.x_root, event.y_root, win.winfo_x(), win.winfo_y()
            self.dragging = False

        def move(event):
            x, y, left, top = self.origin
            dx, dy = event.x_root-x, event.y_root-y
            if self.dragging or max(abs(dx), abs(dy)) >= 5:
                self.dragging = True
                self.set_position((left+dx, top+dy))

        def release(event):
            move(event)
            if self.dragging:
                self.remember_position()
            elif action:
                action()

        row.bind("<ButtonPress-1>", press)
        row.bind("<B1-Motion>", move)
        row.bind("<ButtonRelease-1>", release)
        return row

    def show_calculator(self, event):
        from .calculator import open_calculator
        if self.calculator is None or not self.calculator.winfo_exists():
            self.calculator = open_calculator(self.app.root, self.window)
        else:
            self.calculator.lift()
            self.calculator.focus_force()

    def toggle_hot(self):
        if self.app.hotkeys_running():
            self.app.pages["快捷键"][1].switch()

    def toggle_market(self):
        if self.app.active == "摆摊" and not self.window.grab_current():
            self.app.pages["摆摊"][1].toggle_watch()

    def refresh(self):
        app = self.app
        hot = app.pages["快捷键"][1] if app.hotkeys_running() else None
        market = app.pages["摆摊"][1] if app.active == "摆摊" else None
        control = getattr(app, "monitor_control", None)
        bound = control.display_page() if control else None
        page = bound or (app.pages["梦魇夜叉"][1] if app.active == "梦魇夜叉" else None)
        monitoring = page and page.target is not None
        if bound:
            title = "夜叉" if page.mode == "梦魇夜叉" else page.mode
            status = title + ("监控已开启" if monitoring else "监控已停止") + " · " + control.shortcut
            if getattr(app.spawns, "suspended", False):
                status += "\n系统公告已暂停"
        else:
            status = ("夜叉监控中" if page.area else "夜叉场景等待前台") if monitoring else None
        notice = page.notice_text if (monitoring and getattr(page, "mode", "梦魇夜叉") == "梦魇夜叉"
                                      and time.monotonic() < page.notice_until) else None
        keys = getattr(page, "keys", None)
        key_text = keys.text if keys else None
        state = (hot.status.cget("text") if hot else None,
                 bool(market.watcher) if market else None, status, notice, app.spawns.display(), key_text)
        if state != self.last:
            self.last = state
            self.hot.pack_forget()
            self.market.pack_forget()
            self.yacha.pack_forget()
            self.key_status.pack_forget()
            self.spawn.pack_forget()
            self.notice.pack_forget()
            if hot:
                self.hot.configure(text=state[0] + "  ·  Esc", fg="#d7e3eb"
                                   if not hot.hwnd else hot_color(state[0]))
                self.hot.pack()
            if market:
                self.market.configure(text=("摆摊监控已开启" if state[1] else "摆摊监控已暂停") + "  ·  Esc 1 秒",
                                      fg="#65edb2" if state[1] else "#ff9292")
                self.market.pack()
            if key_text:
                self.key_status.configure(text=key_text, fg="#83caff")
                self.key_status.pack()
            if status:
                self.yacha.configure(text=status, fg=("#ff9292" if not monitoring else
                                                     "#65edb2" if page.area else "#d7e3eb"))
                self.yacha.pack()
                if notice:
                    self.notice.configure(text=notice, fg="#ffea87")
                    self.notice.pack()
            if state[4]:
                self.spawn.configure(text=state[4])
                self.spawn.pack()
            if hot or market or status or state[4] or key_text:
                if not self.window.winfo_ismapped():
                    self.window.deiconify()
                    self.window.update_idletasks()
                    if sys.platform == "win32":
                        # WS_EX_NOACTIVATE keeps the game focused while clicking.
                        user = ctypes.windll.user32
                        user.GetParent.restype = ctypes.c_void_p
                        hwnd = ctypes.c_void_p(user.GetParent(ctypes.c_void_p(self.window.winfo_id())))
                        style = user.GetWindowLongW(hwnd, -20)
                        user.SetWindowLongW(hwnd, -20, style | 0x08000000)
            else:
                self.window.withdraw()
        if sys.platform == "win32":
            self.check_escape(hot, market)
        app.root.after(50, self.refresh)

    def check_escape(self, hot, market):
        user = ctypes.windll.user32
        allowed = bool(market and not self.window.grab_current())
        if hot and hot.hwnd:
            # AHK owns the suppressed key, including while macros are suspended.
            hwnd = ctypes.c_void_p(hot.hwnd)
            if allowed:
                user.SetPropW(hwnd, "MHXY.Market", 1)
            else:
                user.RemovePropW(hwnd, "MHXY.Market")
            if user.RemovePropW(hwnd, "MHXY.Hold") and allowed:
                self.toggle_market()
        down = bool(user.GetAsyncKeyState(0x1B) & 0x8000)
        if self.hold.update(down, allowed and not hot, time.monotonic()):
            self.toggle_market()
