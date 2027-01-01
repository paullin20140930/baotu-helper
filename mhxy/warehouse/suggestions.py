"""Local inventory suggestions that never replace free text without selection."""
import tkinter as tk
from tkinter import ttk

from ..text_search import rank
from ..dialogs import center_dialog


def suggestions(values, text, limit=6):
    needle = text.strip().casefold()
    prefixes, others = [], []
    for value in dict.fromkeys(values):
        score = rank(value, needle)
        if score < 2:
            (prefixes if score == 0 else others).append(value)
    matches = prefixes + others
    return matches[:limit]


class SuggestEntry(ttk.Entry):
    def __init__(self, parent, variable, choices, submit=None, inline=False, **kwargs):
        super().__init__(parent, textvariable=variable, **kwargs)
        self.variable, self.choices, self.submit = variable, choices, submit
        self.values = None
        self.inline = inline
        self.chosen = False
        self.menu = tk.Listbox(parent if inline else self.winfo_toplevel(), exportselection=False, takefocus=False,
                               activestyle="none", selectbackground="#1769c2" if inline else "#08766e",
                               selectforeground="white", font=("Microsoft YaHei UI", 10))
        self.menu.bind("<Button-1>", self.choose_mouse)
        self.bind("<Down>", lambda e: self.move(1))
        self.bind("<Up>", lambda e: self.move(-1))
        self.bind("<Return>", self.accept)
        self.bind("<Escape>", self.dismiss)
        self.bind("<FocusOut>", self.blur)
        self.bind("<Unmap>", self.hide)
        self.bind("<ButtonRelease-1>", lambda e: self.show())
        self.trace_id = variable.trace_add("write", self.changed)
        self.bind("<Destroy>", self.cleanup)

    def cleanup(self, event):
        self.variable.trace_remove("write", self.trace_id)
        if self.menu.winfo_exists():
            self.menu.destroy()

    def changed(self, *args):
        self.chosen = False
        if self.inline or self.focus_get() == self:
            self.show()

    def show(self):
        self.hide()
        if not self.winfo_ismapped() or self.instate(["disabled"]):
            return
        if self.values is None:
            self.values = self.choices()
        values = suggestions(self.values, self.variable.get(), None if self.inline else 6)
        self.menu.delete(0, "end")
        if not values:
            return
        self.menu.insert("end", *values)
        if self.inline:
            self.menu.yview_moveto(0)
            return
        self.menu.configure(height=len(values))
        self.menu.place(in_=self, x=0, rely=1, width=max(180, self.winfo_width()))
        self.menu.lift()

    def hide(self, event=None):
        if not self.inline:
            self.menu.place_forget()

    def blur(self, event):
        self.values = None
        self.hide()

    def dismiss(self, event):
        if not self.inline and self.menu.winfo_manager():
            self.hide()
            return "break"

    def move(self, step):
        self.chosen = False
        if not self.menu.winfo_manager():
            self.show()
        if self.menu.winfo_manager() and self.menu.size():
            selected = self.menu.curselection()
            index = (selected[0] + step) % self.menu.size() if selected else (0 if step > 0 else self.menu.size()-1)
            self.menu.selection_clear(0, "end")
            self.menu.selection_set(index)
            self.menu.see(index)
        return "break"

    def choose_mouse(self, event):
        if self.menu.size():
            index = self.menu.nearest(event.y)
            rect = self.menu.bbox(index)
            if rect and rect[1] <= event.y < rect[1] + rect[3]:
                if (self.inline and self.chosen and self.menu.curselection() == (index,)
                        and self.submit):
                    self.submit()
                else:
                    self.choose(index)
        return "break"

    def choose(self, index):
        name = self.menu.get(index)
        self.variable.set(name)
        if self.inline:
            # The variable trace rebuilds the filtered list before set() returns.
            selected = self.menu.get(0, "end").index(name)
            self.menu.selection_set(selected)
            self.menu.see(selected)
            self.chosen = True
        self.icursor("end")
        self.hide()

    def accept(self, event):
        if not self.chosen and self.menu.winfo_manager() and self.menu.curselection():
            self.choose(self.menu.curselection()[0])
        else:
            self.hide()
            if self.submit:
                self.submit()
        return "break"


def ask_item(parent, title, prompt, choices, initial=""):
    dialog = tk.Toplevel(parent)
    dialog.title(title)
    dialog.transient(parent.winfo_toplevel())
    body = ttk.Frame(dialog, padding=16)
    body.pack(fill="both", expand=True)
    ttk.Label(body, text=prompt, wraplength=410).pack(anchor="w", pady=(0, 8))
    value = tk.StringVar(dialog, initial)
    result = None

    def save():
        nonlocal result
        name = value.get().strip()
        if name and name != "未知物品":
            result = name
            dialog.destroy()
        else:
            hint.configure(text="请输入有效物品名，不能使用「未知物品」。")
            entry.focus_set()

    entry = SuggestEntry(body, value, choices, save, inline=True, width=42)
    entry.pack(fill="x")
    entry.bind("<Map>", lambda e: entry.show())
    hint = ttk.Label(body, text="点选名称，再点同一项确认。也可直接输入新名称。")
    hint.pack(anchor="w", pady=8)
    results = ttk.Frame(body)
    results.pack(fill="x", pady=(0, 12))
    scroll = ttk.Scrollbar(results, command=entry.menu.yview)
    scroll.pack(side="right", fill="y")
    entry.menu.configure(height=6, yscrollcommand=scroll.set)
    entry.menu.pack(in_=results, fill="x", expand=True)
    entry.menu.lift()
    ttk.Button(body, text="取消", command=dialog.destroy).pack(side="right")
    ttk.Button(body, text="确认", command=save).pack(side="right", padx=(0, 8))
    dialog.bind("<Escape>", lambda e: dialog.destroy())
    center_dialog(dialog, parent)
    dialog.grab_set()
    entry.focus_set()
    entry.selection_range(0, "end")
    dialog.wait_window()
    return result
