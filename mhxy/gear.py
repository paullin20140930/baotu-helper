"""Character loadouts: each alternative stores only explicitly changed slots."""
from collections import Counter
from contextlib import closing
from decimal import Decimal
import json
import os
from pathlib import Path
import re
import sqlite3
import unicodedata

BASE = "当前穿戴"
SLOTS = "武器 头盔 项链 衣服 腰带 鞋子 戒指 耳饰 佩饰 手镯 命魂之玉".split()
ATTRS = """伤害 命中 防御 气血 魔法 灵力 速度 体质 力量 魔力 耐力 敏捷 躲避 躲避力
法术伤害 法术防御 固定伤害 法术伤害结果 治疗能力 封印命中等级 抵抗封印等级
物理暴击等级 法术暴击等级 抗物理暴击等级 抗法术暴击等级 狂暴等级 穿刺等级
气血回复效果 格挡值 抵抗封印命中率""".split()
TOKEN = re.compile("(" + "|".join(sorted(ATTRS, key=len, reverse=True))
                   + r")([+-]\d+(?:\.\d+)?)(?:\[([+-]\d+)\])?(%?)")
NAMES = {"九州履": "鞋子", "风月宝链": "项链", "八卦坠": "项链", "龙骨甲": "衣服", "乾坤帽": "头盔", "枫华戒": "戒指", "追星踏月": "鞋子", "四法青云": "武器",
         "芝兰佩": "佩饰", "翠叶环": "耳饰", "命魂之玉": "命魂之玉"}


def clean(text):
    return "".join(unicodedata.normalize("NFKC", text).split()).replace("【", "[").replace("】", "]").replace("法防", "法术防御")


def parse(lines, positions=None):
    """Propose editable rows. Ignore dated buffs and shared bonuses."""
    raw = "\n".join(lines)
    lines = [clean(line) for line in lines if line.strip()]
    heading = "".join(lines[:2]).replace("九州厦", "九州履")
    name = next((n for n in NAMES if n in heading), lines[0] if lines else "")
    text = ("|" if positions is None else "\n").join(lines)
    slot = NAMES.get(name, "")
    if not slot:
        slot = next((s for s in SLOTS if s in text[:100]), "")
    if not slot:
        for marker, part in [("命中+", "武器"), ("敏捷+", "鞋子"), ("魔法+", "头盔"),
                             ("灵力+", "项链"), ("气血+", "腰带")]:
            if marker in text.split("耐久")[0]:
                slot = part
                break
    text = re.sub(r"(等级[+-]\d+)\|\d+(?=\[[+-]\d)", r"\1", text)
    text = re.sub(r"(\+\d+)\|(?=\[[+-]\d)", r"\1", text)
    text = text.replace("气咖", "气血").replace("时[+", "[+").replace("法杀防御", "法术防御")
    text = text.replace("气而+", "气血+").replace("气血±", "气血+")
    text = re.sub(r"(符[石右]|待石|星位|星相互[合舍]|熔炼效果):", "", text)
    text = text.replace("伤書+", "伤害+").replace("气面+", "气血+")
    text = re.sub(r"(防御|命中|伤害|气血|速度|敏捷)\|(?=[+-])", r"\1", text)
    if slot == "武器":
        text = re.sub(r"\|(?:始中|命申)?([+]\d+)\|?伤害(?=[+-]\d)", r"|命中\1伤害", text, count=1)
    if slot == "鞋子":
        text = text.replace("捷+", "敏捷+").replace("敏敏捷", "敏捷")
    rows = []
    coords = []
    def append(label):
        coords.append((y, len(rows) - row_start))
        rows.append(label)

    for index, line in enumerate(text.split("|") if positions is None else text.splitlines()):
        y = index if positions is None else positions[index]
        row_start = len(rows)
        if "套装效果" in line and slot in SLOTS[6:10]:
            break
        if any(x in line for x in ("临时", "已生效", "未生效", "奇袭", ":", "制造者", "套装效果")):
            continue
        speed = re.fullmatch(r"(?:提升)?自身(\d+(?:\.\d+)?)点速度", line)
        if speed and "日落西山" in text:
            append("速度+" + speed[1])
            continue
        bonus = re.fullmatch(r"提升自身(\d+(?:\.\d+)?)点伤害", line)
        if bonus and ("万里横行" in text or "符石组合" in text):
            append("伤害+" + bonus[1])
            continue
        if slot == "头盔" and re.fullmatch(r"[+]\d+防御-\d+魔法", line):
            line = line.split("-")[0]
        # Smelting uses signed values before labels, sometimes twice per row.
        if re.search(r"(?:^|[|])[+-]\d+[^0-9.]", line):
            reverse = re.findall(r"([+-]\d+)(" + "|".join(ATTRS) + ")", line)
            if reverse and (len(reverse) > 1 or not TOKEN.search(line)):
                for amount, attr in reverse:
                    append(attr + amount)
                continue
        for m in TOKEN.finditer(line):
            if m.start() and line[m.start()-1] == "时":
                continue
            append(m.group())
    result = dict(name=name, slot=slot, stats="\n".join(rows), notes=raw)
    if positions is not None:
        result["_coords"] = coords
    return result


