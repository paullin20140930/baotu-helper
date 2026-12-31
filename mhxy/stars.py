"""Locate blue celestial soldiers before reading their three-character labels."""
from pathlib import Path
import cv2
import numpy as np
from PIL import Image
from .ocr import create_engine

NAMES = """角木蛟 亢金龙 氐土貉 房日兔 心月狐 尾火虎 箕水豹
奎木狼 娄金狗 胃土雉 昴日鸡 毕月乌 觜火猴 参水猿
斗木獬 牛金牛 女土蝠 虚日鼠 危月燕 室火猪 壁水獝
井木犴 鬼金羊 柳土獐 星日马 张月鹿 翼火蛇 轸水蚓""".split()


def identify(text):
    text = text.replace("目鸡", "日鸡").replace("自鸡", "日鸡")
    matches = [n for n in NAMES if len(text) == 3 and sum(a == b for a,b in zip(n,text)) >= 2]
    return matches[0] if len(matches) == 1 else None


def blue(rgb):
    return cv2.inRange(cv2.cvtColor(rgb, cv2.COLOR_RGB2HSV), (96, 85, 90), (133, 255, 255))


class Stars:
    def __init__(self):
        with np.load(Path(__file__).with_name("stars.npz")) as data:
            shapes = data["shapes"]
        self.templates = [t for shape in shapes for t in (shape, cv2.flip(shape, 1))]
        self.engine = None
        self.cache = {}

    def detect(self, rgb):
        if min(rgb.shape[:2]) < 100:
            return
        mask = cv2.resize(blue(rgb), None, fx=.5, fy=.5, interpolation=cv2.INTER_AREA)
        scores = np.maximum.reduce([cv2.matchTemplate(mask, t, cv2.TM_CCOEFF_NORMED)
                                    for t in self.templates])
        peaks = (scores >= .55) & (scores == cv2.dilate(scores, np.ones((21,21), np.uint8)))
        for j,i in zip(*np.where(peaks)):
            x,y = int(i)*2+7, int(j)*2+84
            crop = rgb[y:y+19,x:x+47]
            if crop.shape[:2] != (19,47):
                continue
            key = hash(crop.tobytes())
            if key not in self.cache:
                if self.engine is None:
                    self.engine = create_engine()
                rows,_ = self.engine(Image.fromarray(crop).resize((188,76)), use_det=False, use_cls=False)
                if len(self.cache) >= 32:
                    self.cache.clear()
                self.cache[key] = identify(rows[0][0]) if rows and rows[0][1] >= .45 else None
            if self.cache[key]:
                yield (x,y,47,19), self.cache[key]
