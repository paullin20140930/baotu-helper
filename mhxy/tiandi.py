"""Combined nameplate alerts with independent Tiangang and Disha filters."""
from pathlib import Path
import re

import cv2
import numpy as np
from PIL import Image

from .ocr import create_engine
from .tiangang import Tiangang, score
from .yacha import shadow_edges


class Tiandi:
    def __init__(self, sky=True, earth=True, stars=False):
        from .stars import Stars
        self.stars = Stars() if stars else None
        self.sky = sky
        self.earth = earth
        self.tian = Tiangang()
        with np.load(Path(__file__).with_name("disha.npz")) as data:
            self.glyphs = {key: data[key] for key in ("di", "kuang", "xing")}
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

    @staticmethod
    def candidates(edges, glyph):
        scores = cv2.matchTemplate(edges, glyph, cv2.TM_CCOEFF_NORMED)
        yield from zip(*np.where(scores >= .58))
        # Only search the last few rows for incomplete glyphs. Require a
        # stronger match here and always verify the whole suffix with OCR.
        for height in range(len(glyph)-1, glyph.shape[1]-3, -1):
            strip = cv2.matchTemplate(edges[-height:], glyph[:height], cv2.TM_CCOEFF_NORMED)
            for end in np.flatnonzero(strip[0] >= .80):
                yield len(edges)-height, end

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
            if edges.shape[0] < glyph.shape[0] or edges.shape[1] < 3*size:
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
                    hits.append((x, y, 3*size, glyph.shape[0]))
                    self.names.append(name)
        return hits