def parse_boxes(boxes, scale):
    # Match fragments on the same baseline before parsing split numbers.
    ordered = sorted(((box[0][1]+box[2][1])/(2*scale), box[0][0], text)
                     for box, text, _ in boxes if text.strip())
    lines, positions = [], []
    for y, x, text in ordered:
        if not positions or y - positions[-1] > 5:
            positions.append(y)
            lines.append([])
        lines[-1].append((x, text))
    return parse(["|".join(t for _, t in sorted(row)) for row in lines], positions)


def scan(image, engine):
    import cv2
    import numpy as np
    pixels = np.asarray(image.convert("RGB"))[:, :, ::-1].copy()
    # A contrast pass recovers green text over the translucent tooltip.
    green = np.clip((pixels[:, :, 1].astype("int16") - 90) * 2, 0, 255).astype("uint8")
    green = cv2.cvtColor(green, cv2.COLOR_GRAY2BGR)
    if max(image.size) < 900:
        pixels = cv2.resize(pixels, None, fx=2, fy=2, interpolation=cv2.INTER_CUBIC)
        green = cv2.resize(green, None, fx=2, fy=2, interpolation=cv2.INTER_CUBIC)
    boxes = engine(pixels)[0] or []
    scale = pixels.shape[0]/image.height
    first = parse_boxes(boxes, scale)
    second = parse_boxes(engine(green)[0] or [], scale)
    result = recover_rows(image, boxes, reconcile(first, second), engine, scale)
    result.pop("_coords", None)
    return result


def recover_equipment_line(slot, line, contrast):
    """Retry split labels on the green channel before merging OCR passes."""
    if slot == "头盔":
        # A leading signed number belongs to the stat on its right.
        reverse = re.fullmatch(r"([+]\d+)防御[+-]?\d+魔法", line)
        if reverse:
            line = "防御" + reverse[1]
        elif "气" in line and "+" in line:
            line = re.sub(r"^.{1,5}:气[面而血]", "气血", line).rstrip("/")
            pair = re.fullmatch(r"(气血[+]\d+)(速度[+][\d.]+)", line)
            if pair:
                line = pair[2] + pair[1]
        elif "互合:" in line:
            line = line.split(":")[-1]
    elif slot == "武器":
        if "伤售+" in line:
            line = line.replace("伤售+", "伤害+").split(":")[-1]
        elif re.match(r"伤.\+\d+命?中\+", line):
            enhanced = contrast(-1, 172, 1)
            pair = re.fullmatch(r"(伤害\+\d+)(命中\+\d+)", enhanced)
            if pair:
                line = pair[2] + pair[1]
        elif "力量" in line and "+" not in line:
            line = contrast()
        elif "防御+" in line and "力量" not in line:
            enhanced = contrast(-2)
            if "力量+" in enhanced and "防御+" in enhanced:
                line = enhanced
            elif re.search(r"男量\d防御\+", line):
                line = re.sub(r"^.*男量(\d)防御", r"力量+\1防御", line)
    elif slot == "项链":
        if line.startswith("男+"):
            line = contrast()
        elif "速康" in line and "血+" in line:
            line = re.sub(r"^.*血\+(\d+)速康", r"气血+\1速度", line)
            speed = re.search(r"速康[+]?(\d+\.\d+)", contrast())
            if speed:
                line = line.split("速度")[0] + "速度+" + speed[1]
        elif "速度" in line and "气血" not in line:
            enhanced = contrast(-2)
            if "气面+" in enhanced:
                line = enhanced.replace("气面+", "气血+")
    return line


