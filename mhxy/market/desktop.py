"""Windows desktop interface. All Tk calls stay on the main thread."""
import os
import sqlite3
from datetime import date
import re
from io import BytesIO
import ctypes
from pathlib import Path
from queue import Empty, Queue
from threading import Thread
import tkinter as tk
from tkinter import ttk
from ..text_search import rank
from ..dialogs import filedialog, messagebox, center_dialog

from PIL import ImageGrab, ImageTk

from .batch import combine, render
from . import watch
from .history import History, PERIODS
from .stall import StallPanel, prices, read_inventory
from ..scan_key import TypingGuard
from .session import additions, correct, thresholds
from .report import summaries




def select_area(root, prompt, panel=None):
    user = ctypes.windll.user32
    left, top = user.GetSystemMetrics(76), user.GetSystemMetrics(77)
    if panel:
        panel.window.withdraw()
        root.update_idletasks()
    try:
        frame = ImageGrab.grab(all_screens=True)
    finally:
        if panel:
            panel.window.deiconify()
    overlay = tk.Toplevel(root)
    try:
        overlay.title("MHXY-Market-Selection")
        overlay.overrideredirect(True)
        overlay.geometry(f"{frame.width}x{frame.height}+{left}+{top}")
        overlay.attributes("-topmost", True)
        canvas = tk.Canvas(overlay, cursor="crosshair", highlightthickness=0)
        canvas.pack(fill="both", expand=True)
        photo = ImageTk.PhotoImage(frame, master=overlay)
        canvas.create_image(0, 0, anchor="nw", image=photo)
        hint = canvas.create_text(25-left, 25-top, anchor="nw", fill="white",
                                  font=("Microsoft YaHei UI", 16, "bold"),
                                  text=prompt)
        start, selected = [], []
        rect = canvas.create_rectangle(0, 0, 0, 0, outline="#00ffbf", width=3)

        def press(event):
            start[:] = [event.x, event.y]
            canvas.itemconfigure(hint, state="hidden")
            canvas.itemconfigure(rect, outline="#00ffbf")

        def drag(event):
            if start:
                canvas.coords(rect, *start, event.x, event.y)

        def finish(event):
            if not start:
                return
            x, y = start
            box = watch.selection(x, y, event.x, event.y, frame.size)
            if box:
                selected.append(box)
                overlay.destroy()
            else:
                canvas.itemconfigure(rect, outline="red")
                canvas.itemconfigure(hint, state="normal", text="选区太小，请重新拖动或右键取消。")

        canvas.bind("<ButtonPress-1>", press)
        canvas.bind("<B1-Motion>", drag)
        canvas.bind("<ButtonRelease-1>", finish)
        overlay.bind("<Button-3>", lambda _: overlay.destroy())
        overlay.bind("<Escape>", lambda _: overlay.destroy())
        overlay.wait_visibility()
        overlay.grab_set()
        overlay.focus_force()
        overlay.wait_window()
    finally:
        if overlay.winfo_exists():
            overlay.destroy()
    return (frame, selected[0]) if selected else (None, None)


def run_scan(paths, kind, events, known):
    try:
        data = additions(paths, kind, known, lambda msg: events.put(("progress", msg)))
        events.put(("done", data))
    except Exception as exc:
        events.put(("error", str(exc)))


