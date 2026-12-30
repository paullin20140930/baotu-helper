"""Locate the yellow separator in 天×星·姓名, then verify the fixed glyphs."""
from pathlib import Path

import cv2
import numpy as np

from .yacha import shadow_edges


def templates(ying, xiong):
    """Build 13-pixel glyphs from the two clearer references, excluding the holdout."""
    first = shadow_edges(ying)[672:686, 429:468]
    other = shadow_edges(xiong)[218:232, 215:254]
    return dict(tian=first[:, :13], xing=first[:, 26:39],
                ying=first[:, 13:26], xiong=other[:, 13:26])


def score(patch, glyph):
    return cv2.minMaxLoc(cv2.matchTemplate(patch, glyph, cv2.TM_CCOEFF_NORMED))[1]


class Tiangang:
    def __init__(self):
        with np.load(Path(__file__).with_name("tiangang.npz")) as data:
            self.glyphs = dict(data)
        self.names = []

    def separator_candidates(self, rgb):
        # At 13 px spacing, the bright core of · is 44 px right and 5 px
        # down from 天. JPEG mixing with green ground shifts yellow toward lime.
        gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
        peaks = (gray == cv2.dilate(gray, np.ones((3, 3), np.uint8)))
        contrast = cv2.subtract(gray, cv2.blur(gray, (7, 7)))
        yellow = cv2.inRange(rgb, (145, 145, 0), (255, 255, 180))
        cy, cx = np.where(peaks & (contrast >= 55) & (yellow != 0))
        inside = (cx >= 44) & (cx+2 < gray.shape[1]) & (cy >= 5) & (cy+9 <= len(gray))
        cy, cx = cy[inside], cx[inside]
        r, g, b = rgb[cy, cx].astype(np.int16).T
        center = gray[cy, cx].astype(np.int16)
        # Compact bright dot with a dark shadow below and to the right.
        dot = ((np.minimum(r, g)-b >= 40)
               & (gray[cy+2, cx] < center-55)
               & (gray[cy, cx+2] < center-55)
               & (gray[cy, cx-2] < center-35)
               & (gray[cy, cx-1] > center-60)
               & (gray[cy+1, cx] > center-60))
        for x, y in zip(cx[dot], cy[dot]):
            yield int(x)-44, int(y)-5

    def candidates(self, rgb, edges):
        h, w = self.glyphs["tian"].shape
        for x, y in self.separator_candidates(rgb):
            row = edges[y:y+h]
            # Exclude the two columns touched by the middle glyph in the 5x5 blur.
            if (score(row[:, x:x+w-2], self.glyphs["tian"][:, :-2]) >= .50
                    and score(row[:, x+2*w+2:x+3*w], self.glyphs["xing"][:, 2:]) >= .60):
                yield x, y

        # Player names can hide the separator. Keep the stricter original
        # search for those targets even when another visible dot was found.
        scores = cv2.matchTemplate(edges, self.glyphs["tian"], cv2.TM_CCOEFF_NORMED)
        for y, x in zip(*np.where(scores >= .70)):
            x, y = int(x), int(y)
            if x+3*w > edges.shape[1]:
                continue
            row = edges[max(0, y-1):y+h+1]
            if score(row[:, x+2*w-1:x+3*w+1], self.glyphs["xing"]) >= .46:
                yield x, y

    def detect(self, rgb, limit=None):
        self.names = []
        h, w = self.glyphs["tian"].shape
        if rgb.shape[0] < h or rgb.shape[1] < 3*w:
            return []
        edges = shadow_edges(rgb)
        hits = []
        for x, y in self.candidates(rgb, edges):
            if any(abs(x-a)<w and abs(y-b)<h for a,b,_,_ in hits):
                continue
            row = edges[max(0, y-1):y+h+1]
            middle = row[:, x+w-1:x+2*w+1]
            ying = score(middle, self.glyphs["ying"])
            xiong = score(middle, self.glyphs["xiong"])
            name = "天罡星（星名待确认）"
            if max(ying, xiong) >= .50 and abs(ying-xiong) >= .12:
                name = "天英星" if ying > xiong else "天雄星"
            self.names.append(name)
            hits.append((x, y, 3*w, h))
        return hits
