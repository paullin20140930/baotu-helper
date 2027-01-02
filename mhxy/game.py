"""Home-page controls for independent Windows game clients."""
import ctypes
from ctypes import wintypes
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from threading import Event, Thread
from queue import Queue
import time
import logging
from pathlib import PureWindowsPath

from .ocr import create_engine
from .game_exit import bounds, click_button, confirm, ExitDebug
from tkinter import ttk
from .dialogs import filedialog, messagebox, center_dialog
import tkinter as tk

from .window_path import executable

SETTINGS = Path(os.environ.get("APPDATA") or Path.home()) / "MHXY" / "game.json"
TITLE = re.compile(r"^梦幻西游\s*ONLINE(?:$|[\s\-（(])", re.I)
EXIT_MENU_REMINDER = ("请展开要退出窗口顶部的 Menu 标签栏，确认每个 Tab 的关闭 X 可见。"
                      "助手会尝试自动点击标题栏的向下箭头展开；若未能展开，请先手动展开，"
                      "否则多 Tab 窗口将无法拆分退出。")


def exit_confirmation(count):
    return (f"退出所选 {count} 个窗口内的全部账号（包括后台 Tab）？\n\n"
            f"提醒：{EXIT_MENU_REMINDER}")


def settings():
    try:
        data = json.loads(SETTINGS.read_text(encoding="utf-8"))
        if isinstance(data, dict) and "launcher" not in data:
            data.setdefault("count", 5)
            if (type(data["count"]) is int and 1 <= data["count"] <= 6
                    and isinstance(data.get("client", ""), str)):
                return data
        if (isinstance(data, dict) and isinstance(data.get("launcher"), str)
                and data["launcher"].lower().endswith((".exe", ".lnk"))
                and type(data.get("count")) is int and 1 <= data["count"] <= 6
                and isinstance(data.get("client", ""), str)):
            return data
    except (OSError, ValueError):
        pass
    return {}


def caption(hwnd):
    title = ctypes.create_unicode_buffer(512)
    ctypes.windll.user32.GetWindowTextW(wintypes.HWND(hwnd), title, len(title))
    return title.value


LAUNCHERS = {"my_new", "mylauncher_x64r", "mypclauncher_x64r", "mygame_x64r"}


def launcher_target(path):
    """Resolve a selected Windows shortcut without running its target."""
    if path.lower().endswith(".lnk"):
        try:
            shell = Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
            path = subprocess.check_output(
                [str(shell), "-NoProfile", "-NonInteractive", "-Command",
                 "[Console]::OutputEncoding = [Text.Encoding]::UTF8; "
                 "(New-Object -ComObject WScript.Shell).CreateShortcut($env:MHXY_LINK).TargetPath"],
                env=dict(os.environ, MHXY_LINK=path), timeout=4,
                creationflags=subprocess.CREATE_NO_WINDOW).decode("utf-8-sig").strip()
        except (KeyError, OSError, subprocess.SubprocessError, UnicodeError):
            logging.warning("Cannot resolve launcher shortcut")
            return None
    return path.casefold() if path.lower().endswith(".exe") else None


def identity(hwnd, launching=False, launcher=None):
    user = ctypes.windll.user32
    handle = wintypes.HWND(hwnd)
    if not user.IsWindowVisible(handle):
        return None
    title = caption(hwnd)
    if TITLE.match(title) and not user.GetWindow(handle, 4):  # GW_OWNER
        return executable(hwnd)
    if launching and "聊天" not in title:
        path = executable(hwnd)
        if path and (path == launcher or PureWindowsPath(path).stem.lower() in LAUNCHERS):
            rect = wintypes.RECT()
            if (user.GetWindowRect(handle, ctypes.byref(rect))
                    and rect.right - rect.left >= 320 and rect.bottom - rect.top >= 240):
                return path
    return None


def windows(launching=False, launcher=None):
    result = {}
    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def visit(hwnd, _):
        path = identity(hwnd, launching, launcher)
        if path:
            result[hwnd] = path
        return True

    if not ctypes.windll.user32.EnumWindows(visit, 0):
        raise ctypes.WinError()
    return result


def window_pid(hwnd):
    pid = wintypes.DWORD()
    ctypes.windll.user32.GetWindowThreadProcessId(wintypes.HWND(hwnd), ctypes.byref(pid))
    return pid.value


class ExistingWindows:
    """Exclude pre-launch windows, including hidden ones and recreated game windows."""
    def __init__(self, assistant):
        user = ctypes.windll.user32
        self.assistant = assistant
        self.handles = set()
        self.game_pids = set()
        self.candidates = {}
        self.preferred = {}

        @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
        def remember(hwnd, _):
            if user.IsWindowVisible(wintypes.HWND(hwnd)):
                self.handles.add((hwnd, window_pid(hwnd)))
            return True

        if not user.EnumWindows(remember, 0):
            raise ctypes.WinError()

    def __contains__(self, hwnd):
        return bool(self.exclusion(hwnd))

    def exclusion(self, hwnd):
        if (hwnd, window_pid(hwnd)) in self.handles:
            return "启动前已有窗口"
        user = ctypes.windll.user32
        user.GetAncestor.restype = wintypes.HWND
        owner = user.GetAncestor(wintypes.HWND(hwnd), 3)  # GA_ROOTOWNER
        pid = window_pid(hwnd)
        if not pid:
            return "进程已退出或无法读取"
        if pid in self.game_pids:
            return "属于已打开的游戏进程"
        if owner and owner != hwnd and (owner, window_pid(owner)) in self.handles:
            return "属于原窗口的附属窗口"
        return None


def prepare_return_window(user, launcher, assistant):
    # When the launcher closes, prefer the assistant behind it over an old game.
    # Don't activate, move, resize or promote the assistant to the topmost band.
    if not assistant or user.GetForegroundWindow() != launcher:
        return
    handle, fallback = wintypes.HWND(launcher), wintypes.HWND(assistant)
    if (user.IsWindowVisible(fallback) and not user.IsIconic(fallback)
            and not user.GetWindowLongW(handle, -20) & 8):
        user.SetWindowPos(fallback, handle, 0, 0, 0, 0, 0x0213)


def request_close(targets, client):
    sent = set()
    for hwnd, path in targets.items():
        if path == client and identity(hwnd) == client:
            if ctypes.windll.user32.PostMessageW(wintypes.HWND(hwnd), 0x0010, 0, 0):
                sent.add(hwnd)
    return sent