def recover_rows(image, boxes, reading, engine, scale):
    """Re-read native 14px tooltip lines when the detector splits labels and numbers."""
    import numpy as np
    from PIL import Image
    if not reading["slot"] or reading["slot"] == "命魂之玉":
        return reading
    rgb = np.asarray(image.convert("RGB")).astype("int16")
    r, g, b = rgb.transpose(2, 0, 1)
    green = g - np.maximum(r, b)
    yellow = np.minimum(r, g) - b
    anchors = [(int(box[0][0]/scale), int((box[0][1]+box[2][1])/(2*scale)), clean(text))
               for box, text, _ in boxes]
    left = next((x for x, _, t in anchors if reading["name"] in t.replace("九州厦", "九州履")), None)
    if left is None:
        return reading
    # Wide tooltips wrap the lower part of the description into the left column.
    if left > image.width * .45:
        left = next((x + 2 for x, _, t in anchors if t.startswith(("耐久", "锻炼等级"))), left)
    x = max(0, left-2)
    candidates = set()
    for bx, y, text in anchors:
        if "+" in text and bx >= x-6 and bx < x+176 and "临时" not in text:
            candidates.add(y)
    # Recover whole missing lines in a continuous block of green rune text.
    ink = green[:, x:x+176] > 60
    active = np.flatnonzero(ink.sum(axis=1) > 5)
    for run in np.split(active, np.where(np.diff(active) > 2)[0]+1):
        if len(run) < 26 or not ink[run, :14].any():
            continue
        for y in range(int(run[0])+6, int(run[-1])-4, 14):
            if not any(abs(y-other)<6 for other in candidates):
                candidates.add(y)

    # Small armor and boot tooltips often lose the entire green label.
    # Retry with smaller row spacing when the main stat was lost.
    main_stat = {"鞋子": "速度", "衣服": "防御"}.get(reading["slot"])
    compact = bool(main_stat and image.width < 320 and not any(
        v.startswith(main_stat) and y < image.height / 2
        for v, (y, _) in zip(reading["stats"].splitlines(), reading["_coords"])))
    if compact:
        for bx, y, text in anchors:
            if x-5 <= bx < x+150 and ("体质" in text or "速度" in text):
                candidates.add(y)
        active = np.flatnonzero((green[:, left:left+145] > 60).sum(axis=1) > 5)
        for run in np.split(active, np.where(np.diff(active) > 2)[0]+1):
            if len(run) >= 39:
                bottom = int(run[-1])-6
                candidates = {v for v in candidates if not run[0] <= v <= run[-1]}
                candidates.update(range(bottom, int(run[0])+4, -13))

    def read(pixels):
        strip = Image.fromarray(np.clip(pixels, 0, 255).astype("uint8")).convert("RGB")
        rows, _ = engine(strip.resize((strip.width*4, 56)), use_det=False, use_cls=False)
        return clean(rows[0][0]) if rows and rows[0][1] >= .60 else ""

    extra, positions = [], [0]
    last = -10
    for y in sorted(candidates):
        if y-last < 7 or y < 7 or y+7 > len(rgb):
            continue
        band = np.s_[y-7:y+7, x:x+176]
        if max((green[band] > 60).sum(), (yellow[band] > 60).sum()) < 35:
            continue
        last = y
        line = read(rgb[band])
        if compact:
            start = left + int(reading["slot"] == "衣服")
            def strip(offset, width, mono=True):
                band = np.s_[y-7+offset:y+8+offset, start:start+width]
                return read(g[band]*2-150 if mono else rgb[band])
            choices = [line, strip(0, 158), strip(0, 158, False), strip(0, 102)]
            if not line.startswith("+"):
                choices += [strip(1, 158), strip(1, 158, False), strip(1, 102)]
            choices = [re.sub(r"^(符石|待石):节?害[+]", "伤害+", v) for v in choices]
            line = max(choices, key=lambda v: (len(TOKEN.findall(v)), v.startswith("符石:")))
            line = re.sub(r"^[符待特][石右]石?:", "", line)

        if reading["slot"] in ("头盔", "武器", "项链"):
            def contrast(offset=0, width=158, shift=0):
                return read(g[y-7+offset:y+8+offset, x+shift:x+shift+width]*2-150)
            line = recover_equipment_line(reading["slot"], line, contrast)
        if not line or any(word in line for word in ("临时", "生效", "套装", "效果", "制造者")):
            continue
        if "/" in line or re.search(r"\d+:\d+", line):
            continue
        if "+" in line and line.count("+") > len(TOKEN.findall(line)) and "[" not in line:
            for pixels in (green[band] + g[band]*.5, rgb[y-8:y+6, x:x+176], rgb[y-6:y+8, x:x+176]):
                if not pixels.size:
                    continue
                enhanced = read(pixels)
                if len(TOKEN.findall(enhanced)) > len(TOKEN.findall(line)):
                    line = enhanced
                    break
        extra.append(line)
        positions.append(y)
    if reading["slot"] == "项链":
        for bx, y, text in anchors:
            if bx < x-48 or bx > x+176 or not ("互合" in text or "点伤害" in text):
                continue
            if y < 8 or y+8 >= len(rgb) or any(abs(y-v) < 6 for v in positions):
                continue
            if "互合" in text:
                line = read(g[y-5:y+10, x:x+158]*2-150).split(":")[-1]
            elif "万里横行" in reading["notes"]:
                line = read(g[y-7:y+8, x:x+158]*2-150)
                if not re.fullmatch(r".{0,2}自身\d+点伤害[.。]?", line):
                    continue
                line = re.sub(r"^.*自身(\d+)点伤害.*$", r"伤害+\1", line)
            else:
                continue
            extra.append(line)
            positions.append(y)
    if not extra:
        return reading
    recovered = parse([reading["name"]] + extra, positions)
    if compact:
        # A lost decimal point in a full-image pass must not override the
        # higher-resolution rune reading on the same row.
        for stat, (y, _) in zip(recovered["stats"].splitlines(), recovered["_coords"]):
            if "." not in stat:
                continue
            old = reading["stats"].splitlines()
            for i, (other, _) in enumerate(reading["_coords"]):
                if abs(y-other) <= 5 and old[i] == stat.replace(".", ""):
                    old[i] = stat
            reading["stats"] = "\n".join(old)
    recovered["slot"] = reading["slot"]
    return reconcile(reading, recovered)


