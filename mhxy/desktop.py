"""Single-window launcher. Hotkeys run independently of page navigation."""
import ctypes
from pathlib import Path
import subprocess
import tkinter as tk
from .dialogs import messagebox

from .alert_sound import AlertSound, valid_volume
from .floating import Floating
from .game import GameControls
from .navigation import BORDER, FEATURES, FONT, INK, JADE, MUTED, FeatureCard, Navigation
from .update_ui import Updates
from .ui_state import UIState, PAGE_IDS, SPAWN_IDS
import re

BG = "#eff5f5"
BASE = Path(__file__).resolve().parents[1]


def label(parent, text, size=11, color=INK, weight="normal", **kwargs):
    return tk.Label(parent, text=text, bg=parent["bg"], fg=color,
                    font=(FONT, size, weight), **kwargs)


def button(parent, text, command, role="primary"):
    bg, fg, active = {
        "primary": (JADE, "white", "#055e58"),
        "secondary": ("#e7eff2", INK, "#d7e5ea"),
        "danger": ("#fcece6", "#963e28", "#f7d9ce"),
    }[role]
    return tk.Button(parent, text=text, command=command, font=(FONT, 10, "bold"),
                     bg=bg, fg=fg, activebackground=active, activeforeground=fg,
                     disabledforeground="#b5d6d2" if role == "primary" else "#707c81",
                     cursor="hand2", relief="flat", padx=13, pady=8, bd=0)


