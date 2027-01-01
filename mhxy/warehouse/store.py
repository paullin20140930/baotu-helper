import io
import sqlite3
from functools import lru_cache
from pathlib import Path
from PIL import Image
from .recognition import shape_feature, shape_distance, SHAPE_THRESHOLD, empty

@lru_cache(maxsize=512)
def icon_feature(blob):
    return shape_feature(Image.open(io.BytesIO(blob)))


class Store:
    def __init__(self, path):
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(str(path))
        self.db.executescript('''CREATE TABLE IF NOT EXISTS kinds(id INTEGER PRIMARY KEY, name TEXT NOT NULL, icon BLOB NOT NULL);
        CREATE TABLE IF NOT EXISTS kind_samples(kind INTEGER, icon BLOB, PRIMARY KEY(kind,icon));
        CREATE TABLE IF NOT EXISTS pages(role TEXT, page INTEGER, updated TEXT, PRIMARY KEY(role,page));
        CREATE TABLE IF NOT EXISTS slots(role TEXT,page INTEGER,slot INTEGER,kind INTEGER,PRIMARY KEY(role,page,slot));''')

        self.db.executescript("""CREATE TABLE IF NOT EXISTS confirmed(kind INTEGER, icon BLOB, PRIMARY KEY(kind,icon));
        CREATE TABLE IF NOT EXISTS rejected(kind INTEGER, icon BLOB, PRIMARY KEY(kind,icon));
        CREATE TABLE IF NOT EXISTS item_names(kind INTEGER,icon BLOB,name TEXT,PRIMARY KEY(kind,icon));
        CREATE TABLE IF NOT EXISTS slot_images(role TEXT,page INTEGER,slot INTEGER,icon BLOB,PRIMARY KEY(role,page,slot));""")

    def feedback(self, table):
        groups = {}
        for kind, blob in self.db.execute('SELECT kind,icon FROM '+table):
            groups.setdefault(kind, []).append(icon_feature(blob))
        return groups

    def match(self, f, templates, confirmed, rejected):
        matches = []
        for kind, ts in templates.items():
            trusted = confirmed.get(kind, [])
            if not (trusted or ts):
                continue
            score = min(shape_distance(f,t) for t in trusted) if trusted else max(shape_distance(f,t) for t in ts)
            if any(shape_distance(f,t) <= min(score, .08) for t in rejected.get(kind, [])):
                continue
            if score <= SHAPE_THRESHOLD:
                matches.append((score,kind))
        return min(matches)[1] if matches else None

    def rename(self, kind, name):
        return self.rename_many([kind], name)

    def rename_many(self, kinds, name):
        name = name.strip()
        if not name or name == '未知物品':
            raise ValueError('请输入有效名称')
        with self.db:
            return self._rename_many(kinds, name)

    def _rename_many(self, kinds, name):
        result = None
        selected = sorted(set(kinds))
        if len(selected) > 1 or self.db.execute("SELECT 1 FROM kinds WHERE name=?", (name,)).fetchone():
            # Retain specific names when several items become one broad category.
            for source in selected:
                self.db.execute("""INSERT OR IGNORE INTO item_names
                    SELECT s.kind,i.icon,k.name FROM slots s JOIN slot_images i USING(role,page,slot)
                    JOIN kinds k ON k.id=s.kind WHERE s.kind=? AND k.name NOT IN (?, '未知物品')""",
                    (source, name))
        for kind in selected:
            if self.db.execute('SELECT 1 FROM kinds WHERE id=?',(kind,)).fetchone():
                result = self._rename(kind,name)
        return result

    def _rename(self, kind, name):
        target = self.db.execute('SELECT id FROM kinds WHERE name=? AND id<>? ORDER BY id LIMIT 1',(name,kind)).fetchone()
        # Explicit group naming confirms current examples, never a corrected-out icon.
        self.db.execute("""INSERT OR IGNORE INTO confirmed
            SELECT kind,icon FROM slots JOIN slot_images USING(role,page,slot) WHERE kind=?
            UNION SELECT id,icon FROM kinds WHERE id=?
            EXCEPT SELECT kind,icon FROM rejected WHERE kind=?
            EXCEPT SELECT ?,icon FROM confirmed WHERE kind<>?""", (kind,)*5)
        if target:
            target = target[0]
            self.db.execute("INSERT OR IGNORE INTO item_names SELECT ?,icon,name FROM item_names WHERE kind=?", (target,kind))
            self.db.execute("DELETE FROM item_names WHERE kind=?", (kind,))
            for table in ('kind_samples','confirmed','rejected'):
                self.db.execute('INSERT OR IGNORE INTO '+table+' SELECT ?,icon FROM '+table+' WHERE kind=?',(target,kind))
                self.db.execute('DELETE FROM '+table+' WHERE kind=?',(kind,))
            self.db.execute('UPDATE slots SET kind=? WHERE kind=?',(target,kind))
            self.db.execute('DELETE FROM kinds WHERE id=?',(kind,))
            kind=target
            self.db.execute("DELETE FROM rejected WHERE kind=? AND icon IN (SELECT icon FROM confirmed WHERE kind=?)", (kind,kind))
        self.db.execute('UPDATE kinds SET name=? WHERE id=?',(name,kind))
        return kind

    def correct(self, role, page, slot, name):
        name=name.strip()
        if not name or name=='未知物品': raise ValueError('请输入有效名称')
        with self.db:
            return self._correct(role, page, slot, name)

    def assign(self, kinds, locations, name):
        """Apply whole categories and individual slots in one transaction."""
        name = name.strip()
        if not name or name == '未知物品':
            raise ValueError('请输入有效名称')
        with self.db:
            target = self._rename_many(kinds, name) if kinds else None
            for role, page, slot in locations:
                target = self._correct(role, page, slot, name)
            return target

    def _correct(self, role, page, slot, name):
        row=self.db.execute('SELECT s.kind,i.icon FROM slots s JOIN slot_images i USING(role,page,slot) WHERE s.role=? AND s.page=? AND s.slot=?',(role,page,slot)).fetchone()
        if not row: raise ValueError('旧库存没有单格图片，请重新扫描后纠错')
        old,blob=row
        target=self.db.execute('SELECT id FROM kinds WHERE name=? ORDER BY id LIMIT 1',(name,)).fetchone()
        kind=target[0] if target else self.db.execute('INSERT INTO kinds(name,icon) VALUES (?,?)',(name,blob)).lastrowid
        if old!=kind:
            self.db.execute('INSERT OR IGNORE INTO rejected VALUES (?,?)',(old,blob))
            self.db.execute('DELETE FROM confirmed WHERE kind=? AND icon=?',(old,blob))
        self.db.execute('DELETE FROM confirmed WHERE icon=? AND kind<>?', (blob,kind))
        self.db.execute('DELETE FROM rejected WHERE kind=? AND icon=?',(kind,blob))
        self.db.execute('INSERT OR IGNORE INTO confirmed VALUES (?,?)',(kind,blob))
        self.db.execute('UPDATE slots SET kind=? WHERE role=? AND page=? AND slot=?',(kind,role,page,slot))
        replacement = self.db.execute("""SELECT icon FROM slots JOIN slot_images USING(role,page,slot)
            WHERE kind=? AND icon<>? LIMIT 1""", (old,blob)).fetchone()
        if replacement:
            self.db.execute("UPDATE kinds SET icon=? WHERE id=? AND icon=?", (replacement[0],old,blob))
        return kind

    def templates(self):
        groups = {}
        for i, blob in self.db.execute('SELECT id,icon FROM kinds UNION SELECT kind,icon FROM kind_samples WHERE kind IN (SELECT id FROM kinds) EXCEPT SELECT kind,icon FROM rejected'):
            groups.setdefault(i, []).append(icon_feature(blob))
        for kind, in self.db.execute("SELECT DISTINCT kind FROM confirmed"):
            groups.setdefault(kind, [])
        return groups

    def save(self, role, page, images):
        if not role or not 1 <= page <= 20 or len(images)!=20:
            raise ValueError('无效仓库')
        templates=self.templates()
        confirmed=self.feedback('confirmed'); rejected=self.feedback('rejected')
        with self.db:
            self.db.execute('DELETE FROM slots WHERE role=? AND page=?',(role,page))
            self.db.execute('DELETE FROM slot_images WHERE role=? AND page=?',(role,page))
            for slot,img in enumerate(images):
                if empty(img): continue
                f=shape_feature(img)
                buf=io.BytesIO(); img.save(buf,format='PNG')
                blob = buf.getvalue()
                exact = self.db.execute("SELECT kind FROM confirmed WHERE icon=? LIMIT 1", (blob,)).fetchone()
                kind=exact[0] if exact else self.match(f,templates,confirmed,rejected)
                if kind is None:
                    kind=self.db.execute('INSERT INTO kinds(name,icon) VALUES (?,?)',('未知物品',blob)).lastrowid
                    templates[kind]=[]
                if len(templates[kind]) < 12 and not any(shape_distance(f,t)<0.025 for t in templates[kind]):
                    self.db.execute('INSERT OR IGNORE INTO kind_samples VALUES (?,?)',(kind,blob))
                    templates[kind].append(f)
                self.db.execute('INSERT INTO slot_images VALUES (?,?,?,?)',(role,page,slot,blob))
                self.db.execute('INSERT INTO slots VALUES (?,?,?,?)',(role,page,slot,kind))
            self.db.execute("INSERT OR REPLACE INTO pages VALUES (?,?,datetime('now','localtime'))",(role,page))

    def roles(self):
        return [row[0] for row in self.db.execute(
            "SELECT role FROM pages GROUP BY role ORDER BY MAX(updated) DESC, role")]

    def names(self):
        return [row[0] for row in self.db.execute(
            "SELECT k.name FROM kinds k LEFT JOIN slots s ON s.kind=k.id "
            "WHERE k.name <> '未知物品' GROUP BY k.name ORDER BY COUNT(s.slot) DESC, k.name")]

    def inventory(self, text, unknown=False):
        sql = ("SELECT k.id,k.name,k.icon,s.role,s.page,s.slot FROM slots s "
               "JOIN kinds k ON k.id=s.kind WHERE 1")
        args = []
        if unknown:
            sql += " AND k.name='未知物品'"
        for term in text.split():
            sql += " AND (instr(lower(k.name),lower(?)) OR instr(lower(s.role),lower(?)))"
            args.extend((term, term))
        return self.db.execute(sql + " ORDER BY k.name,k.id,s.role,s.page,s.slot", args)
