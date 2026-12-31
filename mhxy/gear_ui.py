"""Desktop equipment archive and side-by-side comparisons."""
from io import BytesIO
import sqlite3
from threading import Thread
from queue import Queue
import tkinter as tk
from tkinter import simpledialog, ttk
from .dialogs import filedialog, messagebox, center_dialog

from PIL import Image

from .gear import Archive, BASE, SLOTS, ATTRS, compare, differences, scan
from .market import watch
from .market.desktop import select_area
from .ocr import create_engine
from .scan_key import TypingGuard


def combo(parent, width, callback):
    widget = ttk.Combobox(parent, state="readonly", width=width)
    widget.pack(side="left", padx=3)
    widget.bind("<<ComboboxSelected>>", lambda _: callback())
    return widget


def slot_picker(parent, selected, fixed=False):
    picker = ttk.Combobox(parent, values=SLOTS, width=12,
                          state="disabled" if fixed else "readonly")
    picker.set(selected if selected in SLOTS else "请选择部位")
    picker.pack(side="left", padx=3)
    return picker


def attribute_editor(parent, initial):
    editor = tk.Text(parent, width=48, height=10, undo=True, autoseparators=True, maxundo=100)
    editor.insert("1.0", initial)
    editor.edit_reset()  # Undo should never remove the initial OCR result.

    def shortcut(event):
        action = {"a": "SelectAll", "c": "Copy", "v": "Paste", "x": "Cut",
                  "z": "Undo", "y": "Redo"}.get(event.keysym.lower())
        if action == "SelectAll":
            editor.tag_add("sel", "1.0", "end-1c")
            return "break"
        if action:
            if action == "Undo" and event.state & 1:
                action = "Redo"
            editor.event_generate(f"<<{action}>>")
            return "break"

    editor.bind("<Control-KeyPress>", shortcut)
    return editor


def action(parent, title, command):
    ttk.Button(parent, text=title, command=command).pack(side="left", padx=2)


def table(parent):
    frame = ttk.Frame(parent)
    frame.pack(fill="both", expand=True)
    tree = ttk.Treeview(frame, show="headings", selectmode="browse", height=11)
    for orient, side, fill in [("horizontal", "bottom", "x"), ("vertical", "right", "y")]:
        bar = ttk.Scrollbar(frame, orient=orient, command=tree.xview if fill == "x" else tree.yview)
        bar.pack(side=side, fill=fill)
        tree.configure(**{fill + "scrollcommand": bar.set})
    tree.pack(fill="both", expand=True)
    return tree


def columns(tree, labels, widths):
    tree.delete(*tree.get_children())
    tree["columns"] = list(range(len(labels)))
    for i, label in enumerate(labels):
        tree.heading(i, text=label)
        tree.column(i, width=widths[i], minwidth=widths[i], anchor="center")