def advance_login(hwnd, path, engine, stop, clicked, target_path=None, before=(), log=None, launcher_only=False, allow_ocr=True):
    from PIL import ImageGrab, ImageChops
    from .game_login import login_step, template_step

    user = ctypes.windll.user32
    user.GetForegroundWindow.restype = user.WindowFromPoint.restype = user.GetAncestor.restype = wintypes.HWND
    handle = wintypes.HWND(hwnd)
    title = caption(hwnd).strip()
    pid = window_pid(hwnd)
    stem = PureWindowsPath(path).stem.lower()
    # my.exe starts my_new.exe with the same title as the QR client.
    # Never treat a title containing a role/server as a login screen.
    dual = stem == "my_new" and not (TITLE.match(title) and not TITLE.fullmatch(title))
    launcher = dual or stem in {"mylauncher_x64r", "mypclauncher_x64r"} or (
        (path == target_path or stem == "mygame_x64r") and not TITLE.match(title))
    if launcher_only and not launcher:
        return "跳过非启动器窗口"
    if not launcher and not TITLE.fullmatch(title):
        return "跳过非登录窗口"
    if hwnd in before or stop.is_set():
        return None
    if user.IsIconic(handle):
        user.ShowWindowAsync(handle, 9)
    for _ in range(10):
        if user.GetForegroundWindow() == hwnd:
            break
        user.BringWindowToTop(handle)
        user.SetForegroundWindow(handle)
        if stop.wait(.15):
            return None
    else:
        if user.GetForegroundWindow() != hwnd:
            return "无法前置，请点一下新窗口"
    box = bounds(user, handle)
    if not box or box[2]-box[0] < 320 or box[3]-box[1] < 240:
        return "启动窗口尺寸不足"

    def current(target):
        if not stop.is_set() and target not in before and window_pid(target) == pid and caption(target).strip() == title:
            return identity(target, launching=True, launcher=target_path)

    if user.GetForegroundWindow() != hwnd:
        return "无法前置，请点一下新窗口"
    image = ImageGrab.grab(bbox=box, all_screens=True)
    started = time.monotonic()
    def traced_engine(*args, **kwargs):
        result = engine(*args, **kwargs)
        if log and launcher_only:
            rows = result[0] or []
            log.record(f"PID {pid} OCR", repr([(str(t), round(float(c), 3)) for _, t, c in rows]))
        return result
    def report(name, score, point):
        if log:
            log.record(f"PID {pid} 模板", f"HWND={hwnd}, {name}, score={score:.3f}, point={point}")
    from .game_login import qr_ready
    matched = ("扫码就绪", None) if not launcher and qr_ready(image) else template_step(image, launcher, report)
    if launcher and matched:
        if stop.wait(.12): return None
        again = template_step(ImageGrab.grab(bbox=box, all_screens=True), True, report)
        if not again or max(abs(a-b) for a,b in zip(matched[1],again[1])) > 3:
            return "等待登录按钮稳定"
    if matched:
        step, point = matched
    elif allow_ocr:
        step, point = login_step(image, launcher, traced_engine)
    else:
        return "等待模板匹配"

    if log and launcher_only and point is None and step == "等待启动器" and log.path:
        try:
            folder = log.path.parent / "login_debug"
            folder.mkdir(exist_ok=True)
            roi = (int(image.width*800/1350), int(image.height*530/800), int(image.width*1200/1350), int(image.height*730/800))
            dest = folder / f"{pid}_{hwnd}.png"
            image.crop(roi).save(dest)
            log.record(f"PID {pid} 截图", str(dest))
        except OSError:
            logging.exception("Cannot save login ROI")
    if log and launcher_only:
        log.record(f"PID {pid} 识别", f"HWND={hwnd}, title={title!r}, box={box}, foreground={user.GetForegroundWindow()}, step={step}, point={point}, elapsed={time.monotonic()-started:.2f}s")
    if not launcher_only and dual and step == "等待启动器" and TITLE.fullmatch(title):
        step, point = login_step(image, False, engine)
    elif not launcher_only and step == "等待登录页" and (path == target_path or stem == "mygame_x64r"):
        step, point = login_step(image, True, engine)
    if current(hwnd) != path:
        return "识别期间窗口身份变化"
    if bounds(user, handle) != box:
        return "识别期间窗口位置变化"
    if point and (hwnd, path, step) not in clicked:
        if step == "登录":
            x, y = box[0] + point[0], box[1] + point[1]
            child = user.WindowFromPoint(wintypes.POINT(x, y))
            root = user.GetAncestor(wintypes.HWND(child), 2) if child else None
            if log:
                log.record(f"PID {pid} 命中", f"target={hwnd}, root={root}, root_pid={window_pid(root) if root else None}, screen=({x},{y})")
            if root and root != hwnd and window_pid(root) == pid:
                for key, candidates in getattr(before, "candidates", {}).values():
                    if key[0] == "launcher" and (hwnd, path) in candidates and (root, path) in candidates:
                        if identity(root, launching=True, launcher=target_path) == path and root not in before:
                            return f"切换登录窗口:{root}"
        x, y = point
        patch = (max(0, x-15), max(0, y-8), min(image.width, x+15), min(image.height, y+8))
        screen_patch = tuple(v + box[i % 2] for i, v in enumerate(patch))
        label = f"{hwnd} {PureWindowsPath(path).name}"
        def diagnostic(detail):
            if log:
                log.record(label + " 点击", detail)
        for attempt in range(3):
            if stop.is_set() or current(hwnd) != path or bounds(user, handle) != box:
                break
            if user.GetForegroundWindow() != hwnd:
                user.BringWindowToTop(handle)
                user.SetForegroundWindow(handle)
                if stop.wait(.15):
                    break
            if user.GetForegroundWindow() != hwnd:
                diagnostic("重试：无法恢复前台焦点")
                continue
            if step not in ("登录", "下一步"):
                fresh = ImageGrab.grab(bbox=screen_patch, all_screens=True)
                if ImageChops.difference(image.crop(patch), fresh).getbbox():
                    diagnostic("按钮区域已变化，需要重新识别")
                    break
            elif step == "登录":
                child = user.WindowFromPoint(wintypes.POINT(box[0] + x, box[1] + y))
                root = user.GetAncestor(wintypes.HWND(child), 2) if child else None
                if root and root != hwnd and window_pid(root) == pid:
                    for key, candidates in getattr(before, "candidates", {}).values():
                        if key[0] == "launcher" and (hwnd, path) in candidates and (root, path) in candidates and identity(root, launching=True, launcher=target_path) == path and root not in before:
                            return f"切换登录窗口:{root}"
            if step == "登录":
                prepare_return_window(user, hwnd, getattr(before, "assistant", None))
            if click_button(user, hwnd, path, current, box, point, diagnostic=diagnostic):
                return step
            if stop.wait(.15):
                break
        return f"已定位「{step}」，点击未完成，请保持窗口在前台"
    if user.GetForegroundWindow() != hwnd:
        return "识别期间窗口失去焦点"
    if point:
        return "等待页面切换"
    if step == "等待启动器":
        return "未识别到启动器登录按钮"
    return step


class LaunchLog:
    """Keep only the latest launch. Do not record screenshots or window titles."""
    def __init__(self, path, launcher, total):
        self.path = path
        self.previous = {}
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("", encoding="utf-8-sig")
        except OSError:
            self.path = None
        name = PureWindowsPath(launcher).name if launcher else "快捷方式未解析"
        self.record("启动", f"{name}，目标 {total} 个新窗口")

    def record(self, key, detail):
        if not self.path or self.previous.get(key) == detail:
            return
        self.previous[key] = detail
        try:
            with self.path.open("a", encoding="utf-8") as log:
                log.write(f"{time.strftime('%H:%M:%S')}  {key}  {detail}\n")
        except OSError:
            self.path = None


def launch_windows(before, launcher, log=None):
    """Count launcher instances, not each top-level surface created by one launcher."""
    detected = windows(launching=True, launcher=launcher)
    selected = {}
    groups = {}
    skipped = 0
    for hwnd, path in detected.items():
        if not isinstance(before, ExistingWindows):
            if hwnd not in before:
                selected[hwnd] = path
            else:
                skipped += 1
            continue
        name = PureWindowsPath(path)
        label = f"{hwnd} {name.name}"
        exclusion = before.exclusion(hwnd)
        if exclusion:
            skipped += 1
            if log:
                log.record(label, "排除：" + exclusion)
            continue
        user = ctypes.windll.user32
        handle = wintypes.HWND(hwnd)
        pid = window_pid(hwnd)
        owner = user.GetAncestor(handle, 3) or hwnd
        box = bounds(user, handle)
        if not pid or not box:
            continue
        width, height = box[2]-box[0], box[3]-box[1]
        if log:
            log.record("候选 " + label, f"进程 {pid}，所属窗口 {owner}，尺寸 {width}x{height}")
        # Independent client windows can share a process. Only collapse known
        # launcher surfaces, or windows explicitly owned by a detected root.
        root = owner if owner in detected else hwnd
        root_path = PureWindowsPath(detected[root])
        if root_path.stem.lower() in LAUNCHERS:
            key = ("launcher", window_pid(root) if root != hwnd else pid)
        else:
            key = ("window", root)
        if key[0] == "launcher" and (width < 800 or height < 500):
            continue
        rank = (width * height, hwnd == root, -hwnd)
        groups.setdefault(key, []).append((rank, hwnd, path))
    if isinstance(before, ExistingWindows):
        before.candidates = {}
        for key, candidates in groups.items():
            ordered = sorted(candidates, reverse=True)
            preferred = before.preferred.get(key)
            chosen = next((item for item in ordered if item[1] == preferred), ordered[0])
            _, hwnd, path = chosen
            selected[hwnd] = path
            before.candidates[hwnd] = (key, [(h, p) for _, h, p in ordered])
    if log:
        detail = f"检测到 {len(detected)}，排除 {skipped}，新增 {len(selected)}"
        if len(detected) > skipped + len(selected):
            detail += "，选用窗口 " + ", ".join(map(str, selected))
        log.record("窗口", detail)
    return selected