def reconcile(first, second):
    """Select one reading per attribute. Never add both scans of the same row."""
    if not first["name"]:
        return second
    result = first.copy()
    result["slot"] = first["slot"] or second["slot"]
    result["notes"] += "\n\n增强识别\n" + second["notes"]
    if first["slot"] and second["slot"] and first["slot"] != second["slot"]:
        return result
    groups = {}
    for reading in (first, second):
        candidate = {}
        for i, line in enumerate(reading["stats"].splitlines()):
            key = TOKEN.fullmatch(line)[1]
            coord = reading["_coords"][i] if "_coords" in reading else (i, 0)
            candidate.setdefault(key, []).append((coord, line))
        for key, rows in candidate.items():
            old = groups.get(key, [])
            # When the same values are read again, keep their shared line coordinates.
            if len(rows) >= len(old) and not (Counter(r for _, r in old) - Counter(r for _, r in rows)):
                groups[key] = rows
    entries = sorted((entry for rows in groups.values() for entry in rows), key=lambda e: e[0])
    if "_coords" in first:
        # The contrast pass can move the center of a label by a few pixels.
        start = 0
        while start < len(entries):
            end = start + 1
            while end < len(entries) and entries[end][0][0] - entries[start][0][0] <= 5:
                end += 1
            entries[start:end] = sorted(entries[start:end], key=lambda e: e[0][1])
            start = end
    result["stats"] = "\n".join(label for _, label in entries)
    if "_coords" in first:
        result["_coords"] = [pos for pos, _ in entries]
    return result


