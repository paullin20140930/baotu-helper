"""Offline, unconfirmed item suggestions from packaged market samples."""
import io
from functools import lru_cache
from pathlib import Path

from PIL import Image

from ..market.grid import locate
from .recognition import shape_feature, shape_distance

ITEM_NAMES = """导标旗 合成旗 飞行符 摄妖香 藏宝图 高级藏宝图 五宝 金刚石 定魂珠
夜光珠 龙鳞 避水珠 魔兽要诀 召唤兽内丹 宝石 金创药 金香玉 小还丹
千年保心丹 风水混元丹 定神香 蛇蝎美人 九转回魂丹 佛光舍利子 十香返生丸 红雪散 五龙丹 花豆 装备""".split()


def sample_icon(path):
    with Image.open(path) as image:
        panel, side, points = locate(image.convert('RGB'))
    x, y = points[0]
    left = x - (69 if side == 'sell' else 83)
    return panel.crop((left, y-19, left+45, y+26))


@lru_cache(maxsize=1)
def references():
    root = Path(__file__).resolve().parents[2]
    result = []
    for name, side, file in [('魔兽要诀', 'sell', 'test_img1.png.jpg'),
                             ('魔兽要诀', 'buy', 'test_img4.png.jpg'),
                             ('召唤兽内丹', 'buy', 'test_img5.png.jpg')]:
        path = root / 'Samples' / file
        if not path.exists():
            path = root / 'tests' / 'fixtures' / 'market' / side / file
        try:
            result.append((name, shape_feature(sample_icon(path))))
        except (OSError, ValueError, IndexError, TypeError):
            continue
    return result


@lru_cache(maxsize=256)
def suggest_name(blob):
    feature = shape_feature(Image.open(io.BytesIO(blob)))
    matches = {name for name, ref in references()
               if shape_distance(feature, ref) <= 0.06}
    return matches.pop() if len(matches) == 1 else ''
