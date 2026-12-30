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
NAMES = {"乾坤帽": "头盔", "枫华戒": "戒指", "追星踏月": "鞋子", "四法青云": "武器",
         "芝兰佩": "佩饰", "翠叶环": "耳饰", "命魂之玉": "命魂之玉"}


def clean(text):
    return "".join(unicodedata.normalize("NFKC", text).split()).replace("【", "[").replace("】", "]")


def parse(lines):
    """Propose editable rows. Ignore dated buffs and shared bonuses."""
    raw = "\n".join(lines)
    lines = [clean(line) for line in lines if line.strip()]
    heading = "".join(lines[:2])
    name = next((n for n in NAMES if n in heading), lines[0] if lines else "")
    text = "|".join(lines)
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
    text = re.sub(r"(符石|星位|星相互合|熔炼效果):", "", text)
    text = re.sub(r"(防御|命中|伤害|气血|速度|敏捷)\|(?=[+-])", r"\1", text)
    if slot == "武器":
        text = re.sub(r"\|([+]\d+)伤害", r"|命中\1伤害", text, count=1)
    if slot == "鞋子":
        text = text.replace("捷+", "敏捷+").replace("敏敏捷", "敏捷")
    rows = []
    for line in text.split("|"):
        if "套装效果" in line and slot in SLOTS[6:10]:
            break
        if any(x in line for x in ("临时", "已生效", "未生效", "奇袭", ":", "制造者", "套装效果")):
            continue
        reverse = re.fullmatch(r"([+-]\d+)(" + "|".join(ATTRS) + ")", line)
        if reverse:
            line = reverse[2] + reverse[1]
        for m in TOKEN.finditer(line):
            if m.start() and line[m.start()-1] == "时":
                continue
            rows.append(m.group())
    return dict(name=name, slot=slot, stats="\n".join(rows), notes=raw)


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
    first, second = [parse([row[1] for row in engine(img)[0] or []]) for img in (pixels, green)]
    return reconcile(first, second)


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
        for line in reading["stats"].splitlines():
            key = TOKEN.fullmatch(line)[1]
            candidate.setdefault(key, []).append(line)
        for key, rows in candidate.items():
            old = groups.get(key, [])
            if len(rows) > len(old) and all(rows.count(r) >= old.count(r) for r in old):
                groups[key] = rows
    result["stats"] = "\n".join(row for rows in groups.values() for row in rows)
    return result


def values(stats):
    result = Counter()
    for line in stats.splitlines():
        line = clean(line)
        if not line:
            continue
        m = TOKEN.fullmatch(line)
        if not m:
            raise ValueError("请检查属性格式或移到备注：" + line)
        attr, value, bonus, unit = m.groups()
        result[attr + unit] += Decimal(value) + Decimal(bonus or 0)
    return result


def compare(plans):
    """Return effective items, per-slot contributions and totals, preserving negatives."""
    result = {}
    for name, changes in plans.items():
        items = {**plans[BASE], **changes}
        parts = {slot: values(item["stats"]) for slot, item in items.items()}
        total = Counter()
        for part in parts.values():
            total.update(part)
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
