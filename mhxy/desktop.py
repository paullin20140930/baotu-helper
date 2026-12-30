"""Single-window launcher. Hotkeys run independently of page navigation."""
import ctypes
from pathlib import Path
import subprocess
import tkinter as tk
from tkinter import messagebox

from .floating import Floating
from .game import GameControls
from .update_ui import Updates

BG, INK, MUTED, JADE = "#f1f5f8", "#143447", "#496476", "#08766e"
FONT = "Microsoft YaHei UI"
BASE = Path(__file__).resolve().parents[1]


def label(parent, text, size=11, color=INK, weight="normal", **kwargs):
    return tk.Label(parent, text=text, bg=parent["bg"], fg=color,
                    font=(FONT, size, weight), **kwargs)


def button(parent, text, command, color=JADE):
    return tk.Button(parent, text=text, command=command, font=(FONT, 10, "bold"),
                     bg=color, fg="white", activebackground=INK, activeforeground="white",
                     cursor="hand2", relief="flat", padx=16, pady=8, bd=0)


class Assistant:
    def __init__(self, root):
        self.root = root
        root.title("梦幻助手")
        root.geometry("1080x680")
        root.minsize(820, 510)
        root.configure(bg=BG)
        root.protocol("WM_DELETE_WINDOW", self.close)
        nav = tk.Frame(root, bg=INK, padx=22, pady=11)
        nav.pack(fill="x")
        label(nav, "梦幻助手", 16, "white", "bold").pack(side="left")
        self.caption = label(nav, "功能中心", 11, "#b4d3df")
        self.caption.pack(side="left", padx=20)
        self.back = button(nav, "‹  返回首页", lambda: self.show("首页"), "#315267")
        self.body = tk.Frame(root, bg=BG)
        self.body.pack(fill="both", expand=True)
        self.pages = {}
        self.active = None
        self.show("首页")
        self.floating = Floating(self)

    def home(self, frame):
        area = tk.Frame(frame, bg=BG)
        area.pack(expand=True, fill="x", padx=16)
        header = tk.Frame(area, bg=BG)
        header.pack(fill="x", pady=(0, 10))
        label(header, "选择一项功能", 21, INK, "bold").pack(side="left")
        status = label(area, "", 10, MUTED)
        status.pack(anchor="w", pady=(0, 8))
        self.game = GameControls(header, status, button)
        row = tk.Frame(area, bg=BG)
        row.pack(fill="x")
        for i, (title, symbol, description, action, color) in enumerate([
            ("打图", "图", "扫描藏宝图提示\n按地图整理包裹位置", "进入分图", "#126e69"),
            ("摆摊", "价", "批量读取摊位截图\n对比摆摊价与求购价", "打开比价", "#265d94"),
            ("装备", "装", "录入角色装备\n对比多套换装属性", "换装对比", "#47638d"),
            ("天地", "星", "天罡与地煞提醒\n红框与响铃", "查找天地", "#944531"),
            ("梦魇夜叉", "夜", "识别场景黄字\n标记位置并响铃", "查找夜叉", "#704586"),
            ("快捷键", "键", "管理战斗和组队按键\n在游戏中查看开关状态", "管理快捷键", "#80562e"),
        ]):
            row.columnconfigure(i, weight=1, uniform="cards")
            card = tk.Frame(row, bg="white", highlightthickness=1, highlightbackground="#d7e3eb")
            card.grid(row=0, column=i, sticky="nsew", padx=4)
            tk.Frame(card, bg=color, height=4).pack(fill="x")
            inner = tk.Frame(card, bg="white", padx=6, pady=22)
            inner.pack(fill="both", expand=True)
            tk.Label(inner, text=symbol, bg=color, fg="white", font=(FONT, 17, "bold"),
                     width=3, pady=4).pack(anchor="w")
            label(inner, title, 16, INK, "bold").pack(anchor="w", pady=(14, 6))
            label(inner, description, 10, MUTED, justify="left").pack(anchor="w")
            open_page = button(inner, action + "  ›", lambda name=title: self.show(name), color)
            open_page.configure(padx=3)
            open_page.pack(fill="x", pady=(22, 0))
        label(area, "返回首页会暂停打图、摆摊和怪物监控，快捷键继续运行。输入文字前请按 Esc 暂停快捷键。", 10, MUTED).pack(anchor="w", pady=(18, 0))

        self.updates = Updates(self, BASE, area)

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

    def show(self, name):
        if name not in self.pages:
            frame = tk.Frame(self.body, bg=BG)
            try:
                if name == "首页":
                    page = self.home(frame)
                elif name == "打图":
                    from .baotu.desktop import Treasure
                    page = Treasure(frame, self.hotkeys_running)
                elif name == "装备":
                    from .gear_ui import GearPage
                    page = GearPage(frame)
                elif name == "摆摊":
                    from .market.desktop import Market
                    page = Market(frame, embedded=True)
                elif name in ("梦魇夜叉", "天地"):
                    from .yacha_desktop import Yacha
                    page = Yacha(frame, name)
                else:
                    page = Hotkeys(frame)
            except Exception:
                frame.destroy()
                raise
            self.pages[name] = (frame, page)
        if not self.leave():
            return
        self.active = name
        self.caption.configure(text="功能中心" if name == "首页" else name)
        if name == "首页":
            self.back.pack_forget()
        else:
            self.back.pack(side="right")
        frame, page = self.pages[name]
        frame.pack(fill="both", expand=True)
        if hasattr(page, "enter"):
            page.enter()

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
        if self.leave():
            if "快捷键" in self.pages:
                self.pages["快捷键"][1].stop()
            if update_work:
                from .update import detach
                detach(BASE, update_work)
            self.root.destroy()
            return True


class Hotkeys:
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
        for key, text in [("1 / 2", "Alt+Q / Alt+D 四轮后切窗，2 会在另一个梦幻窗口再发一次 Alt+D"),
                          ("3", "每个角色先 Alt+Y 切换屏蔽，再 Alt+T 组队，左键选队长"), ("4", "移动到第一个对话选项"),
                          ("Esc", "暂停或恢复快捷键，右上角浮窗同步显示")]:
            line = tk.Frame(panel, bg="white")
            line.pack(fill="x", pady=4)
            label(line, key, 11, JADE, "bold", width=7, anchor="w").pack(side="left")
            label(line, text).pack(side="left")
        controls = tk.Frame(panel, bg="white")
        controls.pack(fill="x", pady=(16, 0))
        self.toggle = button(controls, "启动快捷键", self.switch)
        self.toggle.pack(side="left")
        button(controls, "停止", self.stop, MUTED).pack(side="left", padx=10)
        label(panel, "如果游戏以管理员身份运行，请退出助手，右键主程序选择「以管理员身份运行」。", 10, MUTED).pack(anchor="w", pady=(12, 0))

    def switch(self):
        if self.proc is None:
            folder = BASE / "hotkeys"
            self.proc = subprocess.Popen([str(folder / "AutoHotkey64.exe"), "SuiteHotkeys.ahk", "--managed"], cwd=folder)
            self.poll()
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
        find = ctypes.windll.user32.FindWindowW
        find.restype = ctypes.c_void_p
        self.hwnd = None
        for state, title, action, color in [("on", "快捷键已开启", "暂停快捷键", JADE),
                                            ("off", "快捷键已暂停", "恢复快捷键", "#a23e32"),
                                            ("typing", "打字保护中", "暂停快捷键", "#915800"),
                                            ("focus", "输入框保护中", "暂停快捷键", "#915800"),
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