class Market:
    panel = None
    reading_grid = False

    def __init__(self, root, embedded=False):
        self.root = root
        self.embedded = embedded
        if not embedded:
            root.title("摆摊助手 · 梦幻西游")
            root.geometry("1060x640")
            root.minsize(800, 440)
        root.configure(bg="#f1f5f8")
        style = ttk.Style(root)
        style.theme_use("clam")
        font = ("Microsoft YaHei UI", 10)
        style.configure(".", font=font, background="#f1f5f8", foreground="#163347")
        style.configure("Treeview", rowheight=34, background="white", fieldbackground="white")
        style.configure("Treeview.Heading", padding=7, background="#e3edf3")
        style.configure("TButton", padding=(12, 7))
        style.configure("Primary.TButton", background="#08766e", foreground="white")
        style.map("Primary.TButton", background=[("active", "#09605b"), ("disabled", "#8ea9a6")])
        top = tk.Frame(root, bg="#143447", padx=20, pady=15)
        top.pack(fill="x")
        tk.Label(top, text="摆摊助手", font=(font[0], 17, "bold"),
                 bg="#143447", fg="white").pack(side="left")
        self.status = tk.StringVar(value="切回游戏，开启 Caps Lock 后单按 S 截图，自动识别出售和求购摊位")
        tk.Label(top, textvariable=self.status, font=font, bg="#143447",
                 fg="#c9e7eb", anchor="w").pack(side="left", padx=22, fill="x", expand=True)
        controls = ttk.Frame(root)
        controls.pack(fill="x", padx=16, pady=14)
        self.folder = ttk.Button(controls, text="选择目录", command=self.directory)
        self.region = ttk.Button(controls, text="重新绑定游戏", command=self.unbind_game)
        self.monitor = ttk.Button(controls, text="开始监控", style="Primary.TButton", command=self.toggle_watch)
        self.manual = ttk.Button(controls, text="手动扫描", command=self.manual_scan)
        self.kind = ttk.Combobox(controls, values=("自动识别", "全部出售", "全部求购"),
                                 state="readonly", width=10)
        self.kind.current(0)
        for widget in (self.folder, self.region, self.monitor, self.manual, self.kind):
            widget.pack(side="left", padx=4)
        self.export = ttk.Button(controls, text="导出报告", command=self.save, state="disabled")
        self.export.pack(side="right")
        controls = ttk.Frame(root)
        controls.pack(fill="x", padx=18, pady=(0, 10))
        self.own = ttk.Button(controls, text="我的摊位", command=self.toggle_panel)
        self.own.pack(side="right")
        self.period = ttk.Combobox(controls, values=tuple(PERIODS), state="readonly", width=10)
        self.period.set("近 7 天")
        self.period.pack(side="right", padx=8)
        self.period.bind("<<ComboboxSelected>>", lambda _: self.restore())
        self.info = tk.StringVar()
        ttk.Label(controls, textvariable=self.info, foreground="#08766e").pack(side="left", fill="x", expand=True)
        controls = ttk.Frame(root)
        controls.pack(fill="x", padx=18, pady=(0, 8))
        self.search = tk.StringVar()
        self.search.trace_add("write", self.refresh)
        ttk.Entry(controls, textvariable=self.search, width=20).pack(side="right", padx=8)
        ttk.Label(controls, text="搜索物品").pack(side="right")
        self.settings = ttk.Button(controls, text="比价设置", command=self.configure)
        self.settings.pack(side="left", padx=4)
        self.clear = ttk.Button(controls, text="清空范围", command=self.reset)
        self.clear.pack(side="left")
        self.scans, self.known = {}, {}
        self.rules = (5, 10, 3)
        self.rule_label = tk.StringVar()
        self.show_rules()
        ttk.Label(controls, textvariable=self.rule_label).pack(side="left")
        self.tabs = ttk.Notebook(root)
        self.tabs.pack(fill="both", expand=True, padx=18)
        self.table = self.grid("比价结果", [("物品", 108), ("卖家数", 70), ("求购人数", 86), ("卖出建议", 245), ("建议摆摊价", 106),
                                        ("最高求购", 104), ("摆摊分布", 203), ("求购分布", 135), ("中位数", 90)])
        self.review = self.grid("待核对", [("截图", 240), ("未计入统计的原因", 540)])
        self.details = self.grid("报价明细", [("物品", 160), ("类型", 100), ("原始单价", 140), ("截图", 360)])
        self.sources = {}
        self.rows = []
        self.events = Queue()
        self.result = None
        bottom = ttk.Frame(root)
        bottom.pack(fill="x", padx=18, pady=8)
        self.edit = ttk.Button(bottom, text="修正选中记录", command=self.modify)
        self.edit.pack(side="right")
        self.remove = ttk.Button(bottom, text="移除此图", command=self.remove_image)
        self.remove.pack(side="right", padx=6)
        ttk.Label(bottom, text="一张图算一个摊主。同种物品取最低售价、最高求购价。双击查看原图。").pack(side="left")

        self.history = History(watch.SETTINGS.with_name("market.db"))
        self.directory_path, self.box, self.program = watch.load_settings()
        self.watcher = self.key_timer = self.watch_timer = None
        self.busy = self.active = self.paused = False
        self.capture_events = Queue()
        self.today = date.today()
        self.last_key = False
        self.describe()
        if not embedded:
            root.protocol("WM_DELETE_WINDOW", self.close)
            self.enter()

    def close(self):
        if self.busy:
            messagebox.showinfo("摆摊", "正在扫描并保存行情，请稍后再退出。")
            return
        self.leave()
        self.root.destroy()

    def grid(self, title, columns):
        frame = ttk.Frame(self.tabs)
        self.tabs.add(frame, text=title)
        ids = [name for name, _ in columns]
        table = ttk.Treeview(frame, columns=ids, show="headings", selectmode="browse")
        for name, width in columns:
            table.heading(name, text=name, anchor="w")
            table.column(name, width=width, minwidth=width, anchor="w")
        for direction, side, fill in (("vertical", "right", "y"), ("horizontal", "bottom", "x")):
            axis = fill + "view"
            bar = ttk.Scrollbar(frame, orient=direction, command=getattr(table, axis))
            bar.pack(side=side, fill=fill)
            table.configure(**{fill + "scrollcommand": bar.set})
        table.pack(fill="both", expand=True)
        table.tag_configure("sell", foreground="#945305", background="#fff5dd")
        table.tag_configure("buy", foreground="#00675b", background="#e0f6ee")
        table.tag_configure("stripe", background="#f4f8fb")
        table.bind("<Double-1>", self.open_source)
        return table

    def describe(self):
        self.monitor.configure(text=("暂停监控" if self.watcher else "开始监控") + (" · Esc 1秒" if self.embedded else ""))
        if self.panel:
            self.info.set("我的摊位 · 大写 S 框选整个摊位窗口或物品格，不保存截图")
            return
        self.folder.configure(text="更改目录" if self.directory_path else "选择目录")
        if not self.directory_path:
            self.info.set("第一步：选择保存目录，再切回游戏，开启 Caps Lock 后单按 S 框选。")
            return
        mode = "监控中" if self.watcher else "已暂停"
        area = "大写锁定时单按 S 截图" if self.watcher else "S 已停用"
        if self.program:
            area += " · " + Path(self.program).name
        self.info.set(f"{mode}   |   {area}   |   {self.directory_path}")

    def restore(self):
        if not self.directory_path or self.busy:
            return
        self.today = date.today()
        self.known, self.scans = self.history.load(self.directory_path, PERIODS[self.period.get()], self.today)
        self.refresh_history()

    def refresh_history(self):
        self.recalculate()
        self.export.configure(state="normal" if self.scans else "disabled")
        if len(self.known) > len(self.scans):
            self.status.set(self.status.get() + f" · 另有 {len(self.known)-len(self.scans)} 张在时间范围外")

    def enter(self):
        self.active = True
        if not self.paused and self.directory_path:
            self.begin_watch()
        else:
            self.restore()

    def leave(self):
        self.active = False
        self.stop_watch()
        return True

    def stop_watch(self):
        if self.panel:
            self.toggle_panel()
        for token in (self.key_timer, self.watch_timer):
            if token is not None:
                self.root.after_cancel(token)
        self.watcher = self.key_timer = self.watch_timer = None
        self.describe()

    def begin_watch(self):
        self.stop_watch()
        if not self.active:
            return
        if not self.directory_path:
            self.directory()
            return
        try:
            self.restore()
            self.watcher = watch.FolderWatch(self.directory_path)
            self.history.restore_watch(self.directory_path, self.watcher)
        except (OSError, sqlite3.Error) as exc:
            self.watcher = None
            self.status.set(f"无法监控，请重新选择目录：{exc}")
            return
        self.paused = False
        self.typing_guard = TypingGuard()
        self.last_key = watch.s_down()
        self.describe()
        self.key_timer = self.root.after(20, self.check_key)
        self.watch_timer = self.root.after(600, self.check_folder)

    def toggle_watch(self):
        if self.watcher:
            self.paused = True
            self.stop_watch()
        else:
            self.begin_watch()

    def directory(self):
        path = filedialog.askdirectory(title="选择摊位截图保存目录", initialdir=str(self.directory_path or Path.home()))
        if path:
            self.directory_path = Path(path).resolve()
            self.begin_watch()
            self.remember()
            if self.watcher and not self.known:
                self.status.set("已开始监控新增截图。已有图片请点「手动扫描」。")

    def remember(self):
        try:
            watch.save_settings(self.directory_path, self.box, self.program)
        except OSError as exc:
            messagebox.showwarning("未能记住设置", str(exc))

    def manual_scan(self):
        if not self.directory_path:
            self.directory()
        if self.directory_path:
            self.start([self.directory_path])

    def unbind_game(self):
        self.program = self.box = None
        if self.directory_path:
            self.remember()
        self.describe()
        self.status.set("切回游戏，开启 Caps Lock 后单按 S，首次完成框选后绑定该程序。")

    def toggle_panel(self):
        if self.panel:
            self.panel.window.destroy()
            self.panel = None
            self.own.configure(text="我的摊位")
            self.status.set("已退出我的摊位，监控时 S 恢复采集他人报价")
        else:
            if not self.watcher:
                self.begin_watch()
            if not self.watcher:
                return
            self.panel = StallPanel(self.root, self.toggle_panel)
            self.own.configure(text="退出我的摊位")
            self.status.set("切回游戏，大写 S 框选整个摊位窗口。悬停本助手的格子查看详情。")
            self.update_panel()
        self.describe()

    def update_panel(self):
        if self.panel:
            entries = self.result[0] if self.result else []
            title = "我的摊位 · 大写 S 框选整个摊位窗口"
            title += " · " + self.period.get()
            if not entries:
                title = ("暂无近期行情 · 可切换到「全部历史」" if self.known and not self.scans
                         else "暂无行情 · 请先采集或点「手动扫描」")
            self.panel.update(prices(entries, self.rules), title)

    def scan_grid(self, image):
        panel = self.panel
        self.reading_grid = True
        panel.names = [""] * 20
        panel.states = [""] * 20
        panel.update({}, "正在识别物品格…")
        results = Queue()

        def read():
            try:
                results.put((read_inventory(image), None))
            except Exception as exc:
                results.put((None, str(exc)))

        def finish():
            if results.empty():
                self.root.after(50, finish)
                return
            self.reading_grid = False
            if panel is not self.panel:
                return
            result, error = results.get_nowait()
            if error:
                panel.update({}, error)
                self.status.set(error)
                return
            panel.names, panel.states = result
            self.update_panel()
            self.status.set(f"我的摊位 · 已上架 {panel.states.count('已上架')} 格 · "
                            f"已识别名称 {sum(map(bool, panel.names))} 格")

        Thread(target=read, daemon=True).start()
        self.root.after(50, finish)

    def select_region(self, program):
        """Freeze before drawing. Personal inventory stays in memory."""
        panel = self.panel
        if panel and self.reading_grid:
            return
        prompt = ("只框选整个摊位窗口或物品格，松开查价。右键或 Esc 取消。"
                  if panel else "拖动框选摊位，松开保存。右键或 Esc 取消。")
        frame, box = select_area(self.root, prompt, panel)
        if not box or not self.active or not self.watcher or panel is not self.panel:
            return
        if self.program != program:
            self.program, self.box = program, None
            self.remember()
            self.describe()
        if panel:
            self.scan_grid(frame.crop(box))
            return
        folder, image = self.directory_path, frame.crop(box)

        def capture():
            try:
                self.capture_events.put((True, watch.save_image(folder, image)))
            except Exception as exc:
                self.capture_events.put((False, str(exc)))
        Thread(target=capture, daemon=True).start()

    def check_key(self):
        self.key_timer = None
        if not self.active or not self.watcher:
            return
        down = watch.s_down()
        pressed = down and not self.last_key
        if not self.typing_guard.market_blocked(pressed) and pressed and not self.root.grab_current():
            program = watch.window_program()
            if program and watch.can_capture(program, None) and self.program in (None, program):
                try:
                    self.select_region(program)
                except (OSError, tk.TclError, RuntimeError) as exc:
                    self.status.set(f"截图失败：{exc}")
        self.last_key = down
        while not self.capture_events.empty():
            ok, value = self.capture_events.get_nowait()
            self.status.set(f"已保存 {value.name}" if ok else f"截图失败：{value}")
            if ok:
                self.root.bell()
        if self.active and self.watcher:
            self.key_timer = self.root.after(20, self.check_key)

    def check_folder(self):
        self.watch_timer = None
        if not self.active or not self.watcher:
            return
        if not self.busy and not self.root.grab_current():
            try:
                if self.today != date.today():
                    self.restore()
                ready = self.watcher.ready()
                if ready:
                    self.watcher.mark(ready)
                    self.start(ready, automatic=True)
            except OSError as exc:
                self.stop_watch()
                self.status.set(f"监控停止，请检查目录：{exc}")
                return
        self.watch_timer = self.root.after(600, self.check_folder)

    def start(self, paths, automatic=False):
        self.busy = True
        self.automatic = automatic
        self.scan_snapshot = self.watcher.done.copy() if self.watcher else None
        self.period.configure(state="disabled")
        for button in (self.manual, self.folder, self.export, self.kind, self.clear, self.edit, self.remove, self.settings):
            button.configure(state="disabled")
        self.status.set("正在准备识别，请稍候…")
        kind = ("auto", "sell", "buy")[self.kind.current()]
        Thread(target=run_scan, args=(paths, kind, self.events, self.known.copy()), daemon=True).start()
        self.root.after(80, self.poll)

    def poll(self):
        try:
            event, data = self.events.get_nowait()
        except Empty:
            event, data = "waiting", None
        if event in ("waiting", "progress"):
            if data:
                self.status.set(data)
            self.root.after(80, self.poll)
            return
        self.busy = False
        for button in (self.manual, self.folder, self.clear, self.edit, self.remove, self.settings):
            button.configure(state="normal")
        self.kind.configure(state="readonly")
        self.period.configure(state="readonly")
        if event == "error":
            self.status.set("扫描失败，原有结果未更改")
            if self.automatic:
                self.status.set(f"自动扫描失败，请手动重试：{data}")
            else:
                messagebox.showerror("扫描失败", data)
        else:
            fresh, scans, skipped = data
            try:
                dates = self.history.add(self.directory_path, fresh, scans, self.scan_snapshot)
            except (sqlite3.Error, OSError) as exc:
                self.status.set(f"行情未保存，请检查文件后手动重试：{exc}")
                self.export.configure(state="normal" if self.scans else "disabled")
                return
            if not self.automatic:
                self.search.set("")
            # Reuse existing decoded previews instead of reloading the entire
            # history for every new screenshot.
            self.known.update(fresh)
            days = PERIODS[self.period.get()]
            for path, taken in dates.items():
                if not days or (self.today - taken).days < days:
                    self.scans[path] = scans[path]
            self.refresh_history()
            if skipped:
                self.status.set(self.status.get() + f"    跳过 {skipped} 张重复图")
            if not self.automatic:
                self.tabs.select(0 if self.rows else 1)
        if self.scans:
            self.export.configure(state="normal")

    def recalculate(self):
        self.result = combine(self.scans)
        entries, warnings, self.sources = self.result
        self.update_panel()
        self.rows = sorted(summaries(entries, *self.rules),
                           key=lambda row: not row[1].startswith(("建议", "考虑")))
        self.review.delete(*self.review.get_children())
        self.pending = []
        for path, (_, issues) in self.scans.items():
            for index, issue in enumerate(issues):
                self.review.insert("", "end", iid=str(len(self.pending)), values=(path.name, issue))
                self.pending.append((path, index))
        self.tabs.tab(1, text=f"待核对（{len(warnings)}）")
        self.status.set(f"{len(self.scans)} 张截图    {len(entries)} 条摊位报价    {len(self.rows)} 种物品")
        self.refresh()

    def reset(self):
        if self.scans and messagebox.askyesno("清空当前范围",
                f"删除这个目录「{self.period.get()}」内 {len(self.scans)} 张截图的全部报价和修正？"
                "包括搜索隐藏的物品。原图不受影响，无法撤销。"):
            self.history.remove(self.directory_path, [self.known[path] for path in self.scans])
            self.search.set("")
            self.restore()
            self.tabs.select(0)

    def dialog(self, title, labels, values, apply, quote=False, preview=None):
        win = tk.Toplevel(self.root)
        win.title(title)
        win.transient(self.root.winfo_toplevel())
        win.resizable(False, False)
        inputs = []
        for i, (label, value) in enumerate(zip(labels, values)):
            ttk.Label(win, text=label).grid(row=i, column=0, sticky="w", padx=14, pady=9)
            if quote and i == 0:
                field = ttk.Combobox(win, values=("出售", "求购"), state="readonly", width=20)
                field.set(value)
            else:
                field = ttk.Entry(win, width=22)
                field.insert(0, str(value))
            field.grid(row=i, column=1, padx=14, pady=9)
            inputs.append(field)

        def submit(*_):
            try:
                apply([field.get().strip() for field in inputs])
            except ValueError as exc:
                messagebox.showerror("请检查输入", str(exc), parent=win)
                return
            win.destroy()
            self.recalculate()

        ttk.Button(win, text="确认并重新计算", command=submit).grid(row=3, columnspan=2, pady=12)
        win.bind("<Return>", submit)
        win.bind("<Escape>", lambda _: win.destroy())
        win.grab_set()
        inputs[0].focus_set()
        if preview is not None:
            # Native Tk PPM avoids the Pillow ImageTk bridge on packaged Windows.
            try:
                data = BytesIO()
                preview.convert("RGB").resize((398, 133)).save(data, format="PPM")
                win.preview = tk.PhotoImage(master=win, data=data.getvalue(), format="PPM")
                label = ttk.Label(win, image=win.preview)
            except (OSError, ValueError, RuntimeError, tk.TclError):
                label = ttk.Label(win, text="无法加载预览，请双击原记录查看截图。")
            label.grid(row=0, column=2, rowspan=3, padx=12)
        center_dialog(win, self.root)
        return win

    def show_rules(self):
        gap, consider, flat = self.rules
        self.rule_label.set(f"秒卖差价 ≤ {flat}万或 ≤ {gap}%    考虑秒卖 ≤ {consider}%")

    def configure(self):
        def apply(values):
            self.rules = thresholds(values)
            self.show_rules()
        self.dialog("比价设置", ("秒卖差价（%）", "考虑秒卖上限（%）", "秒卖绝对差价（万）"),
                    self.rules, apply)

    def selected(self):
        tab = self.tabs.index("current")
        pending = tab == 1
        tree = self.review if pending else self.details
        if tab == 0 or not tree.selection():
            messagebox.showinfo("请选择记录", "请先在「待核对」或「报价明细」中选择一行。")
            return
        key = int(tree.selection()[0])
        path, index = (self.pending if pending else self.visible)[key]
        return path, index, pending

    def remove_image(self):
        selected = self.selected()
        if not selected:
            return
        path = selected[0]
        if messagebox.askyesno("移除此图", f"从本地历史永久移除 {path.name} 的全部报价和修正？原图不会被删除。"):
            self.history.remove(self.directory_path, [self.known[path]])
            self.restore()

    def modify(self):
        selected = self.selected()
        if not selected:
            return
        path, index, pending = selected
        if pending and not self.scans[path][1][index].startswith("第"):
            messagebox.showinfo("整图未识别", "请移除此图，检查截图范围或指定摊位类型后重新添加。")
            return
        issue = self.scans[path][1][index] if pending else None
        values = getattr(issue, "fields", ("", "", ""))
        if pending and not hasattr(issue, "fields"):
            match = re.match(r"第[0-9]+格 +([^ ]+) +([0-9]+|[?])", issue)
            if match:
                sides = {row[0] for row in self.scans[path][0]}
                side = {("buy",): "求购", ("sell",): "出售"}.get(tuple(sides), "")
                values = (side, *(v if v != "?" else "" for v in match.groups()))
        if not pending:
            kind, name, price = self.scans[path][0][index]
            values = ("出售" if kind == "sell" else "求购", name, price)

        def apply(fields):
            kind = {"出售": "sell", "求购": "buy"}.get(fields[0])
            rows, issues = self.scans[path]
            edited = (rows.copy(), issues.copy())
            correct({path: edited}, path, index, pending, kind, fields[1], fields[2])
            try:
                self.history.edit(self.directory_path, self.known[path], edited)
            except sqlite3.Error as exc:
                raise ValueError(f"未保存修正：{exc}") from exc
            self.scans[path] = edited
        self.dialog("人工核对 · " + path.name, ("摊位类型", "物品名称", "完整单价（非万）"),
                    values, apply, quote=True, preview=getattr(issue, "preview", None))

    def refresh(self, *_):
        self.details.delete(*self.details.get_children())
        self.visible = []
        for path, (rows, _) in self.scans.items():
            for index, (kind, name, price) in enumerate(rows):
                if rank(name, self.search.get().strip()) < 2:
                    self.details.insert("", "end", iid=str(len(self.visible)),
                                        values=(name, "出售" if kind == "sell" else "求购", price, path.name))
                    self.visible.append((path, index))
        self.table.delete(*self.table.get_children())
        for i, (name, action, sell, buy, best, mid, target, sellers, buyers) in enumerate(self.rows):
            if rank(name, self.search.get().strip()) == 2:
                continue
            tag = "stripe" if i % 2 else ""
            if action.startswith("建议秒卖"):
                tag = "buy"
            elif action.startswith("建议摆摊"):
                tag = "sell"
            self.table.insert("", "end", iid=name, tags=(tag,),
                              values=(name, sellers, buyers, action, target or "—", best or "—", sell, buy, mid or "—"))

    def open_source(self, event):
        key = event.widget.identify_row(event.y)
        if not key:
            return
        if event.widget == self.review:
            path = self.result[1][int(key)][0]
        elif event.widget == self.details:
            path = self.visible[int(key)][0]
        elif key in self.sources:
            path = self.sources[key][1]
        else:
            return
        try:
            os.startfile(str(path))
        except OSError as exc:
            messagebox.showerror("无法打开原图", str(exc))

    def save(self):
        path = filedialog.asksaveasfilename(defaultextension=".txt", initialfile="摆摊比价.txt",
                                            filetypes=[("文本报告", "*.txt")])
        if path:
            try:
                if Path(path).resolve() in self.known or Path(path).resolve() == self.history.file:
                    raise ValueError("不能覆盖输入截图")
                Path(path).write_text(render(self.result, *self.rules), encoding="utf-8-sig")
                self.status.set(f"已导出到 {path}")
            except (OSError, ValueError) as exc:
                messagebox.showerror("导出失败", str(exc))
