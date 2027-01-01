"""Run release checks off the Tk thread and ask before downloading."""
from pathlib import Path
from queue import Empty, Queue
import shutil
import sys
import webbrowser
from threading import Thread
import tkinter as tk
from tkinter import ttk
from .dialogs import messagebox, center_dialog

from . import update


README_URL = f"https://github.com/{update.REPO}/blob/main/README.md"
CHANGELOG_URL = f"https://github.com/{update.REPO}/blob/main/docs/changelog.md"


def open_guide(parent, title="使用说明", url=README_URL):
    try:
        if webbrowser.open_new_tab(url):
            return
    except (OSError, webbrowser.Error):
        pass
    messagebox.showwarning(title, f"无法打开默认浏览器，请手动访问\n{url}", parent=parent)


class Updates:
    def __init__(self, app, base, parent):
        self.app, self.base = app, base
        self.current = (base / update.VERSION).read_text().strip()
        self.enabled = (sys.platform == "win32" and (base / update.LAUNCHER).is_file()
                        and Path(sys.executable).resolve().parent == base / "python")
        self.running = False
        self.installing = False
        self.pending = None
        self.queue = Queue()
        bar = tk.Frame(parent, bg=parent["bg"])
        bar.pack(fill="x", pady=(10, 0))
        ttk.Button(bar, text="使用说明", command=lambda: open_guide(parent)).pack(side="left")
        ttk.Button(bar, text="维护公告", command=lambda: open_guide(
            parent, "维护公告", CHANGELOG_URL)).pack(side="left", padx=(6, 0))
        self.button = ttk.Button(bar, text="检查更新", command=lambda: self.check(True))
        self.button.pack(side="right")
        self.text = tk.StringVar(value="v" + self.current)
        tk.Label(bar, textvariable=self.text, fg="#496476", bg=parent["bg"]).pack(side="right", padx=12)

    def check(self, manual=False):
        if self.running:
            return
        if manual and self.pending:
            self.offer()
            return
        self.manual = manual
        self.run("正在检查更新…", lambda: update.latest(self.current))

    def run(self, status, action):
        self.running = True
        self.button.configure(state="disabled")
        self.status(status)

        def worker():
            try:
                self.queue.put(("result", action()))
            except Exception as exc:
                self.queue.put(("error", str(exc)))

        Thread(target=worker, daemon=True).start()
        self.app.root.after(100, self.poll)

    def status(self, text):
        self.text.set(f"v{self.current}   {text}")

    def poll(self):
        try:
            while True:
                kind, value = self.queue.get_nowait()
                if kind != "progress":
                    break
                self.status(value)
        except Empty:
            self.app.root.after(100, self.poll)
            return
        self.running = False
        self.button.configure(state="normal")
        installing = self.installing
        if installing:
            self.progress.destroy()
            self.installing = False
        if kind == "error":
            self.status("更新失败，可重试" if installing else "暂时无法检查更新")
            if self.manual or installing:
                messagebox.showerror("更新失败" if installing else "检查失败",
                                     f"{value}\n原版本未替换。请检查网络和目录写入权限。", parent=self.app.root)
        elif installing:
            self.status("准备重启")
            try:
                if self.app.close(value):
                    return
                self.status("已取消更新")
            except Exception as exc:
                self.status("无法启动更新程序")
                messagebox.showerror("更新失败", str(exc), parent=self.app.root)
            shutil.rmtree(value, ignore_errors=True)
        elif value:
            self.pending = value
            self.status("有新版本 v" + value["number"])
            if self.app.active == "首页" and not self.app.root.grab_current():
                self.offer()
        else:
            self.status("已是最新版本")

    def offer(self):
        info, self.pending = self.pending, None
        dialog = tk.Toplevel(self.app.root)
        dialog.withdraw()
        dialog.title("发现新版本")
        dialog.transient(self.app.root)
        dialog.resizable(False, False)
        body = ttk.Frame(dialog, padding=20)
        body.pack()
        ttk.Label(body, text=f"梦幻助手  v{self.current}  →  v{info['number']}",
                  font=("Microsoft YaHei UI", 13, "bold")).pack(anchor="w")
        ttk.Label(body, text="本次更新").pack(anchor="w", pady=(12, 4))
        area = ttk.Frame(body)
        area.pack(fill="x", pady=(0, 12))
        notes = tk.Text(area, wrap="char", width=55, height=9, padx=8, pady=6,
                        font=("Microsoft YaHei UI", 10), relief="flat", spacing3=4)
        scroll = ttk.Scrollbar(area, command=notes.yview)
        notes.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y")
        notes.pack(fill="both", expand=True)
        notes.insert("1.0", info["notes"] or "此版本没有附加说明。")
        notes.configure(state="disabled")
        note = (f"下载约 {info['size']/1024**2:.1f} MB。校验后将关闭助手和快捷键并重启。"
                "重启需要管理员权限。保留已保存的数据，并恢复快捷键开关状态。" if self.enabled else "源码环境仅支持检查版本，请通过 Windows 便携版安装更新。")
        ttk.Label(body, text=note, wraplength=420, justify="left").pack(anchor="w", pady=(0, 16))
        ttk.Button(body, text="稍后提醒", command=dialog.destroy).pack(side="left")

        def accept():
            dialog.destroy()
            self.installing = True
            self.progress = win = tk.Toplevel(self.app.root)
            win.withdraw()
            win.title("更新梦幻助手")
            win.transient(self.app.root)
            win.protocol("WM_DELETE_WINDOW", lambda: None)
            ttk.Label(win, textvariable=self.text, padding=24, width=44).pack()
            center_dialog(win, self.app.root)
            win.deiconify()
            center_dialog(win, self.app.root)
            win.grab_set()
            self.run("准备下载…", lambda: update.prepare(
                self.base, info, lambda msg: self.queue.put(("progress", msg))))

        if self.enabled:
            ttk.Button(body, text="立即更新", command=accept).pack(side="right")
        center_dialog(dialog, self.app.root)
        dialog.deiconify()
        center_dialog(dialog, self.app.root)
        dialog.grab_set()
