"""从每个“单价”标签向上找名称、向右找数字，避免读到图标数量。"""
import re
from dataclasses import dataclass
from statistics import median

import numpy as np
from PIL import Image, ImageOps
from .grid import locate


@dataclass(frozen=True)
class Text:
    x: float
    y: float
    width: float
    value: str
    score: float


def boxes(result):
    for points, value, score in result or []:
        xs, ys = zip(*points)
        yield Text(min(xs), sum(ys) / len(ys), max(xs) - min(xs),
                   value.strip(), score)


def read_name(engine, image, anchor, scale):
    # 单字名称偶尔没有检测框，放大名称行再检测。
    x, y = anchor.x, anchor.y
    crop = image.crop((x, y - 36 * scale, x + 89 * scale, y - 14 * scale))
    crop = crop.resize((267, 66))
    result, _ = engine(crop, use_cls=False)
    candidates = list(boxes(result))
    if len(candidates) == 1:
        word = candidates[0]
        return Text(x, y, word.width * scale / 3, word.value, word.score)


def price_warning(image, price, scale):
    """只检查数字框内的主色。颜色能确定位数，无法确定缺失的数字。"""
    radius = 7 * scale
    crop = image.crop((price.x, price.y - radius,
                       price.x + price.width, price.y + radius))
    r, g, b = np.asarray(crop, dtype=np.int16).T
    green = np.count_nonzero(g - np.maximum(r, b) > 20)
    red = np.count_nonzero(r - np.maximum(g, b) > 20)
    blue = np.count_nonzero(b - np.maximum(r, g) > 45)
    if blue > max(8, r.size * .05, green * 2, red * 2) and not 10000 <= int(price.value) < 100000:
        return "蓝色价格应为1万至不足10万"
    if max(green, red) < max(8, r.size * .05):
        return None
    amount = int(price.value)
    if green > 2 * red and not 100_000 <= amount < 1_000_000:
        return "绿色价格应为10万至不足100万"
    if red > 2 * green and not 1_000_000 <= amount < 10_000_000:
        return "红色价格应为100万至不足1000万"
    return None


class Review(str):
    """Keep a small preview and editable fields alongside the printable warning."""
    def __new__(cls, message, kind, name, price, preview):
        item = super().__new__(cls, message)
        item.fields = ("出售" if kind == "sell" else "求购", name, price)
        item.preview = preview
        return item


def retry_price(engine, image, x, y, width):
    crop = image.crop((x+2, y+1, x+width-2, y+17))
    crop = ImageOps.autocontrast(crop.convert("L")).resize((crop.width*4, 64))
    result, _ = engine(crop.convert("RGB"), use_det=False, use_cls=False)
    if result:
        value, score = result[0]
        if value.isdecimal():
            return Text(x, y+9, width, value, score)


def parse(image, result, engine, kind="auto", grid=None):
    words = list(boxes(result))
    labels = [w for w in words if w.value == "单价"]
    if not labels:
        return [], ["未找到单价标签"]
    if kind == "auto":
        if any("收购" in w.value or "求购" in w.value for w in words):
            kind = "buy"
        elif any("切换模式" in w.value for w in words) or (
                max(w.x for w in labels) - min(w.x for w in labels)
                > 10 * median(w.width for w in labels)):
            kind = "sell"
        else:
            return [], ["摊位类型不明，请用 --kind buy 或 --kind sell 指定"]
    scale = median(w.width for w in labels) / (31 if kind == "buy" else 27)
    if grid:
        scale = 1
        offset = 30 if kind == "buy" else 26
        labels = [Text(x-offset, y+9, offset, "单价", 1) for x,y in grid]
    entries, warnings = [], []
    for index, label in enumerate(labels, 1):
        names = [w for w in words if abs(w.x - label.x) < 10 * scale
                 and 15 * scale < label.y - w.y < 35 * scale]
        prices = [w for w in words if 26 * scale < w.x - label.x < 72 * scale
                  and abs(w.y - label.y) < 9 * scale and w.value.isdecimal()]
        name = names[0] if len(names) == 1 else None
        if not names and engine:
            name = read_name(engine, image, label, scale)
        price = prices[0] if len(prices) == 1 else None
        mismatch = price_warning(image, price, scale) if price and image is not None else None
        if grid and (not price or price.score < .92 or mismatch):
            x, y = grid[index-1]
            other = retry_price(engine, image, x, y, 70 if kind == "buy" else 63)
            if other and other.score >= .92 and not price_warning(image, other, 1):
                if price and not mismatch and price.value != other.value:
                    mismatch = "两次价格识别不一致"
                else:
                    price, mismatch = other, None
        if name and name.value == "士属性吸收":
            name = Text(name.x, name.y, name.width, "土属性吸收", name.score)
        if (mismatch or not name or not price or min(name.score, price.score) < .92
                or not re.fullmatch(r"(?:[\u4e00-\u9fff]+|[1-9][0-9]{1,2}级珍珠)", name.value)
                or name.width > (len(name.value) * 17 + 9) * scale
                or int(price.value) <= 0):
            n, p = name.value if name else "", price.value if price else ""
            msg = f"第{index}格 {n or '?'} {p or '?'}（{mismatch or '名称或价格不确定'}）"
            x, y = label.x, label.y
            preview = image.crop((x-58*scale, y-40*scale, x+101*scale, y+13*scale)) if image else None
            warnings.append(Review(msg, kind, n, p, preview))
            continue
        entries.append((kind, name.value, int(price.value)))
    return entries, warnings


def scan(path, engine, kind="auto"):
    with Image.open(path) as source:
        image = source.convert("RGB")
    located = locate(image)
    if located:
        crop, side, grid = located
        result, _ = engine(crop)
        if kind in ("auto", side) and any(w.value == "单价" for w in boxes(result)):
            return parse(crop, result, engine, side, grid)
    result, _ = engine(str(path))
    return parse(image, result, engine, kind)