def wait_login(before, total, stop, messages, launcher=None, log=None):
    ready, clicked = {}, set()
    login_sent = set()
    failures = {}
    cooldown = {}
    locked = {}
    deadline = time.monotonic() + 180
    attempts = {}
    last_ocr = {}
    next_clicked_at = {}
    try:
        engine = create_engine()
        while not stop.is_set() and time.monotonic() < deadline:
            new = launch_windows(before, launcher, log)
            groups = getattr(before, "candidates", {})
            visible = {h: p for h, p in new.items()}
            for _, candidates in groups.values():
                visible.update(candidates)
            ready = {h: p for h, p in ready.items() if visible.get(h) == p}
            reason = "等待游戏打开" if new else "未发现可操作的新窗口，请查看运行日志"
            client_count = sum(1 for h in new if groups.get(h, (("window", h), []))[0][0] == "window" and PureWindowsPath(new[h]).stem.lower() == "mhtab")
            for representative, path in new.items():
                if stop.is_set():
                    return
                key, candidates = groups.get(representative, (("window", representative), [(representative, path)]))
                phase = 1 if key[0] == "launcher" else 2
                if phase == 1 and (key in login_sent or client_count >= total):
                    continue
                if any(h in ready for h, _ in candidates):
                    continue
                if time.monotonic() < cooldown.get(key, 0):
                    continue
                # Keep one surface per instance until actual recognition fails.
                h, p = representative, path
                if key in locked and locked[key] not in dict(candidates):
                    locked.pop(key, None)
                if key in locked:
                    h = locked[key]
                    p = dict(candidates)[h]
                guard = set(clicked)
                if phase == 2 and time.monotonic() - next_clicked_at.get((h, p), 0) >= 2:
                    guard.discard((h, p, "下一步"))
                if key in login_sent or len(login_sent) >= total:
                    guard.add((h, p, "登录"))
                attempts[key] = attempts.get(key, 0) + 1
                if log:
                    log.record(f"实例 {key} 尝试", f"#{attempts[key]} HWND={h} candidates={candidates} phase={phase}")
                now = time.monotonic()
                allow_ocr = now - last_ocr.get(key, -100) >= 5
                result = advance_login(h, p, engine, stop, guard, launcher, before, log, launcher_only=phase == 1, allow_ocr=allow_ocr)
                if allow_ocr:
                    last_ocr[key] = time.monotonic()
                if log:
                    log.record(f"实例 {key} 结果", f"#{attempts[key]} {result}")
                if log:
                    log.record(f"{h} {PureWindowsPath(p).name}", result or "窗口已变化")
                if result and result.startswith("切换登录窗口:"):
                    replacement = int(result.split(":", 1)[1])
                    if replacement in dict(candidates):
                        locked[key] = replacement
                        if isinstance(before, ExistingWindows):
                            before.preferred[key] = replacement
                        failures[key] = 0
                        reason = "切换至实际登录窗口，重新识别"
                    continue
                if result in ("扫码就绪", "登录", "下一步", "扫码登录"):
                    if isinstance(before, ExistingWindows):
                        before.preferred[key] = h
                    failures[key] = 0
                    locked[key] = h
                    if result == "扫码就绪":
                        ready[h] = p
                    else:
                        clicked.add((h, p, result))
                        if result == "下一步":
                            next_clicked_at[(h, p)] = time.monotonic()
                            ready[h] = p
                        if result == "登录":
                            login_sent.add(key)
                        reason = f"已点击「{result}」"
                else:
                    if result and result.startswith("已定位「"):
                        locked[key] = h
                        failures[key] = 0
                        if isinstance(before, ExistingWindows):
                            before.preferred[key] = h
                    elif result == "未识别到启动器登录按钮":
                        failures[key] = failures.get(key, 0) + 1
                        if failures[key] >= 2 and len(candidates) > 1:
                            locked.pop(key, None)
                            index = next(i for i, (candidate, _) in enumerate(candidates) if candidate == h)
                            if isinstance(before, ExistingWindows):
                                before.preferred[key] = candidates[(index + 1) % len(candidates)][0]
                            failures[key] = 0
                    elif result == "下载或更新中，等待登录按钮":
                        failures[key] = 0
                        cooldown[key] = time.monotonic() + .3
                    if result:
                        reason = result
                if len(ready) >= total:
                    break
            if len(ready) == total and not stop.is_set():
                placed = tile(ready) if total > 1 else 1
                suffix = "" if placed == total else "部分窗口未平铺。"
                before.completed = dict(ready)
                messages.put(f"{total} 个窗口已进入扫码加载，请逐个扫码。{suffix}")
                return
            messages.put(f"{reason} · 登录点击 {len(login_sent)}/{total}" if not client_count else f"{reason} · 下一步完成 {len(ready)}/{total}")
            stop.wait(.3)
        if log:
            log.record("超时", f"登录点击={login_sent}, 尝试={attempts}")
        messages.put(f"等待超时，已识别 {len(ready)}/{total} 个扫码页，请手动继续。")
    except Exception:
        logging.exception("Login monitoring failed")
        messages.put("扫码页检测失败，请手动继续登录。")


class GameControls:
    def __init__(self, header, status, button):
        self.header = header
        self.status = status
        self.data = settings()
        self.busy = False
        self.launch_path = None
        self.log = None
        self.launched_windows = {}
        self.buttons = [
            button(header, "启动设置", self.configure, "secondary"),
            button(header, "一键退出游戏", self.quit_games, "danger"),
            button(header, "一键启动", self.launch),
        ]
        for control in self.buttons:
            control.pack(side="right", padx=4)
        self.count = ttk.Combobox(header, width=5, state="readonly",
                                  values=[f"{n} 开" for n in range(1, 7)])
        self.count.current(self.data.get("count", 5) - 1)
        self.count.pack(side="right", padx=4)
        self.count.bind("<<ComboboxSelected>>", self.change_count)
        self.mode = ttk.Combobox(header, width=13, state="readonly", values=["独立窗口多开", "快速多开（Tab）"])
        self.mode.current(1 if self.data.get("mode") == "tab" else 0)
        self.mode.pack(side="right", padx=4)
        self.mode.bind("<<ComboboxSelected>>", self.change_mode)
        self.describe()

    def change_mode(self, event):
        if not self.save(dict(self.data, mode="tab" if self.mode.current() == 1 else "independent")):
            self.mode.current(1 if self.data.get("mode") == "tab" else 0)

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
        data = dict(launcher=path, count=self.data.get("count", 5), mode=self.data.get("mode", "independent"))
        if "launcher" not in self.data and self.data.get("client"):
            data["client"] = self.data["client"]
        return self.save(data)

    def state(self, busy, text):
        self.busy = busy
        self.count.config(state="disabled" if busy else "readonly")
        self.mode.config(state="disabled" if busy else "readonly")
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
            self.launch_path = launcher_target(self.data["launcher"])
            self.log = LaunchLog(SETTINGS.with_name("launch.log"), self.launch_path, self.data["count"])
            user = ctypes.windll.user32
            user.GetAncestor.restype = wintypes.HWND
            self.before = ExistingWindows(user.GetAncestor(wintypes.HWND(self.header.winfo_id()), 2))
        except OSError as exc:
            self.state(False, str(exc))
            return
        self.start_one(0)

    def start_one(self, done):
        path = Path(self.data["launcher"])
        total = 1 if self.data.get("mode") == "tab" else self.data["count"]
        try:
            shell = ctypes.windll.shell32.ShellExecuteW
            shell.restype = ctypes.c_void_p
            result = shell(None, "open", str(path), None, str(path.parent), 1)
            if not result or result <= 32:
                raise OSError("Windows 启动失败，错误码 {}".format(result or 0))
        except OSError as exc:
            self.state(False, "已启动 {} 次，后续启动已停止。{}".format(done, exc))
            return
        if self.log:
            self.log.record("启动请求", f"已发送 {done+1}/{total}")
        self.state(True, f"正在等待第 {done+1}/{total} 个游戏窗口…")
        self.header.after(200, self.wait_for_window, done + 1, 50)

    def wait_for_window(self, sent, remaining):
        try:
            opened = launch_windows(self.before, self.launch_path, self.log)
        except OSError as exc:
            self.state(False, str(exc))
            return
        total = 1 if self.data.get("mode") == "tab" else self.data["count"]
        if len(opened) >= total or sent == total:
            self.header.after(0, self.arrange)
        elif len(opened) >= sent or remaining <= 1:
            self.header.after(150, self.start_one, sent)
        else:
            self.header.after(200, self.wait_for_window, sent, remaining - 1)

    def arrange(self):
        stop, messages = Event(), Queue()
        worker = Thread(target=wait_tabs if self.data.get("mode") == "tab" else wait_login, daemon=True,
                        args=(self.before, self.data["count"], stop, messages, self.launch_path, self.log))
        self.buttons[-1].config(state="normal", text="停止等待", command=stop.set)
        self.header.bind("<Destroy>", lambda event: stop.set())
        self.state_message = "正在识别登录窗口…"
        worker.start()
        self.poll_login(worker, stop, messages)

    def poll_login(self, worker, stop, messages):
        running = worker.is_alive()
        while not messages.empty():
            self.state_message = messages.get_nowait()
        if self.log:
            self.log.record("进度", "已停止" if stop.is_set() else self.state_message)
        if running:
            self.status.config(text="正在停止…" if stop.is_set() else self.state_message)
            self.header.after(200, self.poll_login, worker, stop, messages)
        else:
            for h, path in getattr(self.before, "completed", {}).items():
                if identity(h) == path:
                    self.launched_windows[h] = (path, window_pid(h))
            self.buttons[-1].config(text="一键启动", command=self.launch)
            self.state(False, "已停止等待，请手动登录。" if stop.is_set() else self.state_message)

    def show_launch_log(self):
        path = SETTINGS.with_name("launch.log")
        if not path.is_file():
            messagebox.showinfo("运行日志", "暂无日志，请先使用一键启动或一键退出。", parent=self.header)
            return
        try:
            os.startfile(str(path))
        except (AttributeError, OSError):
            messagebox.showinfo("运行日志", f"请打开 {path}", parent=self.header)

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
                self.state(False, "检测到多个游戏安装路径，请先设置客户端。")
                return
            client = paths.pop()
        candidates = {h: (path, window_pid(h), caption(h)) for h, path in targets.items()
                      if path == client and window_pid(h)}
        selected = self.select_exit_windows(candidates)
        if not selected:
            return
        if not self.data.get("client") and not self.save(dict(self.data, client=client)):
            return
        self.state(True, f"正在退出 {len(selected)} 个窗口，请暂时不要切换窗口。")
        debug = ExitDebug(SETTINGS.parent)
        debug.record("退出选择", f"共 {len(selected)} 个窗口")
        tracked = dict(selected)
        worker = Thread(target=close_clients, args=(selected, client, debug, tracked, candidates), daemon=True)
        worker.start()
        self.header.after(250, self.check_exit, worker, tracked, client, debug)

    def select_exit_windows(self, candidates):
        dialog = tk.Toplevel(self.header)
        dialog.title("选择要退出的游戏窗口")
        dialog.transient(self.header.winfo_toplevel())
        dialog.resizable(True, True)
        ttk.Label(dialog, text="将退出勾选窗口内的全部账号（包括后台 Tab）。列表仅显示当前窗口标题。",
                  wraplength=540).pack(padx=14, pady=(12, 6))
        ttk.Label(dialog, text=EXIT_MENU_REMINDER, wraplength=540,
                  foreground="#a23e32").pack(padx=14, pady=(0, 12))
        frame = ttk.Frame(dialog)
        frame.pack(fill="both", expand=True, padx=12)
        choices = {}
        for h, (path, pid, title) in candidates.items():
            # No automatic selection: HWNDs can be reused after a game closes.
            var = tk.BooleanVar(dialog, False)
            choices[h] = var
            tag = "本次工具箱启动" if self.launched_windows.get(h) == (path, pid) else "其他窗口"
            ttk.Checkbutton(frame, variable=var, text=f"{title}  |  HWND={h}  |  {tag}").pack(anchor="w", pady=3)
        result = {}
        def accept():
            chosen = {h: candidates[h] for h, var in choices.items() if var.get()}
            if chosen and messagebox.askyesno("确认退出", exit_confirmation(len(chosen)), parent=dialog):
                result.update(chosen)
                dialog.destroy()
        bar = ttk.Frame(dialog)
        bar.pack(fill="x", padx=12, pady=12)
        ttk.Button(bar, text="全选", command=lambda: [v.set(True) for v in choices.values()]).pack(side="left")
        ttk.Button(bar, text="全不选", command=lambda: [v.set(False) for v in choices.values()]).pack(side="left")
        ttk.Button(bar, text="取消", command=dialog.destroy).pack(side="right")
        ttk.Button(bar, text="退出所选", command=accept).pack(side="right")
        center_dialog(dialog, self.header)
        dialog.grab_set()
        dialog.wait_window()
        return result

    def check_exit(self, worker, selected, client, debug, deadline=None, hidden=frozenset()):
        if worker.is_alive():
            self.header.after(250, self.check_exit, worker, selected, client, debug)
            return
        user = ctypes.windll.user32
        if deadline is None:
            deadline = time.monotonic() + 5
        remaining, now_hidden, reasons = _exit_status(user, selected, client, debug, hidden)
        if remaining and time.monotonic() < deadline:
            self.header.after(250, self.check_exit, worker, selected, client, debug, deadline, now_hidden)
            return
        closed = len(selected) - len(remaining)
        for hwnd, reason in reasons.items():
            debug.record("退出最终验证", f"HWND={hwnd}, closed={hwnd not in remaining}, {reason}")
        debug.record("退出结束", f"已关闭 {closed}/{len(selected)}；详情：{debug.folder}")
        self.state(False, f"已关闭 {closed}/{len(selected)} 个游戏窗口。" +
                   ("请查看运行日志中的退出原因，或手动确认剩余窗口。" if closed < len(selected) else ""))