def terms(stats):
    for number, raw in enumerate(stats.splitlines(), 1):
        line = clean(raw)
        pos = 0
        while pos < len(line):
            m = TOKEN.match(line, pos)
            if not m:
                raise ValueError(f"第 {number} 行，请检查此处的属性格式：{line[pos:]}")
            attr, value, bonus, unit = m.groups()
            yield attr + unit, m.group(), Decimal(value) + Decimal(bonus or 0)
            pos = m.end()


def values(stats):
    result = Counter()
    for attr, _, amount in terms(stats):
        result[attr] += amount
    return result


def compare(plans):
    """Return effective items, per-slot contributions and totals, preserving negatives."""
    result = {}
    for name, changes in plans.items():
        items = {**plans[BASE], **changes}
        parts = {}
        total = Counter()
        for slot, item in items.items():
            parts[slot] = {}
            for attr, label, amount in terms(item["stats"]):
                parts[slot].setdefault(attr, []).append(label)
                total[attr] += amount
        result[name] = items, parts, total
    return result


def differences(data, reference, other):
    """Never infer a gain by treating an unrecorded item as zero."""
    items, _, totals = data[other]
    base_items, _, base = data[reference]
    if items.keys() != base_items.keys():
        return None
    delta = totals.copy()
    delta.subtract(base)
    return delta


class Archive:
    def __init__(self, path=None):
        self.path = path or Path(os.environ.get("APPDATA") or Path.home()) / "MHXY" / "gear.db"
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("CREATE TABLE IF NOT EXISTS plans (role TEXT, plan TEXT, PRIMARY KEY(role,plan))")
            db.execute("""CREATE TABLE IF NOT EXISTS items (role TEXT, plan TEXT, slot TEXT,
                       data TEXT, picture BLOB, PRIMARY KEY(role,plan,slot))""")
            if not db.execute("SELECT 1 FROM plans").fetchone():
                db.execute("INSERT INTO plans VALUES (?,?)", ("角色1", BASE))

    def run(self, sql, args=()):
        with closing(sqlite3.connect(self.path)) as db, db:
            return db.execute(sql, args).fetchall()

    def roles(self):
        return [r for r, in self.run("SELECT role FROM plans WHERE plan=? ORDER BY rowid", (BASE,))]

    def create(self, role, plan=BASE):
        self.run("INSERT INTO plans VALUES (?,?)", (role, plan))

    def load(self, role):
        plans = {p: {} for p, in self.run("SELECT plan FROM plans WHERE role=? ORDER BY rowid", (role,))}
        for p, slot, data in self.run("SELECT plan,slot,data FROM items WHERE role=?", (role,)):
            plans[p][slot] = json.loads(data)
        return plans

    def picture(self, role, plan, slot):
        rows = self.run("SELECT picture FROM items WHERE role=? AND plan=? AND slot=?", (role, plan, slot))
        return rows[0][0] if rows else None

    def save(self, role, plan, item, picture=None):
        if item["slot"] not in SLOTS or not item["name"].strip() or not values(item["stats"]):
            raise ValueError("请填写名称、部位和至少一行有效属性")
        self.run("INSERT OR REPLACE INTO items VALUES (?,?,?,?,?)",
                 (role, plan, item["slot"], json.dumps(item, ensure_ascii=False), picture))

    def remove(self, role, plan, slot=None):
        if slot:
            self.run("DELETE FROM items WHERE role=? AND plan=? AND slot=?", (role, plan, slot))
        elif plan != BASE:
            with closing(sqlite3.connect(self.path)) as db, db:
                for table in ("items", "plans"):
                    db.execute(f"DELETE FROM {table} WHERE role=? AND plan=?", (role, plan))
