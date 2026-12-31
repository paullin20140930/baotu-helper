"""Home-page controls for independent Windows game clients."""
import ctypes
from ctypes import wintypes
import json
import os
from pathlib import Path
import re
import sys
from threading import Thread
import time
import logging
from pathlib import PureWindowsPath

from .ocr import create_engine
from .game_exit import confirm
from tkinter import filedialog, messagebox, ttk

from .window_path import executable

SETTINGS = Path(os.environ.get("APPDATA") or Path.home()) / "MHXY" / "game.json"
TITLE = re.compile(r"^梦幻西游\s*ONLINE(?:$|[\s\-（(])", re.I)


def settings():
    try:
        data = json.loads(SETTINGS.read_text(encoding="utf-8"))
        if isinstance(data, dict) and "launcher" not in data:
            data.setdefault("count", 5)
            if (type(data["count"]) is int and 1 <= data["count"] <= 5
                    and isinstance(data.get("client", ""), str)):
                return data
        if (isinstance(data, dict) and isinstance(data.get("launcher"), str)
                and data["launcher"].lower().endswith((".exe", ".lnk"))
                and type(data.get("count")) is int and 1 <= data["count"] <= 5
                and isinstance(data.get("client", ""), str)):
            return data
    except (OSError, ValueError):
        pass
    return {}


def caption(hwnd):
    title = ctypes.create_unicode_buffer(512)
    ctypes.windll.user32.GetWindowTextW(wintypes.HWND(hwnd), title, len(title))
    return title.value


def identity(hwnd, launching=False):
    user = ctypes.windll.user32
    handle = wintypes.HWND(hwnd)
    if user.IsWindowVisible(handle) and not user.GetWindow(handle, 4):  # GW_OWNER
        if TITLE.match(caption(hwnd)):
            return executable(hwnd)
        if launching and "聊天" not in caption(hwnd):
            path = executable(hwnd)
            if path and PureWindowsPath(path).stem.lower() in {
                    "mylauncher_x64r", "mypclauncher_x64r", "mygame_x64r"}:
                rect = wintypes.RECT()
                if (user.GetWindowRect(handle, ctypes.byref(rect))
                        and rect.right - rect.left >= 320 and rect.bottom - rect.top >= 240):
                    return path
    return None


def windows(launching=False):
    result = {}
    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def visit(hwnd, _):
        path = identity(hwnd, launching)
        if path:
            result[hwnd] = path
        return True

    if not ctypes.windll.user32.EnumWindows(visit, 0):
        raise ctypes.WinError()
    return result


def request_close(targets, client):
    sent = set()
    for hwnd, path in targets.items():
        if path == client and identity(hwnd) == client:
            if ctypes.windll.user32.PostMessageW(wintypes.HWND(hwnd), 0x0010, 0, 0):
                sent.add(hwnd)
    return sent


