"""Combined nameplate alerts with independent Tiangang and Disha filters."""
from pathlib import Path
import re

import cv2
import numpy as np
from PIL import Image

from .ocr import create_engine
from .tiangang import Tiangang, score
from .yacha import shadow_edges

PREFIXES = ("初出茅庐", "小有所成", "伏虎斩妖", "御风神行", "履水吐焰", "摄魂追魄", "翻江搅海")


def classify(text, confidence):
    text = re.sub(r"\s+", "", text).replace("摄魏追魄", "摄魂追魄")
    if confidence < .72 or not re.fullmatch(r".{4}地[一-鿿]星", text):
        return None
    if text[:4] in PREFIXES:
        return PREFIXES.index(text[:4]) + 1, text[4:]


class Tiandi:
    def __init__(self, sky=True, levels=(4, 5, 6, 7)):
        self.sky = sky
        self.levels = frozenset(levels)
        self.all_levels = self.levels == frozenset(range(1, 8))
        self.tian = Tiangang()
        with np.load(Path(__file__).with_name("disha.npz")) as data:
            self.glyphs = dict(data)
        self.engine = None
        self.names = []

    def identify(self, rgb, edges, x, y, size):
        fallback = None
        if size == 16:
            suffix = edges[y:y+16, x+64:x+112]
            di = score(suffix[:, :16], self.glyphs["di"])
            if di < .40:
                return None
            name = "地狂星" if score(suffix[:, 16:32], self.glyphs["kuang"]) > .55 else "地煞星"
            if x >= 0 and score(edges[y:y+16, x:x+64], self.glyphs["six"]) > .55:
                return 6, name
            if self.all_levels and di >= .60:
                fallback = (None, name)
        if x < 0 and not self.all_levels:
            return None
        if self.engine is None:
            self.engine = create_engine()
        crop = rgb[max(0, y-2):y+size+2, max(0, x):x+7*size]
        result, _ = self.engine(Image.fromarray(crop).resize((448, 76)), use_det=False, use_cls=False)
        if result:
            text, confidence = result[0]
            known = classify(text, confidence)
            if known:
                return known
            if self.all_levels and confidence >= .78:
                suffix = re.search(r"地[一-鿿]星$", text.strip())
                if suffix:
                    return None, suffix.group()
        return fallback

    def detect(self, rgb, limit=None):
        hits = self.tian.detect(rgb) if self.sky else []
        self.names = list(self.tian.names) if self.sky else []
        if not self.levels:
            return hits
        edges = shadow_edges(rgb)
        for size, glyph in ((16, self.glyphs["xing"]), (13, self.tian.glyphs["xing"])):
            if edges.shape[0] < glyph.shape[0] or edges.shape[1] < 3*size:
                continue
            scores = cv2.matchTemplate(edges, glyph, cv2.TM_CCOEFF_NORMED)
            for y, end in zip(*np.where(scores >= .58)):
                x, y = int(end)-6*size, int(y)
                if x + 4*size < 0:
                    continue
                if any(abs(a+w-int(end)-size)<size and abs(y-b)<size for a,b,w,_ in hits):
                    continue
                result = self.identify(rgb, edges, x, y, size)
                if result and (result[0] in self.levels or (result[0] is None and self.all_levels)):
                    level, name = result
                    left = x if level else x + 4*size
                    hits.append((left, y, x + 7*size - left, glyph.shape[0]))
                    self.names.append(f"{level}星 · {name}" if level else f"{name}（星级待确认）")
        return hits
