"""从每个“单价”标签向上找名称、向右找数字，避免读到图标数量。"""
import re
from dataclasses import dataclass
from statistics import median

import numpy as np
from PIL import Image, ImageOps
from .grid import locate


# Standard names checked against https://xyq.yzz.cn/special/zhsjn/
# Only substitute known OCR confusions when the resulting name is in the list.
COMMON_SKILLS = set("""
反击 反震 吸血 连击 飞行 夜战 隐身 感知 再生 冥思 驱鬼 毒 慧根 必杀 幸运
神迹 招架 永恒 敏捷 强力 防御 偷袭 精神集中 鬼魂术 神佑复生
雷属性吸收 土属性吸收 火属性吸收 水属性吸收 魔之心 法术连击 法术暴击 法术波动
""".split())
KNOWN = COMMON_SKILLS | {"高级" + skill for skill in COMMON_SKILLS} | set("""
雷击 落岩 水攻 烈火 奔雷咒 泰山压顶 水漫金山 地狱烈火 否定信仰 迟钝 合纵
盾气 遗志 进击必杀 进击法暴 法术抵抗 蓄势待发 雷击精通 落岩精通 水攻精通 烈火精通
土如意丹 木如意丹 火如意丹 金如意丹 水如意丹 超级金柳露 净瓶玉露 超级净瓶玉露
迅敏 连环 矫健 静岳 狂怒 撞击 灵光 擅咒 狙刺 任意高内丹
""".split())
CONFUSIONS = str.maketrans({"士": "土", "髙": "高", "級": "级", "屈": "属",
                             "術": "术", "擊": "击", "復": "复"})


def correct_name(value):
    candidate = value.translate(CONFUSIONS)
    return candidate if candidate in KNOWN else value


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
        if name:
            name = Text(name.x, name.y, name.width, correct_name(name.value), name.score)
        min_score = .89 if name and name.value in KNOWN else .92
        if (mismatch or not name or not price or name.score < min_score or price.score < .92
                or not re.fullmatch(r"(?:[\u4e00-\u9fff]+|[1-9][0-9]{1,2}级珍珠)", name.value)
                or name.width > (len(name.value) * 17 + 9) * scale
                or int(price.value) <= 0):
            n, p = name.value if name else "", price.value if price else ""
            if not mismatch:
                if not name or not price:
                    mismatch = "未读到名称" if not name else "未读到单价"
                elif name.score < min_score or price.score < .92:
                    mismatch = f"名称置信度 {name.score:.1%}，单价置信度 {price.score:.1%}"
                else:
                    mismatch = "请检查名称范围或单价格式"
            msg = f"第{index}格 {n or '?'} {p or '?'}（{mismatch}）"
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
