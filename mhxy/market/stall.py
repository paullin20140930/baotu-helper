"""Read the player's grid without adding it to market observations."""
import tkinter as tk
from collections import defaultdict

import cv2
import numpy as np

from ..ocr import create_engine
from .report import money, summaries
from .scan import correct_name

ALIASES = {f"{element}吸收": f"{element}属性吸收" for element in "水火雷土"}


def inventory_region(image):
    """Find the light inventory rectangle, excluding the optional page tab."""
    gray = cv2.cvtColor(np.asarray(image.convert("RGB")), cv2.COLOR_RGB2GRAY)
    mask = cv2.morphologyEx((gray > 85).astype(np.uint8), cv2.MORPH_CLOSE,
                            np.ones((3, 3), np.uint8))
    candidates = []
    for rect in cv2.connectedComponentsWithStats(mask)[2][1:]:
        x, y, width, height, area = map(int, rect)
        if height < 120 or not 1.20 <= width/height <= 1.40 or area < width*height*.55:
            continue
        # Height determines the pitch even when a page number touches the grid.
        pitch = (height + 1) / 4
        grid = gray[y:y+height, x:x+round(5*pitch)-1]

        def dividers(pixels, count):
            # Internal grid lines run almost uninterrupted across the panel.
            dark = (pixels < 135).mean(axis=0)
            return sum(dark[round(i*pitch)-3:round(i*pitch)+2].max() > .75
                       for i in range(1, count))

        lines = dividers(grid, 5) + dividers(grid.T, 4)
        if lines >= 6:
            left, top = max(0, x-1), max(0, y-1)
            candidates.append((lines, area, (left, top, left+round(5*pitch), top+height+1)))
    if candidates:
        return image.crop(max(candidates)[2])
    width, height = image.size
    if width >= 150 and height >= 120 and 1.16 <= width/height <= 1.34:
        return image
    raise ValueError("未找到物品栏，请框选整个摊位窗口或完整的 5×4 物品格")


def classify(tile):
    """Classify overlays before reading text. Use both the tick and the grey icon."""
    r, g, b = tile.astype(np.int16).transpose(2, 0, 1)
    green = (g-r > 45) & (g-b > 45) & (g > 125)
    white = (r > 210) & (g > 210) & (b > 200)
    grey = (g < 150) & (abs(r-g) < 20) & (abs(b-g) < 20)
    if (green[:24, 26:].sum() >= 175 and white[:14, 36:].sum() >= 10
            and grey[10:43, 7:41].sum() >= 100):
        return "已上架"
    y, x = np.indices(g.shape)
    radius = np.hypot(x-25, y-23)
    red = (r > 110) & (r-g > 45) & (r-b > 30)
    if (red[(radius > 17) & (radius < 22)].mean() > .34
            and red[(radius < 16) & (abs(x+y-48) < 4)].mean() > .50):
        return "不可上架"
    if (g[4:47, 4:47] < 130).sum() < 30 and g[4:47, 4:47].mean() > 150:
        return "空格"
    return ""


def read_inventory(image, engine=None):
    image = inventory_region(image)
    width, height = image.size
    names, states = [], []
    pixels = np.asarray(image.convert("RGB").resize((255, 204)))
    for i in range(20):
        row, col = divmod(i, 5)
        tile = pixels[row*51:(row+1)*51, col*51:(col+1)*51]
        state = classify(tile)
        states.append(state)
        if state:
            names.append("")
            continue
        box = (round(col*width/5), round((row+.68)*height/4),
               round((col+1)*width/5), round((row+1)*height/4))
        label = image.crop(box).resize((204, 64))
        engine = engine or create_engine()
        result, _ = engine(label, use_det=False, use_cls=False)
        name = ""
        if result and result[0][1] >= .70:
            text = correct_name(result[0][0].strip())
            if text and all("一" <= c <= "鿿" for c in text):
                name = ALIASES.get(text, text)
        names.append(name)
    return names, states


def read_grid(image, engine=None):
    return read_inventory(image, engine)[0]


def prices(entries, rules):
    raw = defaultdict(list)
    for side, name, price in entries:
        if side == "sell":
            raw[name].append(price)
    result = {}
    for name, action, sell, buy, best, _, target, sellers, buyers in summaries(entries, *rules):
        low = min(raw[name], default=None)
        lowest = f"{low:,}（{money(low)}）" if low else "暂无"
        short = money(low) if low is not None else "—"
        color = "#71e3ba" if low is not None else "#c6d4de"
        detail = (f"{name}    {action}\n最低摆摊价  {lowest}\n"
                  f"建议摆摊价  {target or '—'}    最高求购  {best or '—'}\n"
                  f"出售 {sellers} 人  {sell}\n求购 {buyers} 人  {buy}")
        result[name] = (short, color, detail)
    return result


class StallPanel:
    def __init__(self, root, close):
        self.window = win = tk.Toplevel(root)
        win.title("我的摊位 · 悬停查价")
        win.attributes("-topmost", True)
        win.configure(bg="#132f40")
        win.geometry("+18+90")
        win.resizable(False, False)
        win.protocol("WM_DELETE_WINDOW", close)
        self.title = tk.Label(win, bg="#132f40", fg="white", pady=6)
        self.title.pack()
        grid = tk.Frame(win, bg="#132f40")
        grid.pack(padx=5)
        self.cells = []
        for i in range(20):
            cell = tk.Label(grid, width=11, height=2, font=("Microsoft YaHei UI", 10),
                            bg="#204459", fg="white", relief="flat", pady=5)
            cell.grid(row=i//5, column=i%5, padx=1, pady=1)
            cell.bind("<Enter>", lambda event, index=i: self.hover(index))
            cell.bind("<Leave>", lambda event, index=i: self.hover(None))
            self.cells.append(cell)
        self.detail = tk.Label(win, bg="#132f40", fg="white", justify="left", anchor="nw",
                               width=52, height=7, wraplength=400, padx=8, pady=6)
        self.detail.pack(fill="x")
        self.names = [""]*20
        self.states = [""] * 20
        self.selected = None
        self.update({}, "等待框选")

    def update(self, quotes, title):
        self.title.configure(text=title)
        self.details = []
        for cell, name, state in zip(self.cells, self.names, self.states):
            if state or not name:
                cell.configure(text=state if state and state != "空格" else "—", fg="#a4b8c4")
                self.details.append(state + " · 已跳过查价" if state else "")
                continue
            price, color, detail = quotes.get(name, ("—", "#c6d4de",
                f"{name} · 暂无报价" if name else "空格或名称未识别"))
            cell.configure(text=f"{name or '—'}\n{price}", fg=color)
            self.details.append(detail)
        self.hover(self.selected)

    def hover(self, index):
        if self.selected is not None:
            self.cells[self.selected].configure(bg="#204459")
        self.selected = index
        if index is not None:
            self.cells[index].configure(bg="#116b68")
            self.detail.configure(text=self.details[index])
        else:
            self.detail.configure(text="格子显示最低摆摊价，— 表示暂无卖家报价。\n"
                                  "悬停查看建议价、最高求购和报价分布。\n"
                                  "换页或物品位置变化后，再按大写 S 框选。")
