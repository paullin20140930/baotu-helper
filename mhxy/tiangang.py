"""Detect the small 天×星 nameplate using two fixed glyphs and a variable middle."""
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

    def detect(self, rgb, limit=None):
        self.names = []
        edges = shadow_edges(rgb)
        h, w = self.glyphs["tian"].shape
        if edges.shape[0] < h or edges.shape[1] < 3*w:
            return []
        # Only search the full image once. Check 星 and the name locally.
        scores = cv2.matchTemplate(edges, self.glyphs["tian"], cv2.TM_CCOEFF_NORMED)
        hits = []
        for y, x in zip(*np.where(scores >= .70)):
            x, y = int(x), int(y)
            if x+3*w > edges.shape[1] or any(abs(x-a)<w and abs(y-b)<h for a,b,_,_ in hits):
                continue
            row = edges[max(0, y-1):y+h+1]
            if score(row[:, x+2*w-1:x+3*w+1], self.glyphs["xing"]) < .46:
                continue
            middle = row[:, x+w-1:x+2*w+1]
            ying = score(middle, self.glyphs["ying"])
            xiong = score(middle, self.glyphs["xiong"])
            name = "天罡星（星名待确认）"
            if max(ying, xiong) >= .50 and abs(ying-xiong) >= .12:
                name = "天英星" if ying > xiong else "天雄星"
            self.names.append(name)
            hits.append((x, y, 3*w, h))
        return hits
