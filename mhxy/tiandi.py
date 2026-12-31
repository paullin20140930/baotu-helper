"""Combined nameplate alerts with independent Tiangang and Disha filters."""
from pathlib import Path
import re

import cv2
import numpy as np
from PIL import Image

from .ocr import create_engine
from .tiangang import Tiangang, score
from .yacha import candidates as yellow_labels, shadow_edges

PREFIXES = {"小有所成", "伏虎斩妖", "御风神行", "履水吐焰", "摄魂追魄"}


class Tiandi:
    def __init__(self, sky=True, earth=True, stars=False):
        from .stars import Stars
        self.stars = Stars() if stars else None
        self.sky = sky
        self.earth = earth
        self.tian = Tiangang()
        with np.load(Path(__file__).with_name("disha.npz")) as data:
            self.glyphs = {key: data[key] for key in ("di", "kuang", "xing")}
            self.prefixes = [data[k] for k in ("shehun", "lvshui", "yufeng")]
        self.prefix_cache = {}
        self.engine = None
        self.names = []

    def identify(self, rgb, edges, x, y, size):
        # Only inspect 地×星. The four preceding characters can be off-screen.
        clipped = y + (14 if size == 13 else 16) > len(rgb)
        if size == 16 and not clipped:
            suffix = edges[y:y+16, x:x+48]
            di = score(suffix[:, :16], self.glyphs["di"])
            if di < .40:
                return None
            if di >= .60:
                return "地狂星" if score(suffix[:, 16:32], self.glyphs["kuang"]) > .55 else "地煞星"
        if self.engine is None:
            self.engine = create_engine()
        crop = rgb[max(0, y-2):y+size+2, x:x+3*size]
        if clipped and len(rgb) - y == size - 2:
            # Keep some background around the text when bottom strokes are cut.
            crop = rgb[max(0, y-4):, x:x+3*size]
        result, _ = self.engine(Image.fromarray(crop).resize((192, 76)), use_det=False, use_cls=False)
        if result:
            text, confidence = result[0]
            name = re.sub(r"\s+", "", text)
            if confidence >= .78 and re.fullmatch(r"地[一-鿿]星", name):
                return name
        return None

    def candidates(self, edges, glyph):
        scores = cv2.matchTemplate(edges, glyph, cv2.TM_CCOEFF_NORMED)
        yield from zip(*np.where(scores >= .58))
        if glyph is self.glyphs["xing"]:
            # Overlapping names can obscure the last strokes of 星. Require
            # strong 地 at the exact spacing before accepting a weaker match.
            for y, end in zip(*np.where((scores >= .50) & (scores < .58))):
                if end >= 32 and score(edges[y:y+16, end-32:end-16], self.glyphs["di"]) >= .70:
                    if score(edges[y:y+16, end:end+14], glyph[:, :14]) >= .58:
                        yield y, end
            # A clipped 星 cannot match the full template. Search only the
            # rightmost columns, leaving room for the window border.
            strip = edges[:, -20:]
            partial = cv2.matchTemplate(strip, glyph[:, :8], cv2.TM_CCOEFF_NORMED)
            for y, offset in zip(*np.where(partial >= .74)):
                end = edges.shape[1] - 20 + int(offset)
                if end >= 32 and score(edges[y:y+16, end-32:end-16], self.glyphs["di"]) >= .75:
                    yield y, end
        # Only search the last few rows for incomplete glyphs. Require a
        # stronger match here and always verify the whole suffix with OCR.
        for height in range(len(glyph)-1, glyph.shape[1]-3, -1):
            strip = cv2.matchTemplate(edges[-height:], glyph[:height], cv2.TM_CCOEFF_NORMED)
            for end in np.flatnonzero(strip[0] >= .80):
                yield len(edges)-height, end

    def prefix_hits(self, rgb, edges, hits):
        def duplicate(x, y, w, h):
            # A suffix hit starts immediately after the four-character title.
            return any(abs(y-b) < h and (abs(x+w-a) < 16 or abs(x-a) < 16)
                       for a, b, _, _ in hits)

        for glyph in self.prefixes:
            h, w = glyph.shape
            if edges.shape[0] < h or edges.shape[1] < w:
                continue
            scores = cv2.matchTemplate(edges, glyph, cv2.TM_CCOEFF_NORMED)
            for y, x in zip(*np.where(scores >= .66)):
                if not duplicate(int(x), int(y), w, h):
                    yield int(x), int(y), w, h

        # Other titles and font sizes: read only isolated yellow four-glyph runs.
        mask, boxes = yellow_labels(rgb)
        for x, y, w, h in boxes:
            if not (40 <= w <= 72 and 10 <= h <= 19 and 3.2 <= w/h <= 5.1):
                continue
            if duplicate(x, y, w, h):
                continue
            key = mask[y:y+h, x:x+w].tobytes()
            if key not in self.prefix_cache:
                if self.engine is None:
                    self.engine = create_engine()
                crop = rgb[max(0, y-2):y+h+2, max(0, x-2):x+w+2]
                rows, _ = self.engine(Image.fromarray(crop).resize((256, 80)),
                                      use_det=False, use_cls=False)
                if len(self.prefix_cache) >= 64:
                    self.prefix_cache.clear()
                self.prefix_cache[key] = bool(rows and rows[0][1] >= .75 and
                                              "".join(rows[0][0].split()) in PREFIXES)
            if self.prefix_cache[key]:
                yield x, y, w, h

    def detect(self, rgb, limit=None):
        hits = self.tian.detect(rgb) if self.sky else []
        self.names = list(self.tian.names) if self.sky else []
        if self.stars:
            for box, name in self.stars.detect(rgb):
                hits.append(box)
                self.names.append(name)
        if not self.earth:
            return hits
        edges = shadow_edges(rgb)
        for size, glyph in ((16, self.glyphs["xing"]), (13, self.tian.glyphs["xing"])):
            if edges.shape[0] < glyph.shape[0] or edges.shape[1] < (40 if size == 16 else 3*size):
                continue
            for y, end in self.candidates(edges, glyph):
                x, y = int(end)-2*size, int(y)
                if x < 0:
                    continue
                if any(abs(a+w-int(end)-size)<size and abs(y-b)<size for a,b,w,_ in hits):
                    continue
                name = self.identify(rgb, edges, x, y, size)
                # JPEG shadows can shift the strongest partial match one pixel right.
                if not name and x and y + len(glyph) > len(edges):
                    x -= 1
                    name = self.identify(rgb, edges, x, y, size)
                if name:
                    hits.append((x, y, min(3*size, edges.shape[1]-x), glyph.shape[0]))
                    self.names.append(name)
        for box in self.prefix_hits(rgb, edges, hits):
            hits.append(box)
            self.names.append("地煞星")
        return hits
