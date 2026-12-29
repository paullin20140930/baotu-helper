"""从每个“单价”标签向上找名称、向右找数字，避免读到图标数量。"""
import re
from dataclasses import dataclass
from statistics import median

import numpy as np
from PIL import Image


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
    if max(green, red) < max(8, r.size * .05):
        return None
    amount = int(price.value)
    if green > 2 * red and not 100_000 <= amount < 1_000_000:
        return "绿色价格应为10万至不足100万"
    if red > 2 * green and not 1_000_000 <= amount < 10_000_000:
        return "红色价格应为100万至不足1000万"
    return None


def parse(image, result, engine, kind="auto"):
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
    entries, warnings = [], []
    for index, label in enumerate(labels, 1):
        names = [w for w in words if abs(w.x - label.x) < 10 * scale
                 and 15 * scale < label.y - w.y < 35 * scale]
        prices = [w for w in words if 26 * scale < w.x - label.x < 72 * scale
                  and abs(w.y - label.y) < 9 * scale and w.value.isdecimal()]
        name = names[0] if len(names) == 1 else None
        if not names:
            name = read_name(engine, image, label, scale)
        price = prices[0] if len(prices) == 1 else None
        mismatch = price_warning(image, price, scale) if price and image is not None else None
        if (mismatch or not name or not price or min(name.score, price.score) < .92
                or not re.fullmatch(r"[\u4e00-\u9fff]+", name.value)
                or name.width > (len(name.value) * 17 + 9) * scale
                or int(price.value) <= 0):
            warnings.append(f"第{index}格 {name.value if name else '?'} "
                            f"{price.value if price else '?'}（{mismatch or '名称或价格不确定'}）")
            continue
        entries.append((kind, name.value, int(price.value)))
    return entries, warnings


def scan(path, engine, kind="auto"):
    with Image.open(path) as source:
        image = source.convert("RGB")
    result, _ = engine(str(path))
    return parse(image, result, engine, kind)