class GameControls:
    def __init__(self, header, status, button):
        self.header = header
        self.status = status
        self.data = settings()
        self.busy = False
        self.buttons = [
            button(header, "启动设置", self.configure, "#496476"),
            button(header, "一键退出游戏", self.quit_games, "#944531"),
            button(header, "一键启动", self.launch),
        ]
        for control in self.buttons:
            control.pack(side="right", padx=4)
        self.count = ttk.Combobox(header, width=5, state="readonly",
                                  values=[f"{n} 开" for n in range(1, 6)])
        self.count.current(self.data.get("count", 5) - 1)
        self.count.pack(side="right", padx=4)
        self.count.bind("<<ComboboxSelected>>", self.change_count)
        self.describe()

    def change_count(self, event):
        if not self.save(dict(self.data, count=self.count.current() + 1)):
            self.count.current(self.data.get("count", 5) - 1)

    def describe(self):
        self.status.config(text=("每次启动 {} 个窗口 · {}".format(
            self.data["count"], Path(self.data["launcher"]).name)
            if "launcher" in self.data else "选择启动数量，首次启动时选择游戏程序。"))

    def save(self, data):
        try:
            SETTINGS.parent.mkdir(parents=True, exist_ok=True)
            temp = SETTINGS.with_suffix(".tmp")
            temp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
            temp.replace(SETTINGS)
        except OSError as exc:
            messagebox.showerror("无法保存游戏设置", str(exc), parent=self.header)
            return False
        self.data = data
        self.describe()
        return True

    def configure(self):
        path = filedialog.askopenfilename(parent=self.header, title="选择平时启动梦幻西游的程序或快捷方式",
                                          filetypes=[("游戏程序", "*.exe *.lnk")])
        if not path or Path(path).suffix.lower() not in (".exe", ".lnk"):
            return False
        data = dict(launcher=path, count=self.data.get("count", 5))
        if "launcher" not in self.data and self.data.get("client"):
            data["client"] = self.data["client"]
        return self.save(data)

    def state(self, busy, text):
        self.busy = busy
        self.count.config(state="disabled" if busy else "readonly")
        for control in self.buttons:
            control.config(state="disabled" if busy else "normal")
        self.status.config(text=text)

    def launch(self):
        if self.busy or sys.platform != "win32":
            return
        if "launcher" not in self.data or not Path(self.data["launcher"]).is_file():
            if not self.configure():
                return
        try:
            self.before = set(windows(launching=True))
        except OSError as exc:
            self.state(False, str(exc))
            return
        self.start_one(0)

    def start_one(self, done):
        path = Path(self.data["launcher"])
        total = self.data["count"]
        try:
            shell = ctypes.windll.shell32.ShellExecuteW
            shell.restype = ctypes.c_void_p
            result = shell(None, "open", str(path), None, str(path.parent), 1)
            if not result or result <= 32:
                raise OSError("Windows 启动失败，错误码 {}".format(result or 0))
        except OSError as exc:
            self.state(False, "已启动 {} 次，后续启动已停止。{}".format(done, exc))
            return
        self.state(True, f"正在等待第 {done+1}/{total} 个游戏窗口…")
        self.header.after(200, self.wait_for_window, done + 1, 50)

    def wait_for_window(self, sent, remaining):
        try:
            opened = set(windows(launching=True)) - self.before
        except OSError as exc:
            self.state(False, str(exc))
            return
        total = self.data["count"]
        if len(opened) >= total or sent == total:
            self.header.after(1500, self.arrange, 40)
        elif len(opened) >= sent or remaining <= 1:
            self.header.after(1000, self.start_one, sent)
        else:
            self.header.after(200, self.wait_for_window, sent, remaining - 1)

    def arrange(self, retries):
        total = self.data["count"]
        try:
            new = {h: p for h, p in windows(launching=True).items() if h not in self.before}
        except OSError as exc:
            self.state(False, str(exc))
            return
        if retries and (len(new) != total or len(set(new.values())) > 1):
            self.state(True, f"正在等待游戏窗口 {len(new)}/{total}…")
            self.header.after(750, self.arrange, retries - 1)
        elif len(new) > total or len(set(new.values())) > 1:
            self.state(False, "发现额外游戏窗口，已跳过平铺。")
        elif len(new) > 1:
            placed = tile(new)
            self.state(False, f"已请求平铺 {placed}/{total} 个新窗口，请扫码登录。")
        else:
            self.state(False, f"已检测到 {len(new)}/{total} 个新窗口，请检查启动设置，确认所选程序可手动重复打开独立窗口。")

    def quit_games(self):
        if self.busy or sys.platform != "win32":
            return
        try:
            targets = windows()
        except OSError as exc:
            self.state(False, str(exc))
            return
        client = self.data.get("client")
        paths = set(targets.values())
        if not paths or (client and client not in paths):
            self.state(False, "未找到匹配的游戏窗口。请检查游戏权限或重新设置启动程序。")
            return
        if not client:
            if len(paths) != 1:
                self.state(False, "检测到多个游戏安装路径，请只保留要绑定的客户端后重试。")
                return
            client = paths.pop()
            if not messagebox.askyesno("首次确认退出范围",
                    f"关闭以下程序的全部 {len(targets)} 个游戏窗口？\n{client}\n\n以后点击将直接关闭该路径下的游戏窗口。",
                    parent=self.header):
                return
            if not self.save(dict(self.data, client=client)):
                return
        selected = {h: path for h, path in targets.items() if path == client}
        self.state(True, f"正在退出 {len(selected)} 个窗口，请暂时不要切换窗口。")
        worker = Thread(target=close_clients, args=(selected, client), daemon=True)
        worker.start()
        self.header.after(250, self.check_exit, worker, selected, client)

    def check_exit(self, worker, selected, client):
        if worker.is_alive():
            self.header.after(250, self.check_exit, worker, selected, client)
            return
        closed = sum(not ctypes.windll.user32.IsWindow(wintypes.HWND(hwnd)) for hwnd in selected)
        self.state(False, f"已关闭 {closed}/{len(selected)} 个游戏窗口。" +
                   ("请手动确认剩余窗口，并检查运行权限。" if closed < len(selected) else ""))


def close_clients(selected, client):
    engine = None
    for hwnd, path in selected.items():
        try:
            seen = set()
            for _ in range(5):
                role = caption(hwnd)
                if not role or role in seen or not request_close({hwnd: path}, client):
                    break
                seen.add(role)
                time.sleep(.4)
                if identity(hwnd) != client:
                    break
                if engine is None:
                    engine = create_engine()
                if not confirm(hwnd, client, identity, engine):
                    break
                # A successful tab exit normally selects the next character.
                for _ in range(20):
                    time.sleep(.25)
                    if identity(hwnd) != client or caption(hwnd) != role:
                        break
                if identity(hwnd) != client or caption(hwnd) == role:
                    break
                time.sleep(.6)
        except Exception:
            logging.exception("无法自动确认游戏退出")
    time.sleep(1)


def layout(area, count):
    left, top, right, bottom = area
    cols = 3 if count == 5 else min(2, count)
    rows = (count + cols - 1) // cols
    width, height = (right - left) // cols, (bottom - top) // rows
    for i in range(count):
        row, col = divmod(i, cols)
        used = min(cols, count - row * cols)
        yield left + (cols - used) * width // 2 + col * width, top + row * height, width, height


def tile(targets):
    user = ctypes.windll.user32
    area = wintypes.RECT()
    if not user.SystemParametersInfoW(48, 0, ctypes.byref(area), 0):  # SPI_GETWORKAREA
        return 0
    placed = 0
    cells = layout((area.left, area.top, area.right, area.bottom), len(targets))
    for (hwnd, path), cell in zip(targets.items(), cells):
        if identity(hwnd, launching=True) != path:
            continue
        handle = wintypes.HWND(hwnd)
        if user.IsIconic(handle) or user.IsZoomed(handle):
            user.ShowWindowAsync(handle, 9)
        # Don't activate the client or block Tk on a loading game.
        if user.SetWindowPos(handle, None, *cell, 0x4014):
            placed += 1
    return placed