def _exit_status(user, selected, client, debug, hidden):
    try:
        visible_games = windows()
    except OSError as exc:
        if debug:
            debug.record("退出验证", f"枚举失败，保留未确认窗口：{exc}")
        visible_games = None
    remaining = set()
    now_hidden = set()
    reasons = {}
    for hwnd, (_, pid, _) in selected.items():
        handle = wintypes.HWND(hwnd)
        if not user.IsWindow(handle):
            reasons[hwnd] = "句柄已销毁"
            continue
        current_pid = window_pid(hwnd)
        path = visible_games.get(hwnd) if visible_games is not None else None
        if (current_pid and current_pid != pid) or (path and path != client):
            reasons[hwnd] = "原窗口身份已变化"
            continue
        # A shared mhtab process may keep hidden HWNDs alive. Require
        # two consecutive samples, never just a missing title or path.
        if visible_games is not None and not path and not user.IsWindowVisible(handle):
            now_hidden.add(hwnd)
            if hwnd in hidden:
                reasons[hwnd] = "连续两次不可见且不在游戏窗口列表"
                continue
        remaining.add(hwnd)
        reasons[hwnd] = f"仍可见或未确认，PID={current_pid}, 游戏列表匹配={path == client}"
    return remaining, now_hidden, reasons


def _wait_between_windows(user, hwnd, target, client, debug, log):
    """Let Windows finish assigning focus before activating the next game."""
    deadline = time.monotonic() + 5
    hidden = set()
    previous = None
    while time.monotonic() < deadline:
        remaining, hidden, reasons = _exit_status(user, {hwnd: target}, client, debug, hidden)
        foreground = user.GetForegroundWindow() if not remaining else None
        if foreground and foreground != hwnd and foreground == previous:
            log("窗口切换", f"{reasons[hwnd]}，前台已稳定={foreground}")
            return
        previous = foreground
        time.sleep(.25)
    log("窗口切换", "等待前一窗口关闭及焦点稳定超时，下一窗口仍须重新校验")


def _exit_strip(image, log=None):
    """Reject incomplete or irregular tab rows before acting on a close icon."""
    plus, tabs = tab_controls(image)
    if log:
        log("Tab 原始识别", f"plus={plus}, tabs={tabs}, count={len(tabs)}")
    if not plus or not 1 <= len(tabs) <= 6:
        return None
    # Captures start at the HWND's left edge. A missing leading close
    # icon must not turn a multi-tab window into a single WM_CLOSE target.
    if not 60 <= tabs[0][0] <= 285 or not 12 <= plus[0] - tabs[-1][0] <= 36:
        return None
    gaps = [right[0] - left[0] for left, right in zip(tabs, tabs[1:])]
    if gaps and (min(gaps) < 60 or max(gaps) > 275 or max(gaps) - min(gaps) > 6
                 or abs(tabs[0][0] - gaps[0]) > 32):
        return None
    return plus, tabs


class _ExitInterrupted(Exception):
    """The selected window is no longer safe to interact with."""


def _close_window(user, hwnd, client, pid, title, debug, log):
    from PIL import ImageGrab

    handle = wintypes.HWND(hwnd)

    def same_window():
        return window_pid(hwnd) == pid and identity(hwnd) == client

    def guarded(target):
        if target == hwnd and same_window() and caption(hwnd) == title:
            return client

    if guarded(hwnd) != client:
        log("跳过", "窗口身份已变化")
        return
    if user.IsIconic(handle):
        user.ShowWindowAsync(handle, 9)
    # Windows can briefly report no foreground window while the previous
    # client disappears. Retry only that transition, never a user switch.
    for attempt in range(4):
        if attempt:
            time.sleep(.25)
            foreground = user.GetForegroundWindow()
            if foreground == hwnd:
                break
            if foreground or guarded(hwnd) != client:
                log("跳过", f"重试前焦点或身份变化，前台={foreground}")
                return
        user.BringWindowToTop(handle)
        user.SetForegroundWindow(handle)
        time.sleep(.35)
        foreground = user.GetForegroundWindow()
        log("前置", f"第 {attempt+1} 次激活，前台={foreground}, 目标={hwnd}")
        if foreground == hwnd:
            break
        if foreground:
            log("跳过", "其他窗口已取得焦点")
            return
    else:
        log("跳过", "重试 3 次仍无前台窗口")
        return
    if guarded(hwnd) != client:
        log("跳过", "激活后窗口身份变化")
        return
    box = bounds(user, handle)

    def ready():
        return (box and user.GetForegroundWindow() == hwnd and
                bounds(user, handle) == box and same_window())

    def strip(initial=False):
        if not ready():
            raise _ExitInterrupted("窗口身份、焦点或位置变化")
        left, top, right, bottom = box
        image = ImageGrab.grab(bbox=(left, top, right, min(bottom, top+85)), all_screens=True)
        row = _exit_strip(image, log if initial else None)
        if initial and not row and debug:
            debug.snapshot(hwnd, "unrecognized_tabs", image)
        return row

    def wait_for_one_less(previous_tabs):
        previous = len(previous_tabs)
        deadline = time.monotonic() + 5
        last = None
        while user.IsWindow(handle) and time.monotonic() < deadline:
            current = strip()
            if current:
                count = len(current[1])
                if count not in (previous, previous-1):
                    break
                if count == previous-1:
                    # Remaining labels can reflow after a close; require a stable complete row.
                    state = current, caption(hwnd)
                    if state == last:
                        return state
                    last = state
                else:
                    last = None
            else:
                last = None
            time.sleep(.2)
        return None

    row = strip(initial=True)
    if not row:
        log("跳过", "无法确认完整的 Tab 栏（支持 1 至 6 个）")
        return
    if len(row[1]) != 1:
        log("跳过", "仅允许退出已确认的单 Tab 窗口")
        return
    while row:
        plus, tabs = row
        count = len(tabs)
        log("Tab 校验", f"plus={plus}, tabs={tabs}, count={count}")
        if debug:
            debug.snapshot(hwnd, f"before_close_{count}", ImageGrab.grab(bbox=box, all_screens=True))
        if strip() != row or guarded(hwnd) != client or not ready():
            log("停止", "关闭前窗口或 Tab 栏变化")
            return
        if count == 1:
            sent = user.PostMessageW(handle, 0x0010, 0, 0)
            log("关闭请求", f"WM_CLOSE 返回={sent}")
        else:
            sent = click_button(user, hwnd, client, guarded, box, tabs[-1],
                                diagnostic=lambda reason: log("拒绝点击", reason))
            log("关闭请求", f"最右侧 Tab={tabs[-1]}, 已点击={sent}")
        if not sent:
            return
        time.sleep(.4)
        if not user.IsWindow(handle):
            return True
        # The exit menu can obscure the strip or change the hovered X.
        # Verify the menu first. Only count tabs after handling the prompt.
        if not ready():
            log("停止", "关闭请求后窗口身份、位置或前台变化")
            return
        if count > 1:
            # Closing a background tab can activate it and change the title.
            title = caption(hwnd)
        if guarded(hwnd) != client or not ready():
            log("停止", "退出菜单识别前窗口校验失败")
            return
        log("退出菜单", f"关闭前 Tab 数={count}，识别左下角退出游戏按钮")
        result = confirm(hwnd, client, guarded, None, debug=debug)
        log("确认结果", f"confirm={result!r}, 剩余数以 Tab 栏复核为准")
        if count == 1:
            return True
        # A successful close may change the title while confirm is still checking.
        # Never repeat a close request based on the dialog result alone.
        next_state = wait_for_one_less(tabs)
        if not next_state:
            log("停止", "窗口已关闭或未确认 Tab 数量稳定减少一个")
            return
        row, title = next_state
        log("Tab 退出", f"{count} → {count-1}")
        time.sleep(.5)
        if not same_window() or user.GetForegroundWindow() != hwnd:
            log("停止", "下一 Tab 刷新后身份或焦点变化")
            return
        box = bounds(user, handle)
        title = caption(hwnd)
        row = strip(initial=True)
        if not row or len(row[1]) != count-1:
            log("停止", "刷新后 Tab 数量不匹配")
            return
        log("重新识别", f"box={box}, tabs={row[1]}")