class Assistant:
    def __init__(self, root):
        self.root = root
        root.title("梦幻助手")
        root.geometry("1080x680")
        root.minsize(820, 510)
        root.configure(bg=BG)
        root.protocol("WM_DELETE_WINDOW", self.close)
        self.nav = Navigation(root, self.show)
        self.body = tk.Frame(root, bg=BG)
        self.body.pack(fill="both", expand=True)
        self.pages = {}
        self.active = None
        self.ui_state = UIState()
        self.alert_sound = AlertSound(root)
        self.ui_state.register("alert.volume", self.alert_sound.level,
                               self.alert_sound.set_volume, valid_volume)
        from .monitor_control import MonitorControl, valid_shortcut
        self.monitor_control = MonitorControl(self)
        self.ui_state.register("monitor.shortcut", lambda: self.monitor_control.shortcut,
                               self.monitor_control.set_shortcut, valid_shortcut)
        self.show("首页")
        saved = self.ui_state.data.get("active_page")
        target = next((name for name in FEATURES if PAGE_IDS.get(name) == saved), None)
        if target:
            try:
                self.show(target)
            except Exception:
                self.ui_state.log.exception("Cannot restore page")
                self.show("首页")
        self.ui_state.register("active_page", lambda: PAGE_IDS.get(self.active, "home"),
                               lambda _: None, lambda v: v in PAGE_IDS.values())
        self.ui_state.register("geometry", root.geometry, root.geometry,
                               lambda v: isinstance(v, str) and bool(re.fullmatch(r"[0-9]{1,4}x[0-9]{1,4}[+-][0-9]{1,5}[+-][0-9]{1,5}", v))
                               and 820 <= int(v.split("x")[0]) <= root.winfo_screenwidth()
                               and 510 <= int(re.split(r"[+-]", v.split("x")[1])[0]) <= root.winfo_screenheight()
                               and 0 <= int(re.findall(r"[+-][0-9]+", v)[0]) < root.winfo_screenwidth()-100
                               and 0 <= int(re.findall(r"[+-][0-9]+", v)[1]) < root.winfo_screenheight()-100)
        self.root.after(500, self.poll_monitor_status)
        self.floating = Floating(self)
        self.ui_state.register("floating.position", self.floating.position,
                               self.floating.set_position, self.floating.accepts)
        self.restore_session()

    def poll_monitor_status(self):
        self.refresh_monitor_status()
        self.root.after(500, self.poll_monitor_status)

    def capture_session(self):
        from .session_state import capture
        capture(self)

    def restore_session(self):
        from .session_state import restore
        restore(self)

    def refresh_monitor_status(self):
        parts = []
        for name in ("天地", "梦魇夜叉"):
            entry = self.pages.get(name)
            running = entry is not None and entry[1].stop_event is not None
            parts.append(name + ("：监控已开启" if running else "：未开启"))
        self.monitor_status.configure(text="    |    ".join(parts))

    def restore_page_preferences(self, name, page):
        state = self.ui_state
        if name == "首页":
            for kind, var in self.spawns.flags.items():
                if kind == "星宿":
                    state.register("spawn.star", self.spawns.star_preference,
                                   self.spawns.restore_star, lambda v: type(v) is bool)
                elif kind in SPAWN_IDS:
                    state.variable("spawn." + SPAWN_IDS[kind], var, bool)
            state.register("spawn.suspended", lambda: self.spawns.suspended,
                           lambda v: setattr(self.spawns, "suspended", v), lambda v: type(v) is bool)
            self.spawns.change()
        elif name in ("天地", "梦魇夜叉"):
            prefix = PAGE_IDS[name]
            state.variable(prefix + ".sound", page.sound, bool)
            if name == "梦魇夜叉":
                state.variable(prefix + ".chat", page.chat, bool)
                page.sync_manual()
        elif name == "摆摊":
            state.combo("market.kind", page.kind)
            state.combo("market.period", page.period)
            state.variable("market.search", page.search, str)
        elif name == "装备":
            state.combo("gear.role", page.role)
            page.switch(page.role.get())
            state.combo("gear.plan", page.plan)
            state.combo("gear.reference", page.reference)
            state.variable("gear.only", page.only, bool)
            page.refresh()
        elif name == "仓库":
            state.variable("warehouse.role", page.role, str)
            state.variable("warehouse.query", page.query, str)
            state.variable("warehouse.unknown", page.unknown, bool)
            page.refresh()

    def home(self, frame):
        area = tk.Frame(frame, bg=BG)
        area.pack(fill="both", expand=True, padx=20, pady=14)
        header = tk.Frame(area, bg="white", padx=14, pady=10,
                          highlightthickness=1, highlightbackground=BORDER)
        header.pack(fill="x")
        info = tk.Frame(header, bg="white")
        heading = tk.Frame(info, bg="white")
        heading.pack(anchor="w")
        label(heading, "游戏控制", 13, INK, "bold").pack(side="left")
        tk.Button(heading, text="运行日志", command=lambda: self.game.show_launch_log(),
                  relief="flat", bg="white", fg=JADE, cursor="hand2").pack(side="left", padx=6)
        status = label(info, "", 10, MUTED, justify="left")
        status.pack(anchor="w")
        controls = tk.Frame(header, bg="white")
        controls.pack(side="right")
        self.game = GameControls(controls, status, button)
        info.pack(side="left", fill="x", expand=True)
        section = tk.Frame(area, bg=BG)
        section.pack(fill="x", pady=(12, 3))
        label(section, "常用功能", 13, INK, "bold").pack(side="left")
        tk.Frame(section, bg=BORDER, height=1).pack(side="left", fill="x", expand=True, padx=(12, 0))
        footer = tk.Frame(area, bg=BG)
        footer.pack(side="bottom", fill="x")
        self.updates = Updates(self, BASE, footer)
        from .spawn_ui import SpawnAlerts
        self.spawns = SpawnAlerts(self.root, area, self.alert_sound)
        self.monitor_status = label(area, "", 10, MUTED)
        self.monitor_status.pack(anchor="w", pady=(4, 0))
        self.refresh_monitor_status()
        grid = tk.Frame(area, bg=BG)
        grid.pack(fill="both", expand=True)
        grid.grid_propagate(False)
        for col in range(3):
            grid.columnconfigure(col, weight=1, uniform="cards")
        for row in range((len(FEATURES)+2)//3):
            grid.rowconfigure(row, weight=1, uniform="cards")
        cards = []
        for i, name in enumerate(FEATURES):
            card = FeatureCard(grid, name, lambda n=name: self.show(n))
            cards.append(card)
            card.grid(row=i//3, column=i%3, sticky="nsew", padx=(0 if i%3 == 0 else 6,
                      0 if i%3 == 2 else 6), pady=5)

        last_width = None

        def resize(event):
            nonlocal last_width
            if event.width == last_width:
                return
            last_width = event.width
            status.configure(wraplength=max(140, event.width - controls.winfo_reqwidth() - 44))
            for tile in cards:
                tile.fit(event.width // 3 - 12)

        area.bind("<Configure>", resize)

    def leave(self):
        if self.active is None:
            return True
        frame, page = self.pages[self.active]
        if hasattr(page, "leave") and not page.leave():
            return False
        frame.pack_forget()
        return True

    def hotkeys_running(self):
        page = self.pages.get("快捷键")
        return page is not None and page[1].proc is not None

    def ensure_page(self, name):
        if name not in self.pages:
            frame = tk.Frame(self.body, bg=BG)
            try:
                if name == "首页":
                    page = self.home(frame)
                elif name == "打图":
                    from .baotu.desktop import Treasure
                    page = Treasure(frame, self.hotkeys_running)
                elif name == "仓库":
                    from .warehouse.desktop import Warehouse
                    page = Warehouse(frame)
                elif name == "装备":
                    from .gear_ui import GearPage
                    page = GearPage(frame)
                elif name == "摆摊":
                    from .market.desktop import Market
                    page = Market(frame, embedded=True)
                elif name in ("梦魇夜叉", "天地"):
                    from .yacha_desktop import Yacha
                    page = Yacha(frame, name, self.spawns, self.monitor_control,
                                 alert_sound=self.alert_sound)
                else:
                    page = Hotkeys(frame)
            except Exception:
                frame.destroy()
                raise
            self.pages[name] = (frame, page)
            try:
                self.restore_page_preferences(name, page)
            except Exception:
                self.ui_state.log.exception("Cannot restore preferences for %s", name)
        return self.pages[name][1]

    def show(self, name):
        if name == self.active:
            return
        self.ensure_page(name)
        if not self.leave():
            return
        self.active = name
        self.nav.select(name)
        frame, page = self.pages[name]
        frame.pack(fill="both", expand=True)
        if hasattr(page, "enter"):
            page.enter()

    def restore_hotkeys(self, mode):
        if mode not in ("on", "off") or self.hotkeys_running():
            return
        try:
            if "快捷键" not in self.pages:
                frame = tk.Frame(self.body, bg=BG)
                self.pages["快捷键"] = (frame, Hotkeys(frame))
            self.pages["快捷键"][1].start(paused=mode == "off")
        except OSError as exc:
            messagebox.showwarning("快捷键未恢复", f"请在快捷键页重新启动。{exc}")

    def close(self, update_work=None):
        if self.updates.installing:
            return False
        if "摆摊" in self.pages and self.pages["摆摊"][1].busy:
            messagebox.showinfo("摆摊", "正在扫描并保存行情，请稍后再退出或更新。")
            return False
        if "打图" in self.pages:
            treasure = self.pages["打图"][1]
            if treasure.busy or treasure.editing:
                messagebox.showinfo("打图", "请等待当前操作完成后再退出。")
                return
            if treasure.scanner and treasure.scanner.records and not treasure.finished:
                if not messagebox.askyesno("保存打图记录", "本轮尚未结束。保存 JSON 并退出助手？"):
                    return
                treasure.scanner.save_results()
        hot = self.pages["快捷键"][1] if "快捷键" in self.pages else None
        mode = hot.update_mode() if hot and update_work else None
        if mode:
            (update_work / "hotkeys").write_text(mode, encoding="ascii")
        self.capture_session()
        self.ui_state.save()
        if self.leave():
            try:
                if hot:
                    hot.stop()
                if update_work:
                    from .update import detach
                    detach(BASE, update_work)
            except Exception:
                self.active = None
                self.show("首页")
                self.restore_hotkeys(mode)
                raise
            if hasattr(self, "monitor_control"):
                self.monitor_control.close()
            for name in ("天地", "梦魇夜叉"):
                entry = self.pages.get(name)
                if entry is not None:
                    entry[1].shutdown()
            if hasattr(self, "spawns"):
                self.spawns.close()
            self.root.destroy()
            return True


class Hotkeys:
    pair = None
    binding = None

    def __init__(self, frame):
        self.frame = frame
        self.proc = None
        self.timer = None
        self.hwnd = None
        panel = tk.Frame(frame, bg="white", padx=32, pady=24)
        panel.pack(expand=True, fill="x", padx=50)
        self.status = label(panel, "快捷键未启动", 18, INK, "bold")
        self.status.pack(anchor="w")
        label(panel, "返回首页后快捷键仍生效，可同时打图。聊天或输入价格前请按 Esc 暂停。", 10, MUTED).pack(anchor="w", pady=10)
        for key, text in [("1 / 2", "四轮后切单开，1 等人物 F1–F8 和宠物 Alt+D/Q，2 自动双防后切回"),
                          ("3", "每个角色先 Alt+Y 切换屏蔽，再 Alt+T 组队，左键选队长"), ("4", "移动到第一个对话选项"),
                          ("Esc", "暂停或恢复快捷键，右上角浮窗同步显示")]:
            line = tk.Frame(panel, bg="white")
            line.pack(fill="x", pady=4)
            label(line, key, 11, JADE, "bold", width=7, anchor="w").pack(side="left")
            label(line, text).pack(side="left")
        self.fixed = tk.BooleanVar(frame)
        row = tk.Frame(panel, bg="white")
        row.pack(fill="x", pady=(10, 0))
        tk.Checkbutton(row, text="固定双窗口", variable=self.fixed, bg="white",
                       command=self.change_pair).pack(side="left")
        self.bind_buttons = {}
        for side, title in (("A", "四开"), ("B", "单开")):
            control = button(row, f"绑定 {side} · {title}", lambda k=side: self.bind_game(k), "secondary")
            control.pack(side="left", padx=5)
            control.configure(state="disabled")
            self.bind_buttons[side] = control
        self.pair_hint = label(panel, "自动模式 · 1 / 2 选择最靠前的另一个游戏窗口", 10, MUTED)
        self.pair_hint.pack(anchor="w", pady=(5, 0))
        controls = tk.Frame(panel, bg="white")
        controls.pack(fill="x", pady=(16, 0))
        self.toggle = button(controls, "启动快捷键", self.switch)
        self.toggle.pack(side="left")
        button(controls, "停止", self.stop, "secondary").pack(side="left", padx=10)
        label(panel, "如果游戏以管理员身份运行，请退出助手，右键主程序选择「以管理员身份运行」。", 10, MUTED).pack(anchor="w", pady=(12, 0))

    def change_pair(self):
        self.stop()
        self.pair = {} if self.fixed.get() else None
        for control in self.bind_buttons.values():
            control.configure(state="normal" if self.fixed.get() else "disabled")
        self.pair_hint.configure(text="固定模式 · 分别绑定 A 和 B，再启动快捷键。1 / 2 / 3 只在 A 触发。"
                                 if self.fixed.get() else "自动模式 · 1 / 2 选择最靠前的另一个游戏窗口")

    def bind_game(self, side):
        self.stop()
        self.pair.pop(side, None)
        self.pair_hint.configure(text=f"请在 3 秒内切到窗口 {side}，保持前台直到绑定完成")
        self.binding = self.frame.after(3000, self.capture_game, side)

    def capture_game(self, side):
        from .game import identity
        from .yacha_desktop import foreground
        self.binding = None
        hwnd, pid = foreground()
        path = identity(hwnd) if hwnd and pid else None
        other = self.pair.get("B" if side == "A" else "A")
        if not path:
            hint = "未检测到游戏主窗口，请重新绑定"
        elif other and other[0] == hwnd:
            hint = "A 和 B 不能是同一窗口，请重新绑定"
        elif other and other[2] != path:
            hint = "两个窗口须来自同一游戏程序，请重新绑定"
        else:
            self.pair[side] = (hwnd, pid, path)
            hint = "请启动快捷键，1 / 2 / 3 只在 A 触发" if len(self.pair) == 2 else "请继续绑定另一窗口"
        ids = "  ".join(f"{k} · {self.pair[k][0] if k in self.pair else '未绑定'}" for k in "AB")
        self.pair_hint.configure(text=f"{ids}    {hint}")

    def update_mode(self):
        if self.proc is None or self.proc.poll() is not None:
            return None
        if self.pair is not None:  # Never restore a fixed session in automatic mode.
            return None
        # Query the script directly, including when its status label is stale.
        if self.hwnd:
            state = ctypes.c_size_t()
            ok = ctypes.windll.user32.SendMessageTimeoutW(
                ctypes.c_void_p(self.hwnd), 0x8003, 0, 0, 2, 500, ctypes.byref(state))
            if ok and state.value == 1:
                return "on"
        # Fail closed if the script has not started or is no longer responding.
        return "off"

    def check_pair(self):
        if self.pair is None:
            return True
        from .game import window_pid
        for side, (hwnd, pid, _) in list(self.pair.items()):
            if window_pid(hwnd) != pid:
                self.stop()
                del self.pair[side]
                self.pair_hint.configure(text=f"窗口 {side} 已失效，请重新绑定后启动快捷键")
                return False
        return True

    def start(self, paused=False):
        if self.proc is not None:
            return
        folder = BASE / "hotkeys"
        args = [str(folder / "AutoHotkey64.exe"), "SuiteHotkeys.ahk", "--managed"]
        if paused:
            args.append("--paused")
        if self.pair is not None:
            if self.binding or len(self.pair) != 2:
                self.status.configure(text="请先完成 A、B 两个窗口的绑定")
                return
            if not self.check_pair():
                return
            args.append("--pair")
            for side in "AB":
                args.extend(str(value) for value in self.pair[side][:2])
        self.proc = subprocess.Popen(args, cwd=folder)
        self.poll()

    def switch(self):
        if self.proc is None:
            self.start()
        elif self.hwnd:
            ctypes.windll.user32.PostMessageW(ctypes.c_void_p(self.hwnd), 0x8001, 0, 0)

    def poll(self):
        self.timer = None
        if self.proc.poll() is not None:
            code = self.proc.returncode
            self.proc = None
            self.hwnd = None
            self.status.configure(text=f"启动失败 · 错误码 {code}" if code else "快捷键已停止", fg=INK)
            self.toggle.configure(text="启动快捷键", state="normal")
            return
        if not self.check_pair():
            return
        find = ctypes.windll.user32.FindWindowW
        find.restype = ctypes.c_void_p
        self.hwnd = None
        for state, title, action, color in [("on", "快捷键已开启", "暂停快捷键", JADE),
                                            ("off", "快捷键已暂停", "恢复快捷键", "#a23e32"),
                                            ("typing", "打字保护中", "暂停快捷键", "#915800"),
                                            ("focus", "输入框保护中", "暂停快捷键", "#915800"),
                                            ("hero", "等待人物 F1–F8", "暂停快捷键", "#265d94"),
                                            ("pet", "等待宠物 Alt+D/Q", "暂停快捷键", "#265d94"),
                                            ("battle", "正在执行战斗", "暂停快捷键", "#265d94"),
                                            ("team", "正在组队选人", "暂停快捷键", "#265d94")]:
            self.hwnd = find(None, f"MHXY-{self.proc.pid}-{state}")
            if self.hwnd:
                self.status.configure(text=title, fg=color)
                self.toggle.configure(text=action, state="normal")
                break
        if not self.hwnd:
            self.status.configure(text="正在连接快捷键浮窗…")
            self.toggle.configure(state="disabled")
        self.timer = self.frame.after(250, self.poll)

    def stop(self):
        if self.binding:
            self.frame.after_cancel(self.binding)
            self.binding = None
            self.pair_hint.configure(text="绑定已取消，请重新选择窗口")
        if self.timer:
            self.frame.after_cancel(self.timer)
            self.timer = None
        if self.proc is not None:
            if self.hwnd:
                ctypes.windll.user32.PostMessageW(ctypes.c_void_p(self.hwnd), 0x8002, 0, 0)
            try:
                self.proc.wait(timeout=.6)
            except subprocess.TimeoutExpired:
                self.proc.terminate()
                self.proc.wait(timeout=2)
            self.proc = self.hwnd = None
        self.status.configure(text="快捷键未启动", fg=INK)
        self.toggle.configure(text="启动快捷键", state="normal")
        return True
