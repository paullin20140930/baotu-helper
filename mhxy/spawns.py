"""Read star and demon king spawn notices from the visible system channel."""
from collections import OrderedDict
from datetime import timedelta
import re
import unicodedata

import cv2
import numpy as np
from PIL import Image

from .baotu.locations import GOLDEN_LOCATIONS
from .notice import SPELLINGS, phrase_filter, star_filter

STAR, KING, DISHA = "星宿", "妖王", "地煞"
STAR_WINDOW_MINUTES = 2
MAPS = set(GOLDEN_LOCATIONS) | set("""
龙宫 蓬莱仙岛 月宫 天宫 方寸山 解阳山 子母河底 长寿村 魔王寨 大唐官府 化生寺
盘丝岭 阴曹地府 地府 女娲神迹 小西天 小雷音寺 碗子山 波月洞 比丘国 柳林坡
蟠桃园 东海岩洞 海底迷宫 墨家禁地 无名鬼蜮 无底洞 凌波城 丝绸之路 神木林
""".split())
ALIASES = dict(SPELLINGS, 柳林皮="柳林坡", 建业城="建邺城", 傲来囯="傲来国", 女娲神蹟="女娲神迹",
               女蜗神迹="女娲神迹", 教来国="朱紫国", 款来国="朱紫国", 瑾莱仙岛="蓬莱仙岛")
for cave in ("龙窟", "凤巢", "地狱迷宫"):
    for i, digit in enumerate("一二三四五六七", 1):
        name = cave + digit + "层"
        MAPS.add(name)
        ALIASES[cave + str(i) + "层"] = name
LOCATION = re.compile("|".join(sorted(MAPS | set(ALIASES), key=len, reverse=True)))
STAR_START = re.compile(r"传说中的(?:二十八|28)星|(?:二十八|28)星宿.{0,12}(?:凡间|下凡|降临|有缘人)")
KING_START = re.compile(r"妖王(?:气得|气的|正在|出世|降临|出现|脑袋|的元神)|三界妖王|放出(?:了)?妖王")
DISHA_START = re.compile(r"地煞星带着天界宝物降临")
STOP = re.compile(r"系统|一带|迎接他|各路英雄|天地为之|寻[衅畔鲜]闹事|[！!。]")


def parse_notice(text):
    text = re.sub(r"\s+", "", unicodedata.normalize("NFKC", text))
    start = STAR_START.search(text)
    if start:
        kind = STAR
    elif (start := DISHA_START.search(text)):
        kind = DISHA
    else:
        start = KING_START.search(text)
        if not start:
            return None
        kind = KING
    tail = STOP.split(text[start.start():start.end()+120], maxsplit=1)[0]
    if kind == KING:
        tail = re.split(r"正在|降临[于於到]?|出现在", tail)[-1]
    found = [m.group() for m in LOCATION.finditer(tail)]
    maps = tuple(dict.fromkeys(ALIASES.get(n, n) for n in found))
    return kind, maps or ("地点待确认",)


def star_window(when):
    """Two clock minutes before through two clock minutes after the hour."""
    return min(when.minute, 60 - when.minute) <= STAR_WINDOW_MINUTES


def enabled_at(kinds, when):
    return {kind for kind in kinds
            if kind in (KING, DISHA) or kind == STAR and star_window(when)}


def messages(rgb):
    """Split at the red system badges, retaining wrapped lines of each notice."""
    rgb = np.ascontiguousarray(rgb[:, :, :3])
    left = rgb[:, :44].astype(np.int16)
    red = (left[:, :, 0] > 95) & (left[:, :, 0] - left[:, :, 1:].max(axis=2) > 38)
    rows = np.flatnonzero(red.sum(axis=1) >= 6)
    if not len(rows):
        return
    starts = [max(0, int(run[0])-4) for run in np.split(rows, np.where(np.diff(rows) > 2)[0]+1)
              if len(run) >= 6 and run[-1]-run[0] <= 23]
    for top, bottom in zip(starts, starts[1:] + [len(rgb)]):
        block = rgb[top:min(top+108, bottom)]
        if len(block) >= 15:
            yield block


class Reader:
    def __init__(self, engine):
        self.engine = engine
        self.cache = OrderedDict()
        self.seen = {}
        self.initial = True
        self.baseline = set()
        self.disha_phrase = phrase_filter(disha=True)
        self.star_phrase = star_filter()
        self.star_hour = None

    def read(self, block):
        # Extract bright character rows independently of the moving chat background.
        ink = block[:, :, 1:3].max(axis=2) > 168
        idx = np.flatnonzero(ink.sum(axis=1) > 5)
        text = ""
        for j, rows in enumerate(np.split(idx, np.where(np.diff(idx) > 1)[0]+1)):
            if len(rows) < 6:
                continue
            strip = block[max(0, rows[0]-1):rows[-1]+2, 38 if j == 0 else 0:]
            text += self.line(strip)
        return parse_notice(text)

    def line(self, block):
        # Keep at most a few recent text hashes. Never write the chat to disk.
        key = hash((block.shape, np.packbits(block > 168).tobytes()))
        if key not in self.cache:
            image = Image.fromarray(block)
            rows, _ = self.engine(image.resize((image.width*2, image.height*2)), use_det=False, use_cls=False)
            self.cache[key] = rows[0][0] if rows and rows[0][1] >= .45 else ""
            if len(self.cache) > 96:
                self.cache.popitem(last=False)
        return self.cache[key]

    def update(self, rgb, kinds, when, now, preview=False):
        allowed = set(kinds) if preview else enabled_at(kinds, when)
        if not allowed:
            return []
        if not preview and allowed == {STAR} and star_window(when):
            anchor = when.replace(minute=0, second=0, microsecond=0)
            if when.minute >= 58:
                anchor += timedelta(hours=1)
            if anchor != self.star_hour:
                # A new clock window starts with a fresh baseline, so messages
                # left over from the previous window are never reported again.
                self.star_hour = anchor
                self.baseline = set()
                self.initial = True
        fresh = []
        self.seen = {k: t for k, t in self.seen.items() if now-t < 60}
        visible = set()
        pending = []
        for block in messages(rgb):
            signature = hash(np.packbits(block[:15, 38:] > 168).tobytes())
            visible.add(signature)
            if not preview and (self.initial or signature in self.baseline or not allowed):
                continue
            pending.append(block)
        if not preview and STAR in allowed and pending:
            scored = [(block, bool(self.star_phrase(block))) for block in pending]
            starred = [block for block, match in scored if match]
            # When only stars are enabled, never OCR unrelated system messages.
            # With other notice kinds also enabled they still need full reading,
            # so only put star candidates first in that case.
            pending = (starred if allowed == {STAR} else
                       starred + [block for block, match in scored if not match])
        for block in pending:
            # When only Disha is active, avoid OCR on unrelated system lines.
            # Multi-kind monitoring still needs the other messages.
            if not preview and allowed == {DISHA} and not self.disha_phrase(block[:24]):
                continue
            event = self.read(block)
            if not event or event[0] not in allowed:
                continue
            if preview or (not self.initial and event not in self.seen):
                if event not in fresh:
                    fresh.append(event)
            self.seen[event] = now
        if self.initial or not allowed:
            self.baseline = visible
        else:
            self.baseline.intersection_update(visible)
        self.initial = False
        return fresh