class _ExitRetryable(_ExitInterrupted):
    """A pre-action obstacle may clear after other selected windows close."""


def _expand_exit_menu(user, hwnd, target, box, image, log):
    """Click the unique down-chevron only after the full Tab strip was absent."""
    point = collapsed_menu_button(image)
    if point is None:
        return False
    path, pid, _ = target
    def guarded(h):
        return path if window_pid(h) == pid and identity(h) == path else None
    log("展开 Menu", f"检测到标题栏向下箭头，local={point}, box={box}")
    if not click_button(user, hwnd, path, guarded, box, point,
                        diagnostic=lambda reason: log("拒绝展开 Menu", reason)):
        raise _ExitInterrupted("Menu 展开按钮点击校验未通过")
    return True


def _exit_drop_safe(area, point, obstacles):
    x, y = point
    l, t, r, b = area
    return (l+10 < x < r-10 and t+10 < y < b-10 and
            not any(a-12 <= x < c+12 and d-12 <= y < e+12
                    for a, d, c, e in obstacles))


def _exit_drop_point(area, box, source, obstacles):
    """Find a gap without dropping on any game window, even an unselected one."""
    sx, sy = source
    preferred = [(box[2]+70, sy+100), (box[0]-70, sy+100),
                 (sx, box[3]+70), (sx, box[1]-70)]
    for point in preferred:
        if _exit_drop_safe(area, point, obstacles):
            return point
    l, t, r, b = area
    # The expanded obstacle edges partition the desktop into cells. A midpoint
    # in each cell is enough to find even a gap missed by all four old points.
    def midpoints(lo, hi, edges):
        edges = sorted({lo, hi} | {v for v in edges if lo < v < hi})
        return [(a+b)//2 for a,b in zip(edges, edges[1:]) if b-a >= 2]
    xs = midpoints(l+11, r-10, (x for a,_,c,_ in obstacles for x in (a-12,c+12)))
    ys = midpoints(t+11, b-10, (y for _,d,_,e in obstacles for y in (d-12,e+12)))
    points = ((x,y) for x in xs for y in ys)
    return min((p for p in points if _exit_drop_safe(area, p, obstacles)),
               key=lambda p: (p[0]-sx)**2+(p[1]-sy)**2, default=None)


class _ExitWorkspace:
    """Only temporarily minimize known, unselected games if no gap exists."""
    def __init__(self, user, selected, candidates, client, log):
        self.user, self.log = user, log
        self.protected = {h: target for h,target in (candidates or {}).items()
                          if h not in selected and target[0] == client}
        self.minimized = {}

    def matches(self, hwnd, target):
        return window_pid(hwnd) == target[1] and identity(hwnd) == target[0]

    def make_room(self):
        for h, target in self.protected.items():
            handle = wintypes.HWND(h)
            if (h in self.minimized or not self.matches(h, target) or
                    self.user.IsIconic(handle) or caption(h) != target[2]):
                continue
            maximized = bool(self.user.IsZoomed(handle))
            if self.user.ShowWindowAsync(handle, 7):  # SW_SHOWMINNOACTIVE
                self.minimized[h] = target, maximized
                self.log("退出腾挪", f"临时最小化未勾选窗口 HWND={h}")
                # Minimize at most one additional window, then look for a gap
                # again. Do not disturb more unselected games than necessary.
                for _ in range(10):
                    if self.user.IsIconic(handle):
                        break
                    time.sleep(.1)
                return True
        return False

    def restore(self):
        for h, (target, maximized) in self.minimized.items():
            try:
                handle = wintypes.HWND(h)
                if self.matches(h, target) and self.user.IsIconic(handle):
                    ok = self.user.ShowWindowAsync(handle, 3 if maximized else 9)
                    self.log("退出腾挪", f"恢复未勾选窗口 HWND={h}, 请求成功={bool(ok)}")
            except Exception as exc:
                self.log("退出腾挪", f"恢复 HWND={h} 失败：{exc}")


def _split_exit_window(user, hwnd, target, tracked, log, debug=None, workspace=None):
    """Detach only from an explicitly authorized source; fail closed on ambiguity."""
    from PIL import ImageGrab
    path, pid, _ = target
    handle = wintypes.HWND(hwnd)
    def valid(h):
        return window_pid(h) == pid and identity(h) == path
    def activate(h):
        if not valid(h): raise _ExitInterrupted("拆分身份变化")
        if user.IsIconic(wintypes.HWND(h)): user.ShowWindowAsync(wintypes.HWND(h), 9)
        user.BringWindowToTop(wintypes.HWND(h)); user.SetForegroundWindow(wintypes.HWND(h))
        time.sleep(.35)
        if not valid(h) or user.GetForegroundWindow() != h:
            raise _ExitInterrupted("拆分前台校验失败")
    def read(h, initial=False):
        if not valid(h) or user.GetForegroundWindow() != h:
            raise _ExitInterrupted("拆分窗口身份或前台变化")
        box = bounds(user, wintypes.HWND(h))
        if not box: raise _ExitInterrupted("无法获取拆分窗口位置")
        l,t,r,b = box
        image = ImageGrab.grab(bbox=(l,t,r,min(b,t+85)), all_screens=True)
        row = _exit_strip(image, log if initial else None)
        if not row:
            if debug:
                debug.snapshot(h, "split_unrecognized_tabs", image)
            # Only the initial read is safe to retry. A failed post-drag
            # verification must not authorize further unverified detachments.
            error = _ExitRetryable if initial else _ExitInterrupted
            raise error("无法确认完整 Tab 栏")
        return box,row
    def all_handles():
        found = {}
        @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
        def visit(h, _):
            found[h] = bool(user.IsWindowVisible(wintypes.HWND(h))); return True
        if not user.EnumWindows(visit, 0): raise ctypes.WinError()
        return found
    def children(h):
        found = set()
        @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
        def visit(child, _):
            found.add(child); return True
        user.EnumChildWindows(wintypes.HWND(h), visit, 0)
        return found
    def clients():
        found = set()
        for h in windows():
            rect = bounds(user, wintypes.HWND(h))
            if (not user.IsIconic(wintypes.HWND(h)) and rect and
                    rect[2]-rect[0]>=600 and rect[3]-rect[1]>=450):
                found.add(h)
        return found
    def obstacles():
        rectangles = []
        for h in windows():
            if user.IsIconic(wintypes.HWND(h)):
                continue
            rect = bounds(user, wintypes.HWND(h))
            if not rect:
                raise _ExitRetryable("无法获取游戏窗口位置，暂不拆分")
            rectangles.append(rect)
        return rectangles

    activate(hwnd)
    try:
        box,row = read(hwnd, initial=True)
    except _ExitRetryable:
        # A collapsed Menu hides every tab X. Expand it once, then require a
        # fresh complete strip before any drag or close is authorized.
        if not valid(hwnd) or user.GetForegroundWindow() != hwnd:
            raise _ExitInterrupted("展开 Menu 前窗口身份或前台变化")
        box = bounds(user, wintypes.HWND(hwnd))
        if not box:
            raise _ExitInterrupted("无法获取 Menu 所在窗口位置")
        l,t,r,b = box
        image = ImageGrab.grab(bbox=(l,t,r,min(b,t+85)), all_screens=True)
        if not _expand_exit_menu(user, hwnd, target, box, image, log):
            raise
        deadline = time.monotonic() + 2.5
        while True:
            time.sleep(.25)
            try:
                box,row = read(hwnd, initial=True)
                break
            except _ExitRetryable as exc:
                if time.monotonic() >= deadline:
                    raise _ExitInterrupted("已点击 Menu 展开按钮，但仍无法确认完整 Tab 栏") from exc
        log("展开 Menu", f"确认 Menu 已展开，Tabs={len(row[1])}")
    while len(row[1]) > 1:
        n = len(row[1]); closes = row[1]
        x,y = closes[-1]; sx,sy = box[0]+(closes[-2][0]+10+x)//2,box[1]+y
        area = wintypes.RECT()
        if not user.SystemParametersInfoW(48,0,ctypes.byref(area),0):
            raise _ExitInterrupted("无法获取桌面工作区")
        workarea = (area.left, area.top, area.right, area.bottom)
        rectangles = obstacles() + [box]
        dest = _exit_drop_point(workarea, box, (sx,sy), rectangles)
        while not dest and workspace and workspace.make_room():
            if read(hwnd) != (box,row):
                raise _ExitInterrupted("腾挪后源窗口状态变化")
            rectangles = obstacles() + [box]
            dest = _exit_drop_point(workarea, box, (sx,sy), rectangles)
        if not dest:
            log("拆分空间", f"工作区={workarea}, 源={box}, 占用={rectangles}")
            raise _ExitRetryable("无安全拖出空间，稍后重试")
        old = clients(); old_handles = all_handles(); old_children = children(hwnd)
        log("拆分基线", f"源={hwnd}, 独立窗口={sorted(old)}, 子窗口数={len(old_children)}")
        if read(hwnd) != (box,row) or clients() != old:
            raise _ExitInterrupted("拖动前状态变化")
        if not _exit_drop_safe(workarea, dest, obstacles() + [box]):
            raise _ExitRetryable("拖出位置已被占用，稍后重试")
        child = user.WindowFromPoint(wintypes.POINT(sx,sy))
        if not child or user.GetAncestor(wintypes.HWND(child),2)!=hwnd or user.GetAsyncKeyState(1)&0x8000:
            raise _ExitInterrupted("拖动命中校验失败")
        if not user.SetCursorPos(sx,sy): raise _ExitInterrupted("鼠标定位失败")
        time.sleep(.1)
        actual=wintypes.POINT()
        if not user.GetCursorPos(ctypes.byref(actual)) or max(abs(actual.x-sx),abs(actual.y-sy))>2 or read(hwnd)!=(box,row) or user.GetAsyncKeyState(1)&0x8000:
            raise _ExitInterrupted("拖动前鼠标或窗口变化")
        if not _exit_drop_safe(workarea, dest, obstacles() + [box]):
            raise _ExitRetryable("拖出位置已被占用，稍后重试")
        log("开始拖动",f"HWND={hwnd}, 起点={(sx,sy)}, 终点={dest}, Tabs={n}")
        user.mouse_event(2,0,0,0,0)
        try:
            time.sleep(.2)
            for j in range(1,21):
                if not valid(hwnd): raise _ExitInterrupted("拖动中源窗口身份变化")
                if not user.SetCursorPos(round(sx+(dest[0]-sx)*j/20),round(sy+(dest[1]-sy)*j/20)):
                    raise _ExitInterrupted("拖动鼠标失败")
                time.sleep(.04)
            time.sleep(.3)
        finally: user.mouse_event(4,0,0,0,0)
        deadline=time.monotonic()+8; stable=None; since=0; last=None
        while time.monotonic()<deadline:
            current=clients(); added=current-old
            detail=(tuple(sorted(current)), user.GetForegroundWindow())
            if detail!=last:
                log("拆分扫描", f"窗口={detail[0]}, 新增={sorted(added)}, 前台={detail[1]}")
                last=detail
            if old.issubset(current) and len(added)==1:
                new=next(iter(added))
                migrated=(old_children & children(new))-children(hwnd)
                # A hidden HWND can be reused by the game when detaching a tab.
                # Require actual child migration for reused handles; never adopt
                # an already visible or previously tracked unrelated window.
                provenance=(new not in old_handles or
                            (not old_handles[new] and bool(migrated)))
                if (new not in tracked and (not workspace or new not in workspace.protected)
                        and valid(new) and provenance):
                    if stable!=new: stable=new; since=time.monotonic()
                    elif time.monotonic()-since>=.35: break
                else:
                    if stable!=('reject',new):
                        log("拆分候选拒绝", f"HWND={new}, 原可见={old_handles.get(new)}, 子窗口迁移={sorted(migrated)}, 身份={valid(new)}")
                    stable=('reject',new)
            else: stable=None
            time.sleep(.15)
        else: raise _ExitInterrupted("拆分新增窗口未确认，不加入白名单")
        activate(new); _,new_row=read(new)
        activate(hwnd); box,row=read(hwnd)
        if len(new_row[1])!=1 or len(row[1])!=n-1 or clients()!=old|{new} or not valid(new):
            raise _ExitInterrupted("拆分关系未确认，不加入白名单")
        time.sleep(.2)
        if read(hwnd)!=(box,row) or clients()!=old|{new} or not valid(new):
            raise _ExitInterrupted("拆分状态不稳定")
        tracked[new]=(path,pid,caption(new))
        log("拆分确认",f"源={hwnd}, 新增={new}, 剩余 Tabs={n-1}，加入退出白名单")


def close_clients(selected, client, debug=None, tracked=None, candidates=None):
    import traceback
    user=ctypes.windll.user32
    user.GetForegroundWindow.restype=user.WindowFromPoint.restype=wintypes.HWND
    user.GetAncestor.restype=wintypes.HWND
    original=dict(selected)
    if tracked is None: tracked=dict(original)
    def report(key,detail):
        if debug: debug.record(key,detail)
    report("退出白名单",repr(original))
    workspace = _ExitWorkspace(user, original, candidates, client, report)
    blocked=set()
    pending=dict(original)
    idle=0
    try:
        for round_no in range(1,7):
            report("退出轮次",f"{round_no}/6, 剩余目标={list(pending)}")
            ready=[]
            known=set(tracked)
            closed=0
            for hwnd,target in list(pending.items()):
                path,pid,_=target
                def log(k,d): report(f"退出 {hwnd} {k}",d)
                try:
                    if path!=client or window_pid(hwnd)!=pid or identity(hwnd)!=path:
                        raise _ExitInterrupted("窗口身份或路径变化")
                    _split_exit_window(user,hwnd,target,tracked,log,debug,workspace)
                    ready.append(hwnd)
                except _ExitRetryable as exc:
                    log("拆分延期",str(exc))
                except Exception as exc:
                    blocked.add(hwnd)
                    pending.pop(hwnd,None)
                    log("拆分停止",str(exc))
            # Only positively verified detachments enter the authorized list.
            # Newly detached windows are already verified as single-tab; the
            # close routine independently checks that again before WM_CLOSE.
            for hwnd in tracked:
                if hwnd not in known:
                    pending[hwnd]=tracked[hwnd]
                    ready.append(hwnd)
            for hwnd in ready:
                target=pending[hwnd]
                path,pid,_=target
                def log(k,d): report(f"退出 {hwnd} {k}",d)
                try:
                    if path==client and window_pid(hwnd)==pid and identity(hwnd)==path:
                        _close_window(user,hwnd,client,pid,caption(hwnd),debug,log)
                except Exception:
                    log("异常",traceback.format_exc().strip())
                hidden=set()
                deadline=time.monotonic()+2
                while True:
                    remaining,hidden,reasons=_exit_status(user,{hwnd:target},client,debug,hidden)
                    if not remaining:
                        pending.pop(hwnd,None); closed+=1; log("退出进展",reasons[hwnd]); break
                    if time.monotonic()>=deadline: break
                    time.sleep(.25)
            if not pending: break
            idle = 0 if closed or set(tracked)-known else idle+1
            if idle>=2:
                report("退出重试结束","连续两轮无已验证进展"); break
            time.sleep(.8)
    finally:
        workspace.restore()
        report("退出任务结束",f"未确认目标={list(pending)}, 拆分停止={list(blocked)}")


def layout(area, count):
    left, top, right, bottom = area
    cols = 3 if count in (5, 6) else min(2, count)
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

_TAB_PLUS = 'iVBORw0KGgoAAAANSUhEUgAAABAAAAARCAIAAABbzbuTAAABCGlDQ1BJQ0MgUHJvZmlsZQAAeJxjYGA8wQAELAYMDLl5JUVB7k4KEZFRCuwPGBiBEAwSk4sLGHADoKpv1yBqL+viUYcLcKakFicD6Q9ArFIEtBxopAiQLZIOYWuA2EkQtg2IXV5SUAJkB4DYRSFBzkB2CpCtkY7ETkJiJxcUgdT3ANk2uTmlyQh3M/Ck5oUGA2kOIJZhKGYIYnBncAL5H6IkfxEDg8VXBgbmCQixpJkMDNtbGRgkbiHEVBYwMPC3MDBsO48QQ4RJQWJRIliIBYiZ0tIYGD4tZ2DgjWRgEL7AwMAVDQsIHG5TALvNnSEfCNMZchhSgSKeDHkMyQx6QJYRgwGDIYMZAKbWPz9HbOBQAAACHElEQVR4nC3NXW5cRRRF4b1P1b2325iObCISfhQQzIWHdAhMhnEwkUhRLARiJgieSbBMhGN3291VdfbmIVnvSx9/+vkXSZkHjS5bSttpm/gQVSSSdVmVuq6FlBI5vv3mq88efRoRYBExLJK2w3o/vrm8+uPPvyqA7P3rJ0/OTk/DGq1d3+zmZT2suswFlsZ77MsvHu8Ph0ryeDw+fHhe6H5sXWNZlp59WubWj0NmfED2u/3njx9VMlIC0PrBTkmxrMj49fffeh8/Pn9GK0DbckaptUREiZjKsUnKukzH3lzj5n5XyP393URWq05V6JVzFeHw7f62UG30DDRnqHY1s0ShM2X1Q0+GOVWGg5xW091+j4IXL18MmiV6HwN49erlcXf7YL16+nRrVGlUy3JKvWdGBIDKiBJO1IiAVsuklG3DACqCCKYUEKQfvt/et+M0lYuLCw98t90WIQwlmvtKCtaIUpCioT6cmhHo4+7drfsoAgARw5lCmrVlzzHcB49imqm5FBub5SMI4RAhwggxhKhB1mlSQoLSpQQcEp5tnwPIBIIuRYhkmBEMnqzXb/+7XlYnm7NPZPZ0T6eLGQNsjj7YkmVaLt9eVwAx1TdX/6a52WxQ53meqQGAZAFEmFEQ17v71/9cVgBCnJyd3/R29frv1hoZoMIgSQOAGSyV0/rjB+eVFoAyzWEvJ6e1FADSABAkgDCEGIKAUub/ASeFcSL4Hl2bAAAAAElFTkSuQmCC'
_TAB_CLOSE = 'iVBORw0KGgoAAAANSUhEUgAAAAsAAAALCAIAAAAmzuBxAAABCGlDQ1BJQ0MgUHJvZmlsZQAAeJxjYGA8wQAELAYMDLl5JUVB7k4KEZFRCuwPGBiBEAwSk4sLGHADoKpv1yBqL+viUYcLcKakFicD6Q9ArFIEtBxopAiQLZIOYWuA2EkQtg2IXV5SUAJkB4DYRSFBzkB2CpCtkY7ETkJiJxcUgdT3ANk2uTmlyQh3M/Ck5oUGA2kOIJZhKGYIYnBncAL5H6IkfxEDg8VXBgbmCQixpJkMDNtbGRgkbiHEVBYwMPC3MDBsO48QQ4RJQWJRIliIBYiZ0tIYGD4tZ2DgjWRgEL7AwMAVDQsIHG5TALvNnSEfCNMZchhSgSKeDHkMyQx6QJYRgwGDIYMZAKbWPz9HbOBQAAAA8ElEQVR4nG3QyW0CQRBG4arqBaeH5REHJBBbTgiNzJWkiIDzQNO1/D5Y2D74i+Dp8e12Y2YAxEEvzExE4ZHTW+69E5GIiJAkIaLeO4CcsrkhkqjqNE3L5XL+Pr9P98f9oV2Hj2EYhvB4tEnc3d0jIjwWi4W57fd7SaKqACgJX69XACKy2awj4vl8zmazXPL582xmTiwAmLnWOo7jd5CHj+Po4UTkZgIAQGttt9uZGTOXXLabbZJERLVWKaW4++FwUNVa6+VyKaWo6Wq1UtMAxN1FpLXGwqfTydyOxyMC5pZTTvIqZea/x35xkp+D/wLwBQYApv7ci9nFAAAAAElFTkSuQmCC'


_TAB_MENU = 'iVBORw0KGgoAAAANSUhEUgAAAEoAAAAUCAAAAAAPP/QqAAAAjklEQVQ4Ea3BQU5CUQBFsZ79L/r6AFGckBh+m8vkMrlMfi2fyI+RD+RpjvzP5JjI3RCTfxkxIjcjx8jDcre8Mxohd5Nj8jByjLwzR448TEyeRoy8N3KTh5Hl12jkvTly5G7u8mKOvDcaITcjI69GXsy3PI0YkWOEyR/Lq/mWp8kxkZvlc7lMLpPL5DK5zBdGMy8Vf1EikQAAAABJRU5ErkJggg=='


def tab_controls(image):
    import cv2, numpy as np, base64
    # Native tab strip has fixed pixel height; try common DPI scales.
    pixels = cv2.cvtColor(np.asarray(image.convert('RGB'))[:min(85,image.height)], cv2.COLOR_RGB2GRAY)
    def hits(encoded, threshold):
        template = cv2.imdecode(np.frombuffer(base64.b64decode(encoded), np.uint8), 0)
        result = []
        for scale in (1., .85, 1.15, 1.25, 1.5):
            t = cv2.resize(template, None, fx=scale, fy=scale)
            if t.shape[0] > pixels.shape[0] or t.shape[1] > pixels.shape[1]:
                continue
            scores = cv2.matchTemplate(pixels, t, cv2.TM_CCOEFF_NORMED)
            for _ in range(10):
                _, score, _, (x,y) = cv2.minMaxLoc(scores)
                if score < threshold:
                    break
                cx, cy = x+t.shape[1]//2, y+t.shape[0]//2
                result.append((score,cx,cy))
                scores[max(0,y-8):y+9,max(0,x-10):x+11] = -1
        return sorted(result, reverse=True)
    plus = next(((x,y) for _,x,y in hits(_TAB_PLUS,.82) if y >= 25), None)
    closes = []
    if plus:
        for _,x,y in hits(_TAB_CLOSE,.78):
            if x < plus[0]-8 and abs(y-plus[1]) <= 5 and all(abs(x-a)>15 for a,b in closes):
                closes.append((x,y))
    return plus, sorted(closes)


def collapsed_menu_button(image):
    """Find the down-chevron that expands a collapsed multi-tab titlebar."""
    import cv2, numpy as np, base64
    pixels = cv2.cvtColor(np.asarray(image.convert('RGB'))[:min(85,image.height)], cv2.COLOR_RGB2GRAY)
    dark = (pixels < 80).astype(np.uint8) * 255
    template = cv2.imdecode(np.frombuffer(base64.b64decode(_TAB_MENU), np.uint8), 0)
    best = None
    for scale in (1., .85, 1.15, 1.25, 1.5):
        t = cv2.resize(template, None, fx=scale, fy=scale, interpolation=cv2.INTER_NEAREST)
        if t.shape[0] > dark.shape[0] or t.shape[1] > dark.shape[1]:
            continue
        scores = cv2.matchTemplate(dark, t, cv2.TM_CCOEFF_NORMED)
        _, score, _, (x,y) = cv2.minMaxLoc(scores)
        right_gap, top_gap = dark.shape[1] - (x + t.shape[1]), y
        if (score >= .90 and right_gap <= max(12, round(12*scale)) and
                top_gap <= max(12, round(12*scale)) and
                (best is None or score > best[0])):
            # The down-chevron sits inside the matched pin/menu/minimize/close cluster.
            arrow_x = x + int(28.5 * t.shape[1] / template.shape[1] + .5)
            arrow_y = y + int(10.5 * t.shape[0] / template.shape[0] + .5)
            best = (score, arrow_x, arrow_y)
    return best[1:] if best else None


class _TabClickRejected(RuntimeError):
    """No mouse button event was sent."""


def _tab_click(user, hwnd, path, identify, box, point, action, log):
    # Keep file I/O out of the interval between validation and mouse down.
    events, failures = [], []
    try:
        sent = click_button(user, hwnd, path, identify, box, point,
                            diagnostic=failures.append, audit=events.append,
                            cursor_tolerance=(8, 6) if action.startswith("下一步 ") else (2, 2))
    finally:
        if log:
            context = f"{action}, HWND={hwnd}, box={box}, point={point}"
            log.record("Tab 点击校验", " | ".join([context] + events))
    if not sent:
        reason = failures[-1] if failures else "点击安全校验失败"
        raise _TabClickRejected(f"{action}：{reason}")


def _stable_tab_next(sample, click, stop, check, action, log):
    """Wait for two consistent samples. Only retry a click that was not sent."""
    previous = None
    rejected = 0
    target = None
    while True:
        check()
        current = sample()
        check()
        if current:
            hwnd, path, box, point = current
            if target is not None and target != (hwnd, path):
                raise RuntimeError(f"{action}：重试时目标窗口已变化")
            if previous and current[:3] == previous[:3] and all(
                    abs(a-b) <= 2 for a, b in zip(point, previous[3])):
                try:
                    click(hwnd, path, box, point, f"{action} 校验 {rejected+1}/3")
                    return
                except _TabClickRejected as exc:
                    rejected += 1
                    if rejected >= 3:
                        raise
                    target = (hwnd, path)
                    current = None
                    if log:
                        log.record("Tab 重新识别", f"{exc}，重新截图后再校验")
            elif previous and log:
                log.record("Tab 等待稳定", f"{action}, HWND={hwnd}, box={box}, point={point}")
        previous = current
        stop.wait(.25)


def wait_tabs(before, total, stop, messages, launcher=None, log=None):
    from PIL import ImageGrab
    from .game_login import template_step, qr_ready
    user = ctypes.windll.user32
    user.GetForegroundWindow.restype = user.GetAncestor.restype = user.WindowFromPoint.restype = wintypes.HWND
    deadline = time.monotonic()+180
    def check():
        if stop.is_set() or time.monotonic() >= deadline:
            raise RuntimeError('已停止或等待超时')
    def clients():
        found = {}
        for h,p in launch_windows(before,launcher,log).items():
            if PureWindowsPath(p).stem.lower() != 'mhtab' or not TITLE.fullmatch(caption(h).strip()):
                continue
            box = bounds(user,wintypes.HWND(h))
            if not box or box[2]-box[0]<600 or box[3]-box[1]<450:
                if log: log.record('忽略临时窗口',f'HWND={h}, box={box}')
                continue
            found[h]=p
        return found
    def capture(h,p):
        check()
        handle=wintypes.HWND(h)
        if identity(h,True,launcher)!=p or h in before:
            raise RuntimeError('窗口身份变化')
        for attempt in range(12):
            if user.GetForegroundWindow()==h: break
            user.BringWindowToTop(handle); user.SetForegroundWindow(handle)
            stop.wait(.15); check()
        box=bounds(user,handle)
        if not box or user.GetForegroundWindow()!=h:
            if log: log.record('前置失败',f'目标={h}, 当前={user.GetForegroundWindow()}, 候选={clients()}')
            raise RuntimeError('无法前置游戏窗口')
        return box,ImageGrab.grab(bbox=box,all_screens=True)
    def click(h, p, box, point, action):
        check()
        def identify(target):
            return identity(target, True, launcher) if target not in before else None
        _tab_click(user, h, p, identify, box, point, action, log)
    def wait_for(fn):
        while True:
            check(); result=fn()
            if result: return result
            stop.wait(.3)
    try:
        engine=create_engine(); sent=set()
        def first():
            found=clients()
            if found: return next(iter(found.items()))
            for h,p in launch_windows(before,launcher,log).items():
                key,candidates=before.candidates.get(h, (('window',h),[(h,p)]))
                if key[0]!='launcher' or key in sent or window_pid(h) in sent: continue
                result=advance_login(h,p,engine,stop,set(),launcher,before,log,launcher_only=True,allow_ocr=False)
                if result=='登录':
                    sent.add(key); sent.add(window_pid(h))
                    if log: log.record('启动器登录完成',f'PID={window_pid(h)}, HWND={h}')
                    break
                elif result and result.startswith('切换登录窗口:'): before.preferred[key]=int(result.split(':')[1])
            return None
        h,p=wait_for(first)
        messages.put('等待首个下一步页面')
        wait_for(lambda: template_step(capture(h,p)[1],False))
        def refresh():
            nonlocal h,p
            found=clients()
            fg=user.GetForegroundWindow()
            if fg in found and len(found)==1:
                h,p=fg,found[fg]
            elif h not in found and len(found)==1:
                h,p=next(iter(found.items()))
            if log: log.record('Tab HWND',f'目标={h}, 前台={fg}')
        def strip():
            refresh()
            box,img=capture(h,p); plus,closes=tab_controls(img)
            return box,plus,closes
        if total>1:
            box,plus,closes=strip()
            if not plus or len(closes)!=1: raise RuntimeError('无法确认初始 Tab')
            for number in range(2, total+1):
                refresh()
                current_box=bounds(user,wintypes.HWND(h))
                if current_box!=box: raise RuntimeError('连点期间窗口位置变化')
                click(h, p, box, plus, f"新建 Tab {number}/{total}"); stop.wait(.25)
            wait_for(lambda: len(strip()[2])==total)
            messages.put(f'已创建 {total}/{total} 个 Tab')
        def select_tab(index):
            # Use the same close-icon geometry as the existing tab drag code.
            for attempt in range(3):
                box, plus, closes = strip()
                if not plus or len(closes) != total:
                    raise RuntimeError('切换前 Tab 数量不符')
                x, y = closes[index]
                left = closes[index-1][0]+10 if index else max(0, x-(closes[1][0]-x)) if total>1 else 0
                point = ((left+x)//2, y)
                if x-point[0]<12:
                    raise RuntimeError('Tab 标签安全区域不足')
                if log: log.record('Tab 切换', f'目标={index+1}/{total}, point={point}, attempt={attempt+1}')
                try:
                    click(h,p,box,point,f'Tab 切换 {index+1}/{total}')
                except _TabClickRejected:
                    stop.wait(.2); continue
                until = time.monotonic()+2
                while time.monotonic()<until:
                    check()
                    fresh_box,img=capture(h,p)
                    match=template_step(img,False)
                    if match and match[0]=='下一步':
                        if log: log.record('Tab 页面确认', f'目标={index+1}/{total}, 下一步可见（非独立激活证明）')
                        return
                    stop.wait(.2)
            raise RuntimeError(f'Tab {index+1} 切换后未识别下一步')
        for i in range(total):
            refresh()
            if total>1: select_tab(i)
            def next_page():
                refresh()
                box,img=capture(h,p)
                match=template_step(img,False)
                if match and match[0]=='下一步':
                    return h, p, box, match[1]
            for attempt in range(3):
                _stable_tab_next(next_page, click, stop, check, f"下一步 {i+1}/{total}", log)
                stop.wait(.3); check()
                until=time.monotonic()+2
                absent=0
                while time.monotonic()<until:
                    refresh()
                    box,img=capture(h,p)
                    if template_step(img,False) is None:
                        absent+=1
                        if absent>=2: break
                    else: absent=0
                    stop.wait(.15); check()
                if absent>=2: break
                if log: log.record('下一步重试',f'Tab={i+1}, attempt={attempt+1}')
            else:
                raise RuntimeError(f'Tab {i+1} 下一步未确认')
            messages.put(f'下一步 {i+1}/{total}')
            if log: log.record('Tab 下一步',f'{i+1}/{total}, HWND={h}')
        # Move the original window away from the desktop edge if necessary is deliberately
        # not automatic: require a safe visible drop point outside the source window.
        area=wintypes.RECT(); user.SystemParametersInfoW(48,0,ctypes.byref(area),0)
        def drag(n):
            box,plus,closes=strip()
            if len(closes)!=n: raise RuntimeError('拆分前 Tab 数量不符')
            x,y=closes[-1]; left=closes[-2][0]+10
            sx,sy=box[0]+(left+x)//2,box[1]+y
            options=[(box[2]+70,sy+100),(box[0]-70,sy+100),(sx,box[3]+70),(sx,box[1]-70)]
            dest=next(((a,b) for a,b in options if area.left+10<a<area.right-10 and area.top+10<b<area.bottom-10),None)
            if not dest: raise RuntimeError('窗口周围没有安全拖出空间，请手动拆分')
            check()
            if log: log.record("开始拖动",f"HWND={h}, 起点=({sx},{sy}), 终点={dest}, Tabs={n}")
            child=user.WindowFromPoint(wintypes.POINT(sx,sy))
            if not child or user.GetAncestor(wintypes.HWND(child),2)!=h or user.GetForegroundWindow()!=h or user.GetAsyncKeyState(1)&0x8000: raise RuntimeError('拖动安全校验失败')
            if not user.SetCursorPos(sx,sy): raise RuntimeError('鼠标定位失败')
            stop.wait(.1); check()
            actual=wintypes.POINT(); user.GetCursorPos(ctypes.byref(actual))
            if abs(actual.x-sx)>2 or abs(actual.y-sy)>2 or user.GetForegroundWindow()!=h: raise RuntimeError('鼠标位置变化')
            user.mouse_event(2,0,0,0,0)
            try:
                stop.wait(.2); check()
                for j in range(1,21):
                    check(); user.SetCursorPos(round(sx+(dest[0]-sx)*j/20),round(sy+(dest[1]-sy)*j/20)); stop.wait(.04)
                stop.wait(.3)
            finally: user.mouse_event(4,0,0,0,0)
        for n in range(total,1,-1):
            old=set(clients())
            if len(old)!=total-n+1: raise RuntimeError('拆分前独立窗口数量不符')
            success=False
            for attempt in range(3):
                drag(n)
                until=time.monotonic()+5
                stable=None; since=0
                while time.monotonic()<until:
                    check(); current=set(clients())
                    if old.issubset(current) and len(current-old)==1:
                        if current!=stable: stable=current; since=time.monotonic()
                        elif time.monotonic()-since>=.35:
                            box,plus,closes=strip()
                            if len(closes)==n-1 and set(clients())==current:
                                success=True
                                if log: log.record('拆分确认',f'新增 HWND={current-old}, 剩余 Tabs={len(closes)}')
                                break
                    else: stable=None
                    stop.wait(.15)
                if success: break
                current=set(clients()); box,plus,closes=strip()
                if log: log.record('拆分未确认',f'尝试={attempt+1}, HWND={current}, Tabs={len(closes)}')
                if current!=old or len(closes)!=n:
                    raise RuntimeError('拆分状态不明确，停止以避免重复拖动')
            if not success: raise RuntimeError('拖动重试后仍未拆分')
            messages.put(f'已拆分 {total-n+1}/{total-1}')
        found=clients()
        if len(found)!=total: raise RuntimeError('独立窗口数量不符')
        placed=tile(found) if total>1 else 1
        before.completed = dict(found)
        messages.put(f'{total} 个窗口正在加载二维码，已平铺 {placed} 个窗口。')
    except Exception as exc:
        logging.exception('Tab launch failed')
        if log: log.record('快速多开停止',str(exc))
        messages.put(f'快速多开停止：{exc}，请手动继续。')
