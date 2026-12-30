"""Shared navigation and home shortcuts for the Tk desktop."""
import tkinter as tk

FONT = "Microsoft YaHei UI"
INK = "#143447"
FEATURES = {
    "打图": ("扫描藏宝图，整理包裹", "#08766e", "#e0f5ef"),
    "摆摊": ("采集报价，查看行情", "#2564a0", "#e6f0fc"),
    "装备": ("管理装备，对比换装", "#6351a8", "#efeafe"),
    "天地": ("天罡、地煞与星宿提醒", "#a95d16", "#fff0d9"),
    "梦魇夜叉": ("查看刷新地点与提醒", "#98466f", "#fbe8f2"),
    "快捷键": ("管理战斗和组队按键", "#37617b", "#e5f1f6"),
}


def draw_icon(canvas, name, color):
    def line(*coords, **opts):
        canvas.create_line(*coords, fill=color, width=2, capstyle="round", joinstyle="round", **opts)

    if name == "打图":
        line(5, 10, 14, 7, 24, 11, 33, 8, 33, 28, 24, 31, 14, 27, 5, 30, 5, 10)
        line(14, 7, 14, 27)
        line(24, 11, 24, 31)
    elif name == "摆摊":
        line(8, 19, 8, 31, 30, 31, 30, 19)
        line(5, 15, 9, 7, 29, 7, 33, 15, 5, 15)
        for x in (5, 12, 19, 26):
            canvas.create_arc(x, 11, x+7, 19, start=180, extent=180,
                              style="arc", outline=color, width=2)
        line(15, 31, 15, 23, 23, 23, 23, 31)
    elif name == "装备":
        line(19, 5, 31, 9, 30, 22, 26, 28, 19, 33, 12, 28, 8, 22, 7, 9, 19, 5)
        line(13, 18, 17, 22, 25, 14)
    elif name == "天地":
        points = [(6, 25), (15, 13), (24, 24), (32, 8)]
        line(*[v for pair in points for v in pair])
        for x, y in points:
            canvas.create_oval(x-3, y-3, x+3, y+3, outline=color, width=2, fill=canvas["bg"])
    elif name == "梦魇夜叉":
        line(21, 6, 7, 8, 3, 24, 15, 35, 30, 31, 33, 22, 24, 28, 12, 18, 21, 6,
             smooth=True)
        line(28, 6, 28, 14)
        line(24, 10, 32, 10)
    else:
        canvas.create_rectangle(4, 9, 34, 29, width=2, outline=color)
        for x in range(9, 31, 5):
            for y in (14, 19):
                line(x, y, x+1, y)
        line(13, 24, 25, 24)


def activate(widget, command):
    widget.configure(cursor="hand2", takefocus=True)
    widget.bind("<ButtonRelease-1>", lambda _: command())
    for key in ("<Return>", "<space>"):
        widget.bind(key, lambda _: command())


class Navigation:
    def __init__(self, root, show):
        bar = tk.Frame(root, bg=INK, padx=14)
        bar.pack(fill="x")
        tk.Label(bar, text="梦幻助手", bg=INK, fg="white", font=(FONT, 15, "bold")
                 ).grid(row=0, column=0, padx=(4, 18), pady=9)
        self.tabs = {}
        self.current = None
        for index, name in enumerate(("首页", *FEATURES), 1):
            bar.columnconfigure(index, weight=1, uniform="tabs")
            tab = tk.Label(bar, text=name, font=(FONT, 11, "bold"), bg=INK, fg="#cee0eb",
                           highlightthickness=1, highlightcolor="#8ae4d0", highlightbackground=INK)
            tab.grid(row=0, column=index, sticky="nsew")
            mark = tk.Frame(bar, height=3, bg=INK)
            mark.grid(row=1, column=index, sticky="ew")
            self.tabs[name] = tab, mark
            activate(tab, lambda n=name: show(n))
            tab.bind("<Enter>", lambda _, n=name: self.paint(n, True))
            tab.bind("<Leave>", lambda _, n=name: self.paint(n))

    def paint(self, name, hover=False):
        tab, mark = self.tabs[name]
        current = self.current == name
        bg = "#224e60" if current else "#1d4255" if hover else INK
        tab.configure(bg=bg, highlightbackground=bg, fg="white" if current or hover else "#cee0eb")
        mark.configure(bg="#62dbc0" if current else INK)

    def select(self, name):
        self.current = name
        for n in self.tabs:
            self.paint(n)


class FeatureCard(tk.Frame):
    def __init__(self, parent, name, command):
        description, color, tint = FEATURES[name]
        super().__init__(parent, bg="white", highlightthickness=1, highlightbackground="#d9e4ed",
                         highlightcolor=color, padx=14, pady=10)
        self.columnconfigure(1, weight=1)
        for row in (0, 1):
            self.rowconfigure(row, weight=1)
        icon = tk.Canvas(self, width=38, height=38, bg=tint, highlightthickness=0)
        icon.grid(row=0, column=0, rowspan=2, padx=(0, 12))
        draw_icon(icon, name, color)
        title = tk.Label(self, text=name, bg="white", fg=INK, font=(FONT, 14, "bold"))
        title.grid(row=0, column=1, sticky="sw")
        desc = tk.Label(self, text=description, bg="white", fg="#526b7e", font=(FONT, 10))
        desc.grid(row=1, column=1, sticky="nw")
        arrow = tk.Label(self, text="›", fg=color, bg="white", font=(FONT, 17))
        arrow.grid(row=0, column=2, rowspan=2)
        activate(self, command)
        for child in self.winfo_children():
            child.configure(cursor="hand2")
            child.bind("<ButtonRelease-1>", lambda _: command())

        def highlight(on):
            bg = "#f7fbfe" if on else "white"
            self.configure(bg=bg, highlightbackground=color if on else "#d9e4ed")
            for widget in (title, desc, arrow):
                widget.configure(bg=bg)

        self.bind("<Enter>", lambda _: highlight(True))
        self.bind("<Leave>", lambda _: highlight(False))

        self.icon, self.desc, self.arrow = icon, desc, arrow

    def fit(self, width):
        narrow = width < 285
        self.configure(padx=7 if narrow else 14)
        self.icon.grid_configure(padx=(0, 5 if narrow else 12))
        if narrow:
            self.arrow.grid_remove()
        else:
            self.arrow.grid()
        self.desc.configure(wraplength=max(95, width - (73 if narrow else 115)))