class GearPage:
    def __init__(self, root):
        self.root, self.db = root, Archive()
        self.guard, self.active, self.busy = TypingGuard(), False, False
        self.engine = self.timer = None
        panel = ttk.Frame(root, padding=10)
        panel.pack(fill="both", expand=True)
        top = ttk.Frame(panel)
        top.pack(fill="x")
        ttk.Label(top, text="角色").pack(side="left")
        self.role = combo(top, 11, self.switch)
        action(top, "新增角色", lambda: self.create(True))
        ttk.Label(top, text="    录入到").pack(side="left")
        self.plan = combo(top, 13, self.refresh)
        action(top, "新建方案", lambda: self.create(False))
        action(top, "删除方案", self.delete)
        self.status = tk.StringVar(value="先录入当前穿戴，再新建方案。游戏中开大写锁定按 S 框选一件装备。")
        ttk.Label(panel, textvariable=self.status, foreground="#08766e").pack(anchor="w", pady=6)
        split = ttk.Panedwindow(panel, orient="horizontal")
        split.pack(fill="both", expand=True)
        left, right = ttk.Frame(split), ttk.Frame(split)
        split.add(left, weight=1)
        split.add(right, weight=3)
        tools = ttk.Frame(left)
        tools.pack(fill="x", pady=4)
        action(tools, "导入截图", self.files)
        action(tools, "手动录入", self.manual)
        action(tools, "移除替换", self.remove)
        self.slots = table(left)
        columns(self.slots, ["部位", "双击查看或修改", "来源"], [75, 136, 70])
        self.slots.tag_configure("new", foreground="#08766e")
        self.slots.bind("<Double-1>", lambda _: self.edit_selected())
        self.slots.bind("<Motion>", self.preview)
        self.slots.bind("<Leave>", self.hide_preview)
        self.popup = self.hover = None
        tools = ttk.Frame(right)
        tools.pack(fill="x", pady=4)
        ttk.Label(tools, text="对比基准").pack(side="left")
        self.reference = combo(tools, 12, self.refresh)
        self.only = tk.BooleanVar()
        ttk.Checkbutton(tools, text="只看变化", variable=self.only, command=self.refresh).pack(side="left")
        self.totals = table(right)
        self.totals.bind("<<TreeviewSelect>>", self.source)
        self.note = tk.StringVar()
        ttk.Label(panel, textvariable=self.note, foreground="#875221").pack(anchor="w", pady=4)
        self.detail = tk.Text(panel, height=4, wrap="word", state="disabled", relief="flat")
        self.detail.pack(fill="x")
        self.switch(self.db.roles()[0])

    def switch(self, role=None):
        self.role["values"] = self.db.roles()
        if role:
            self.role.set(role)
        self.plan.set(BASE)
        self.reference.set(BASE)
        self.refresh()

    def create(self, role):
        name = simpledialog.askstring("新增角色" if role else "新建方案",
                                      "名称" if role else "方案名（未替换的部位沿用当前穿戴）", parent=self.root)
        if not name or not name.strip():
            return
        name = name.strip()
        try:
            if role:
                self.db.create(name)
                self.switch(name)
            else:
                self.db.create(self.role.get(), name)
                self.plan.set(name)
                self.refresh()
        except sqlite3.Error as exc:
            messagebox.showerror("创建失败", "名称重复或无法保存：" + str(exc), parent=self.root)

    def delete(self):
        plan = self.plan.get()
        if plan != BASE and messagebox.askyesno("删除方案", f"删除「{plan}」及其替换记录？", parent=self.root):
            self.db.remove(self.role.get(), plan)
            self.switch()

    def slot(self):
        return next(iter(self.slots.selection()), "")

    def remove(self):
        slot, plan = self.slot(), self.plan.get()
        if slot not in self.plans[plan]:
            return
        msg = "所有沿用该部位的方案都会受影响。" if plan == BASE else "将恢复沿用当前穿戴。"
        if messagebox.askyesno("移除装备", f"移除「{plan}」的{slot}？{msg}", parent=self.root):
            self.db.remove(self.role.get(), plan, slot)
            self.refresh()

    def refresh(self):
        self.hide_preview()
        self.plans = self.db.load(self.role.get())
        self.data = compare(self.plans)
        names = list(self.plans)
        self.plan["values"] = self.reference["values"] = names
        plan, ref = self.plan.get(), self.reference.get()
        selected = self.slot()
        self.slots.delete(*self.slots.get_children())
        for slot in SLOTS:
            item = self.data[plan][0].get(slot)
            source = "当前" if plan == BASE else ("替换" if slot in self.plans[plan] else "沿用")
            self.slots.insert("", "end", iid=slot, values=(slot, item["name"] if item else "未录入",
                              source if item else "—"), tags=("new" if source == "替换" else "base",))
        if selected:
            self.slots.selection_set(selected)
        self.order = [ref] + [n for n in names if n != ref]
        labels = [f"{n} ({len(self.data[n][0])}/11)" for n in self.order]
        columns(self.totals, ["属性"] + labels, [120] + [143]*len(names))
        deltas = [differences(self.data, ref, n) for n in self.order]
        attrs = set().union(*(d[2] for d in self.data.values()))
        for attr in sorted(attrs, key=lambda a: ATTRS.index(a.rstrip("%"))):
            totals = [self.data[n][2][attr] for n in self.order]
            if self.only.get() and not any(d and d[attr] for d in deltas):
                continue
            cells = []
            for value, delta in zip(totals, deltas):
                suffix = "  (缺项)" if delta is None else (f"  ({delta[attr]:+})" if delta[attr] else "")
                cells.append(str(value) + suffix)
            self.totals.insert("", "end", iid=attr, values=[attr] + cells)
        unknown = set().union(*(set(p) for p in self.plans.values())) - self.plans[BASE].keys()
        warning = "缺当前" + "、".join(s for s in SLOTS if s in unknown) + "，部位不齐不计算差值。" if unknown else ""
        self.note.set(warning + "仅已录入的常驻属性，括号为相对基准的变化。点击属性查看来源。")
        self.show_detail("  ｜  ".join(f"{n}：{'、'.join(self.plans[n]) or '无替换'}" for n in names if n != BASE)
                         or "新建方案后，只需录入想换的部位。")

    def hide_preview(self, event=None):
        if self.popup:
            self.popup.destroy()
        self.popup = self.hover = None

    def preview(self, event):
        slot = self.slots.identify_row(event.y)
        if slot == self.hover:
            return
        self.hide_preview()
        item = self.data[self.plan.get()][0].get(slot)
        if not item:
            return
        self.hover = slot
        popup = self.popup = tk.Toplevel(self.root)
        popup.overrideredirect(True)
        popup.attributes("-topmost", True)
        tk.Label(popup, text=item["name"] + "\n" + item["stats"], justify="left",
                 bg="#143447", fg="white", padx=12, pady=8).pack()
        popup.update_idletasks()
        y = min(event.y_root, popup.winfo_screenheight() - popup.winfo_reqheight())
        popup.geometry(f"+{event.x_root+18}+{max(0,y)}")

    def show_detail(self, text):
        self.detail.config(state="normal")
        self.detail.delete("1.0", "end")
        self.detail.insert("end", text)
        self.detail.config(state="disabled")

    def source(self, event):
        if not self.totals.selection():
            return
        attr = self.totals.selection()[0]
        lines = []
        for name in self.order:
            items, parts, _ = self.data[name]
            sources = [f"{s}·{items[s]['name']} " + "、".join(parts[s][attr])
                       for s in SLOTS if attr in parts.get(s, {})]
            lines.append(f"{name}  " + ("  /  ".join(sources) or "无此属性"))
        self.show_detail("\n".join(lines))

    def manual(self):
        self.edit(dict(slot=self.slot(), name="", stats="", notes=""))

    def edit_selected(self):
        slot, plan = self.slot(), self.plan.get()
        if slot not in self.data[plan][0]:
            return self.manual()
        origin = plan if slot in self.plans[plan] else BASE
        self.edit(self.plans[origin][slot], self.db.picture(self.role.get(), origin, slot), True)

    def edit(self, item, picture=None, fixed=False):
        self.hide_preview()
        role, plan = self.role.get(), self.plan.get()
        win = tk.Toplevel(self.root)
        win.title(f"{role}  /  {plan} · 核对装备")
        win.transient(self.root.winfo_toplevel())
        if picture:
            image = Image.open(BytesIO(picture)).convert("RGB")
            image.thumbnail((410, 480))
            buf = BytesIO()
            image.save(buf, format="PPM")
            win.photo = tk.PhotoImage(master=win, data=buf.getvalue(), format="PPM")
            ttk.Label(win, image=win.photo).pack(side="left")
        form = ttk.Frame(win, padding=12)
        form.pack(side="left", fill="both", expand=True)
        ttk.Label(form, text=f"保存到「{plan}」 · 请对照原图核对漏项和数字", foreground="#08766e").pack(anchor="w")
        row = ttk.Frame(form)
        row.pack(fill="x", pady=5)
        slot = slot_picker(row, item["slot"], fixed)
        name = ttk.Entry(row, width=24)
        name.pack(side="left")
        name.insert(0, item["name"])
        ttk.Label(form, text="常驻属性（可同一行输入多项，如 速度 +1.5 气血 +10）").pack(anchor="w")
        stats = attribute_editor(form, item["stats"])
        stats.pack(fill="both", expand=True)
        ttk.Label(form, text="备注 / 原始识别（临时符、套装及条件效果不计入总值）").pack(anchor="w")
        notes = tk.Text(form, width=48, height=6)
        notes.pack(fill="both", expand=True)
        notes.insert("end", item["notes"])
        def save():
            data = dict(slot=slot.get(), name=name.get().strip(), stats=stats.get("1.0", "end-1c"),
                        notes=notes.get("1.0", "end-1c"))
            if not fixed and slot.get() in self.plans[plan] and not messagebox.askyesno(
                    "替换装备", f"覆盖「{plan}」已有的{slot.get()}？", parent=win):
                return
            try:
                self.db.save(role, plan, data, picture)
            except (ValueError, sqlite3.Error) as exc:
                messagebox.showerror("无法保存", str(exc), parent=win)
                return
            win.destroy()
            self.refresh()
            self.slots.selection_set(data["slot"])
            self.status.set(f"已保存到 {role} · {plan} · {data['slot']}")
        controls = ttk.Frame(form)
        controls.pack(pady=6)
        action(controls, "确认保存", save)
        action(controls, "取消此件", win.destroy)
        win.bind("<Escape>", lambda _: win.destroy())
        center_dialog(win, self.root)
        win.grab_set()
        win.wait_window()

    def files(self):
        if self.busy:
            return
        paths = filedialog.askopenfilenames(parent=self.root, filetypes=[("装备截图", "*.png *.jpg *.jpeg *.bmp")])
        if paths:
            self.read(list(paths))

    def read(self, inputs):
        self.busy = True
        role, plan = self.role.get(), self.plan.get()
        events = Queue()
        failed = []
        def worker():
            try:
                src = inputs.pop(0)
                image = src if isinstance(src, Image.Image) else Image.open(src)
                with image:
                    buf = BytesIO()
                    image.save(buf, format="PNG")
                    if self.engine is None:
                        self.engine = create_engine()
                    events.put((scan(image, self.engine), buf.getvalue()))
            except Exception as exc:
                events.put((None, str(exc)))
        def start():
            self.status.set(f"正在识别到 {role} · {plan}，剩余 {len(inputs)} 件…")
            Thread(target=worker, daemon=True).start()
            self.root.after(80, finish)
        def finish():
            if events.empty():
                self.root.after(80, finish)
                return
            data, payload = events.get()
            if (role, plan) != (self.role.get(), self.plan.get()):
                self.status.set("录入目标已改变，已取消剩余识别。")
                self.busy = False
                return
            if data is None:
                failed.append(str(payload))
            else:
                self.status.set("请核对装备，取消则跳过此件。")
                self.edit(data, payload)
            if inputs:
                start()
            else:
                self.busy = False
                self.status.set(f"{len(failed)} 件识别失败：{failed[-1]}" if failed else
                                "录入结束。请检查左侧部位及右侧属性。")
        start()

    def poll(self):
        self.timer = None
        if not self.active:
            return
        down = watch.s_down()
        pressed = down and not self.down
        self.down = down
        try:
            if (not self.guard.market_blocked(pressed) and pressed and not self.busy
                    and not self.root.grab_current()):
                program = watch.window_program()
                if program and watch.can_capture(program, None):
                    frame, box = select_area(self.root, "框选一件装备的完整详情，右键或 Esc 取消。")
                    if box and self.active:
                        self.read([frame.crop(box)])
        except (OSError, tk.TclError, RuntimeError) as exc:
            self.status.set(f"截图失败：{exc}")
        if self.active:
            self.timer = self.root.after(60, self.poll)

    def enter(self):
        self.active = True
        self.down = watch.s_down()
        self.poll()

    def leave(self):
        if self.busy:
            self.status.set("请等待识别完成并核对装备。")
            return False
        self.hide_preview()
        self.active = False
        if self.timer:
            self.root.after_cancel(self.timer)
            self.timer = None
        return True
