import ctypes
from collections import Counter
from ctypes import wintypes
import io
import os
from pathlib import Path
import numpy as np
from .automatic import AutoScan
import tkinter as tk
from tkinter import ttk
from ..dialogs import messagebox
from .catalog import ITEM_NAMES
from .search import Inventory, order
from .suggestions import SuggestEntry, ask_item
from PIL import Image, ImageTk
from ..capture import capture_region
from ..game import identity, caption
from .recognition import locate, cells, distance, selected_tab
from .store import Store

def stack_total(known, uncertain):
    if uncertain:
        return f"{known}+?" if known else "待核"
    return known


class Warehouse:
    def __init__(self, frame):
        self.frame=frame
        self.store=Store(Path(os.environ.get('APPDATA') or Path.home())/'MHXY'/'warehouse.sqlite3')
        self.running=False; self.job=None
        self.role=tk.StringVar(); self.status=tk.StringVar(value='仓库名可自定义。请完整显示下方页签，一键录入从当前仓开始。')
        self.query = tk.StringVar()
        self.unknown = tk.BooleanVar()
        self.summary = tk.StringVar()
        self.owner = None
        self.query_job = None
        self.last_query = ""
        self.before_search = set()
        self.index = Inventory()
        self.nodes, self.photos = {}, {}
        style=ttk.Style(frame)
        style.configure('Warehouse.Treeview',rowheight=48,font=('Microsoft YaHei',10))
        style.configure('Warehouse.Treeview.Heading',font=('Microsoft YaHei',10,'bold'))
        header=tk.Frame(frame,bg='#194e4c'); header.pack(fill='x',padx=12,pady=(12,6))
        tk.Label(header,text='仓库物品搜索',bg='#194e4c',fg='white',font=('Microsoft YaHei',16,'bold')).pack(side='left',padx=12,pady=10)
        self.overview = False
        self.columns_key = None
        self.view_button = ttk.Button(header, text="角色总览", command=self.toggle_overview)
        self.view_button.pack(side="left", padx=4)
        self.record_button = ttk.Button(header, text="展开录入", command=self.toggle_record)
        self.record_button.pack(side="left", padx=4)
        tk.Label(header,textvariable=self.status,bg='#194e4c',fg='white',wraplength=350).pack(side='right',padx=12)
        bar=ttk.Frame(frame); bar.pack(fill='x',padx=12,pady=6)
        style.configure("Warehouse.TEntry", padding=(10, 7))
        ttk.Label(bar, text="物品 / 分类 / 角色").pack(side="left")
        self.owner_box = ttk.Combobox(bar, state="readonly", width=13)
        self.owner_box.pack(side="right", padx=(8, 0))
        self.owner_box.bind("<<ComboboxSelected>>", self.select_owner)
        self.search = SuggestEntry(bar, self.query, lambda: self.index.choices,
                                   self.show_results, width=18, style="Warehouse.TEntry",
                                   font=("Microsoft YaHei", 13))
        self.search.pack(side="left", fill="x", expand=True, padx=5)
        ttk.Button(bar, text="清空", command=self.clear_search).pack(side="left")
        bar = ttk.Frame(frame)
        bar.pack(fill="x", padx=12, pady=(0, 4))
        ttk.Checkbutton(bar, text="仅未知物品", variable=self.unknown,
                        command=self.refresh).pack(side="left", padx=5)
        ttk.Button(bar, text="刷新", command=lambda: self.refresh(force=True)).pack(side="left")
        ttk.Button(bar, text="批量命名 / 合并", command=self.rename).pack(side="left", padx=4)
        ttk.Button(bar, text="单格纠错", command=self.correct).pack(side="left")
        self.expand_button = ttk.Button(bar, text="全部展开", command=lambda: self.set_expanded(True))
        self.collapse_button = ttk.Button(bar, text="全部折叠", command=lambda: self.set_expanded(False))
        self.expand_button.pack(side="left", padx=4)
        self.collapse_button.pack(side="left")
        self.record_panel = ttk.Frame(frame)
        self.record_open = False
        bar=ttk.Frame(self.record_panel); bar.pack(fill='x',padx=12,pady=6)
        ttk.Label(bar, text="角色名").pack(side="left")
        self.entry = SuggestEntry(bar, self.role, self.store.roles, width=17)
        self.entry.pack(side="left", padx=6)
        self.auto_button = ttk.Button(bar, text="一键录入", command=lambda: self.start(True))
        self.auto_button.pack(side="left", padx=3)
        self.start_button = ttk.Button(bar, text="手动录入", command=self.start)
        self.start_button.pack(side="left", padx=3)
        self.stop_button = ttk.Button(bar, text="结束录入", command=self.stop, state="disabled")
        self.stop_button.pack(side="left", padx=3)
        ttk.Label(bar, text="↓ 选历史角色，回车填入").pack(side="left", padx=8)
        self.progress=tk.StringVar(value='本轮尚未录入'); ttk.Label(self.record_panel,textvariable=self.progress).pack(anchor='w',padx=12)
        self.seen=set(); progress=ttk.Frame(self.record_panel); progress.pack(fill='x',padx=12,pady=6)
        self.tiles=[]
        for i in range(20):
            tile=tk.Label(progress,text=str(i+1),bg='#e5eceb',fg='#194e4c',width=3,pady=5)
            tile.grid(row=i//10,column=i%10,sticky='ew',padx=2,pady=2); progress.columnconfigure(i%10,weight=1); self.tiles.append(tile)
        footer = ttk.Frame(frame)
        footer.pack(side="bottom", fill="x", padx=12, pady=(0, 6))
        ttk.Label(footer, textvariable=self.summary).pack(side="left")
        ttk.Label(footer, text="Ctrl+F 查询   F2 命名/纠错   Ctrl+C 复制位置").pack(side="right")
        self.results = panel=ttk.Frame(frame); panel.pack(fill='both',expand=True,padx=12,pady=(0,12))
        self.tree=ttk.Treeview(panel,columns=('role','page','slot','count'),show='tree headings',selectmode='extended',style='Warehouse.Treeview')
        self.horizontal = ttk.Scrollbar(panel, orient="horizontal", command=self.tree.xview)
        self.tree.configure(xscrollcommand=self.horizontal.set)
        scroll=ttk.Scrollbar(panel,orient='vertical',command=self.tree.yview); self.tree.configure(yscrollcommand=scroll.set)
        scroll.pack(side='right',fill='y'); self.tree.pack(side='left',fill='both',expand=True)
        self.tree.tag_configure('category',background='#eaf3f1',foreground='#194e4c')
        self.tree.tag_configure("detail", foreground="#15394b", font=("Microsoft YaHei", 10, "bold"))
        self.tree.bind("<Escape>", self.escape_search)
        self.query.trace_add("write", self.queue_search)
        self.tree.event_add("<<WarehouseRename>>", "<F2>")
        self.tree.bind("<<WarehouseRename>>", lambda e: self.rename())
        self.tree.bind("<Return>", self.open_selection)
        self.tree.bind("<Control-c>", self.copy_locations)
        self.tree.bind("<Control-ButtonPress-1>", self.toggle_group_selection)
        self.tree.bind("<Shift-ButtonPress-1>", self.select_slot_range)
        self.tree.bind("<Double-1>", self.double_click)
        frame.winfo_toplevel().bind("<ButtonPress-1>", self.dismiss_suggestions, add="+")
        self.search.bind("<Escape>", self.escape_search)
        self.bind_search(frame)
        self.refresh()

    def toggle_record(self):
        if self.running:
            return
        self.record_open = not self.record_open
        if self.record_open:
            self.record_panel.pack(fill="x", before=self.results)
            self.entry.focus_set()
        else:
            self.entry.hide()
            self.record_panel.pack_forget()
            self.focus_search()
        self.record_button.configure(text="收起录入" if self.record_open else "展开录入")

    def enter(self):
        self.focus_search()

    def bind_search(self, widget):
        widget.bind("<Control-f>", self.focus_search)
        for child in widget.winfo_children():
            self.bind_search(child)

    def focus_search(self, event=None):
        self.search.focus_set()
        self.search.selection_range(0, "end")
        return "break"

    def escape_search(self, event):
        self.clear_search()
        return "break"

    def select_owner(self, event):
        i = self.owner_box.current()
        self.owner = self.roles[i-1] if i > 0 else None
        self.refresh()

    def clear_search(self):
        self.owner = None
        self.owner_box.current(0)
        self.unknown.set(False)
        self.query.set("")
        self.search.hide()
        self.refresh()
        self.focus_search()

    def queue_search(self, *args):
        if self.query_job is not None:
            self.frame.after_cancel(self.query_job)
        self.query_job = self.frame.after(120, self.refresh)

    def show_results(self):
        self.refresh()
        rows = self.tree.get_children()
        if rows:
            self.tree.focus_set()
            self.tree.focus(rows[0])
            self.tree.selection_set(rows[0])
            self.tree.see(rows[0])

    def dismiss_suggestions(self, event):
        for entry in (self.search, self.entry):
            if event.widget not in (entry, entry.menu):
                entry.hide()

    def toggle_group_selection(self, event):
        parent = self.tree.identify_row(event.y)
        if not parent.startswith("kind:"):
            return
        self.tree.focus_set()
        self.tree.focus(parent)
        selected = self.tree.selection()
        children = self.tree.get_children(parent)
        self.tree.selection_remove(*children)
        if parent in selected:
            self.tree.selection_remove(parent)
        else:
            self.tree.selection_add(parent)
        return "break"

    def select_slot_range(self, event):
        anchor = self.tree.focus()
        end = self.tree.identify_row(event.y)
        if anchor not in self.locations or end not in self.locations:
            return
        slots = [child for parent in self.tree.get_children() if self.tree.item(parent, "open")
                 for child in self.tree.get_children(parent)]
        if anchor in slots and end in slots:
            first, last = sorted((slots.index(anchor), slots.index(end)))
            self.tree.focus_set()
            self.tree.selection_set(*slots[first:last+1])
            return "break"

    def set_expanded(self, expanded):
        if self.overview:
            return
        parents = self.tree.get_children()
        for parent in parents:
            self.tree.item(parent, open=expanded)
        if not expanded:
            # Keep the selected groups, but never leave hidden slots selected.
            self.tree.selection_set(*(iid for iid in self.tree.selection() if iid in parents))
            focused = self.tree.focus()
            if focused in self.locations:
                self.tree.focus(self.tree.parent(focused))
        self.tree.yview_moveto(0)

    def toggle_overview(self, parent=None):
        self.overview = not self.overview
        self.view_button.configure(text="位置明细" if self.overview else "角色总览")
        for button in (self.expand_button, self.collapse_button):
            button.configure(state="disabled" if self.overview else "normal")
        self.refresh()
        if parent and parent in self.tree.get_children():
            self.tree.item(parent, open=True)
            self.tree.selection_set(parent)
            self.tree.focus(parent)
            self.tree.see(parent)

    def configure_columns(self):
        key = self.overview, self.visible_roles
        if key == self.columns_key:
            return
        self.columns_key = key
        details = [("role", "角色", 120), ("page", "仓库页", 85),
                   ("slot", "位置", 115), ("count", "数量", 82)]
        roles = [(f"owner{i}", name, max(82, len(name)*15+20))
                 for i, name in enumerate(self.visible_roles)]
        self.tree.configure(displaycolumns="#all")
        self.tree.configure(columns=[c[0] for c in details + roles])
        self.tree.heading("#0", text="物品（双击查看位置）" if self.overview else "物品（点击箭头展开位置）")
        self.tree.column("#0", width=200 if self.overview else 240, minwidth=160)
        for col, title, width in details + roles:
            self.tree.heading(col, text=title)
            self.tree.column(col, width=width, minwidth=width if col.startswith("owner") else 55,
                             anchor="center")
        visible = [details[-1]] + roles if self.overview else details
        self.tree.configure(displaycolumns=[c[0] for c in visible])
        self.tree.xview_moveto(0)
        if self.overview:
            self.horizontal.pack(side="bottom", fill="x", before=self.tree)
        else:
            self.horizontal.pack_forget()

    def open_selection(self, event):
        iid = self.tree.focus()
        if self.overview and iid:
            self.toggle_overview(iid)
            return "break"
        if iid in self.locations:
            self.tree.selection_set(iid)
            self.correct()
        elif iid:
            self.tree.item(iid, open=not self.tree.item(iid, "open"))
        return "break"

    def double_click(self, event):
        iid = self.tree.identify_row(event.y)
        if self.overview and iid:
            self.toggle_overview(iid)
            return "break"
        if iid in self.locations:
            self.tree.selection_set(iid)
            self.correct()
            return "break"

    def copy_locations(self, event):
        chosen = set(self.tree.selection())
        lines = []
        for iid, (role, page, slot, kind) in self.locations.items():
            parent = f"kind:{kind}"
            if iid in chosen or parent in chosen:
                name = self.tree.item(parent, "text")
                lines.append(f"{name} · {role} · 仓库{page} · {slot//5+1}行{slot%5+1}列")
        if lines:
            self.frame.clipboard_clear()
            self.frame.clipboard_append("\n".join(lines))
            self.status.set(f"已复制 {len(lines)} 个位置")
        return "break"

    def sync_inventory(self, changed=None):
        self.index.load(self.store.db, changed)
        self.roles = tuple(sorted({row[0] for group in self.index.groups.values()
                                   for row in group.rows.values()}, key=order))
        self.owner_box.configure(values=("全部角色",) + self.roles)
        if self.owner not in self.roles:
            self.owner = None
        self.owner_box.current(self.roles.index(self.owner)+1 if self.owner else 0)
        self.search.values = self.entry.values = None
        self.hints = {k: g.hint for k, g in self.index.groups.items() if g.hint}
        # Keep detached results and their Tk images alive across searches.
        photos = {}
        nodes = {}

        def put(iid, parent, text, icon, values, tag):
            model = (text, icon, values)
            nodes[iid] = model
            if icon and icon not in photos:
                photos[icon] = self.photos.get(icon) or ImageTk.PhotoImage(
                    Image.open(io.BytesIO(icon)).resize((36, 36)), master=self.frame)
            if self.nodes.get(iid) == model:
                return
            options = dict(text=text, image=photos.get(icon, ""), values=values, tags=(tag,))
            if iid in self.nodes:
                self.tree.item(iid, **options)
            else:
                self.tree.insert(parent, "end", iid=iid, **options)

        for kind, group in self.index.groups.items():
            if not group.rows:
                continue
            parent = f"kind:{kind}"
            label = group.name if group.name != "未知物品" else f"未知物品 #{kind}"
            if group.hint:
                label += " · 建议 " + group.hint
            put(parent, "", label, group.icon, ("", "", "", len(group.rows)), "category")
            for child, (role, page, slot, icon, item, qty, _) in group.rows.items():
                title = group.name if icon else "缺少原图"
                if item and item != group.name:
                    title += f"（原名{item}）"
                put(child, parent, title, icon,
                    (role, f"仓库 {page}", f"{slot//5+1} 行  {slot%5+1} 列", qty or "待核"), "detail")
        removed = self.nodes.keys() - nodes.keys()
        # Hidden children are detached from their parent in Tk.
        for prefix in ("slot:", "kind:"):
            obsolete = [iid for iid in removed if iid.startswith(prefix)]
            if obsolete:
                self.tree.delete(*obsolete)
        self.nodes, self.photos = nodes, photos

    def refresh(self, changed=None, force=False):
        if self.query_job is not None:
            self.frame.after_cancel(self.query_job)
            self.query_job = None
        query = self.query.get().strip()
        opened = {i for i in self.tree.get_children() if self.tree.item(i, "open")}
        if query and not self.last_query:
            self.before_search = opened
        if not query and self.last_query:
            opened = self.before_search
        expand = bool(query and query != self.last_query)
        selected = self.tree.selection()
        focused = self.tree.focus()
        if force or self.index.revision != self.store.db.total_changes:
            self.sync_inventory(changed)
        switching = self.columns_key is not None and self.columns_key[0] != self.overview
        if switching and self.overview:
            self.detail_open = opened
        elif switching:
            opened = self.detail_open if not query else set()
            expand = bool(query)
        self.visible_roles = (self.owner,) if self.owner else self.roles
        self.configure_columns()
        parents = []
        total = uncertain = 0
        self.locations = {}
        for kind, children in self.index.find(query, self.unknown.get(), self.owner):
            parent = f"kind:{kind}"
            parents.append(parent)
            displayed = () if self.overview else children
            if self.tree.get_children(parent) != displayed:
                self.tree.set_children(parent, *displayed)
            rows = self.index.groups[kind].rows
            counts = Counter()
            missing = set()
            for child in children:
                role, page, slot, _, _, qty, _ = rows[child]
                self.locations[child] = (role, page, slot, kind)
                counts[role] += qty or 0
                if qty is None:
                    missing.add(role)
                    uncertain += 1
            subtotal = sum(counts.values())
            total += subtotal
            values = (f"{len(counts)} 个角色", "", f"{len(children)} 格", stack_total(subtotal, missing))
            if self.overview:
                values += tuple(stack_total(counts[role], role in missing) if role in counts else "—"
                                for role in self.visible_roles)
            self.tree.item(parent, open=not self.overview and (expand or parent in opened), values=values)
        if self.tree.get_children() != tuple(parents):
            self.tree.set_children("", *parents)
        visible = set(parents) if self.overview else set(parents) | self.locations.keys()
        self.tree.selection_set(*[i for i in selected if i in visible])
        self.tree.focus(focused if focused in visible else "")
        if query != self.last_query:
            self.tree.yview_moveto(0)
        self.last_query = query
        owners = len({loc[0] for loc in self.locations.values()})
        units = f"{total}+? 件" if uncertain and total else ("数量待核" if uncertain else f"{total} 件")
        self.summary.set(f"{owners} 个角色 · {len(parents)} 类 · {len(self.locations)} 格 · {units}" if parents else
                         ("没有匹配项，试试清空查询" if query or self.owner or self.unknown.get() else "暂无库存，请先录入角色"))

    def naming_choices(self):
        return self.store.names() + ITEM_NAMES

    def item_name(self, kind):
        return self.store.db.execute("SELECT name FROM kinds WHERE id=?", (kind,)).fetchone()[0]

    def update_progress(self):
        for i,tile in enumerate(self.tiles,1):
            tile.configure(bg='#194e4c' if i in self.seen else '#e5eceb',fg='white' if i in self.seen else '#194e4c')
    def rename(self):
        selected = self.tree.selection()
        kinds = {int(iid.split(":")[1]) for iid in selected if iid.startswith("kind:")}
        slots = [self.locations[iid] for iid in selected if iid in self.locations
                 and self.locations[iid][3] not in kinds]
        if not kinds and len(slots) == 1:
            self.correct()
            return
        if not kinds and not slots:
            self.status.set("请先在列表中选择要命名的物品")
            return
        if slots:
            self.assign_slots(kinds, slots)
            return
        current = self.item_name(next(iter(kinds))) if len(kinds) == 1 else ""
        hint = self.hints.get(next(iter(kinds)), "") if current == "未知物品" else current
        name = ask_item(self.frame, "批量命名 / 合并", f"为选中的 {len(kinds)} 个类别命名，同名类别会合并。",
                        self.naming_choices, hint)
        if not name or not name.strip():return
        name = name.strip()
        existing = {row[0] for row in self.store.db.execute("SELECT id FROM kinds WHERE name=?", (name,))}
        if len(kinds | existing) > 1 and not messagebox.askyesno(
                "确认合并", f"将 {len(kinds | existing)} 个类别合并为「{name}」？所有角色都会受影响。",
                parent=self.frame):
            return
        try:
            self.store.rename_many(kinds, name)
        except ValueError as exc:
            messagebox.showerror("命名失败", str(exc), parent=self.frame)
        else:
            self.refresh(changed=kinds | existing)

    def assign_slots(self, kinds, slots):
        scope = f"{len(kinds)} 个完整类别和另外 " if kinds else ""
        name = ask_item(self.frame, "批量纠错", f"将{scope}{len(slots)} 个格子归入同一类别。",
                        self.naming_choices)
        if not name:
            return
        if kinds and not messagebox.askyesno(
                "确认批量修改", f"将 {scope}{len(slots)} 个格子归入「{name}」？"
                "完整类别涉及所有角色，额外格子可能在折叠的分类中。", parent=self.frame):
            return
        try:
            target = self.store.assign(kinds, [row[:3] for row in slots], name)
        except ValueError as exc:
            messagebox.showerror("纠错失败", str(exc), parent=self.frame)
        else:
            self.refresh(changed=kinds | {row[3] for row in slots} | {target})

    def correct(self):
        sel=self.tree.selection()
        if len(sel)!=1 or sel[0] not in self.locations:
            messagebox.showinfo('单格纠错','请展开物品并选择一个具体位置。',parent=self.frame);return
        role,page,slot,kind=self.locations[sel[0]]
        current = self.item_name(kind)
        name = ask_item(self.frame, "单格纠错 / 确认",
                        f"{role} · 仓库{page} · {slot//5+1}行{slot%5+1}列，当前为「{current}」",
                        self.naming_choices, "" if current == "未知物品" else current)
        if not name:return
        try:
            target = self.store.correct(role, page, slot, name)
        except ValueError as exc:
            messagebox.showerror("纠错失败", str(exc), parent=self.frame)
        else:
            self.refresh(changed={kind, target})

    def start(self, automatic=False):
        if self.running:return
        if not self.role.get().strip():
            self.status.set("请先输入角色名")
            self.entry.focus_set()
            return
        self.entry.hide()
        self.record_button.configure(state="disabled")
        self.start_button.configure(state="disabled")
        self.stop_button.configure(state="normal")
        self.auto_button.configure(state="disabled")
        self.running = True
        self.entry.configure(state="disabled")
        self.bound = self.previous = self.saved = None
        self.seen = set()
        self.update_progress()
        self.progress.set("本轮尚未录入")
        if automatic:
            self.status.set("3 秒内切回游戏，将鼠标手动移到仓库灰色区域，随后请勿移动。")
            self.job = self.frame.after(3000, self.begin_auto)
        else:
            self.status.set("切回该角色游戏，打开物品仓库并手动翻页。")
            self.tick()

    def begin_auto(self):
        self.auto = AutoScan()
        self.auto_tick()

    def auto_tick(self):
        self.job = None
        if not self.running:
            return
        def save(page, items):
            self.store.save(self.role.get().strip(), page, items)
            self.seen.add(page)
        try:
            reason = ("助手对话框已打开" if self.frame.grab_current() else
                      self.auto.tick(save))
        except Exception as exc:
            reason = "已中止：" + str(exc)
        for i, tile in enumerate(self.tiles, 1):
            if i in self.auto.visited:
                tile.configure(bg="#697b90" if i in self.auto.skipped else "#194e4c", fg="white")
        self.progress.set(f"已录入 {len(self.seen)} 页 · 空仓已录入 {len(self.auto.skipped)} 页 · 滚动 {self.auto.rolls} 次")
        if reason:
            self.auto.log(reason)
            self.stop()
            self.status.set(reason)
        else:
            self.status.set("正在自动录入，移动鼠标或切换窗口可中止。")
            self.job = self.frame.after(300, self.auto_tick)

    def stop(self):
        if self.running and self.seen:
            self.refresh()
        self.auto_button.configure(state="normal")
        self.record_button.configure(state="normal")
        self.start_button.configure(state="normal")
        self.stop_button.configure(state="disabled")
        self.running=False
        if self.job is not None:self.frame.after_cancel(self.job);self.job=None
        self.entry.configure(state='normal'); self.status.set('录入已停止')
    def leave(self):
        self.entry.hide()
        self.search.hide()
        self.stop()
        return True
    def tick(self):
        self.job=None
        if not self.running:return
        if self.frame.grab_current() is not None:
            self.job = self.frame.after(650, self.tick)
            return
        try:self.scan()
        except Exception as exc:self.status.set('扫描失败：'+str(exc));self.previous=None
        if self.running:self.job=self.frame.after(650,self.tick)
    def scan(self):
        user=ctypes.windll.user32; hwnd=user.GetForegroundWindow()
        if not identity(hwnd):self.previous=None;return
        key=(hwnd,caption(hwnd))
        if self.bound is not None and key!=self.bound:self.previous=None;self.status.set('游戏窗口或标题改变，请停止后重新选择角色');return
        rect=wintypes.RECT()
        if not user.GetWindowRect(wintypes.HWND(hwnd), ctypes.byref(rect)):
            self.previous = None
            return
        im=capture_region(rect.left,rect.top,rect.right,rect.bottom); origin=locate(im)
        if origin is None:self.previous=None;return
        x, y = origin
        point = wintypes.POINT()
        if (not user.GetCursorPos(ctypes.byref(point)) or
                (rect.left+x-10 <= point.x <= rect.left+x+263 and
                 rect.top+y-10 <= point.y <= rect.top+y+212)):
            self.previous = None
            return
        page = selected_tab(im, origin)
        if page is None:
            self.previous = None
            self.status.set("无法确认选中页签，已暂停写入。请完整显示仓库下方的页签。")
            return
        sig = np.asarray(im.crop((x, y, x+253, y+202)), dtype=np.int16)
        # Identical names and contents can occur on different pages.
        frame_key = (key, origin, page)
        prior, self.previous = self.previous, (frame_key, sig)
        if prior is None or prior[0] != frame_key or distance(sig, prior[1]) > 1.5:
            return
        if self.saved is not None and self.saved[0] == page and distance(sig, self.saved[1]) < 1.5:
            self.status.set(f"仓库{page}已录入，请继续翻页")
            return
        if user.GetForegroundWindow() != hwnd or caption(hwnd) != key[1]:
            self.previous = None
            return
        self.bound = key
        self.store.save(self.role.get().strip(), page, cells(im, origin))
        self.saved = (page, sig)
        self.seen.add(page)
        self.update_progress()
        self.progress.set('本轮 %d/20：'%len(self.seen)+'、'.join(map(str,sorted(self.seen))));self.status.set('已录入仓库%d，请继续翻页'%page);self.refresh()
