import io
import sqlite3
from pathlib import Path
from PIL import Image
from .recognition import shape_feature, shape_distance, SHAPE_THRESHOLD, empty

class Store:
    def __init__(self, path):
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(str(path))
        self.db.executescript('''CREATE TABLE IF NOT EXISTS kinds(id INTEGER PRIMARY KEY, name TEXT NOT NULL, icon BLOB NOT NULL);
        CREATE TABLE IF NOT EXISTS kind_samples(kind INTEGER, icon BLOB, PRIMARY KEY(kind,icon));
        CREATE TABLE IF NOT EXISTS pages(role TEXT, page INTEGER, updated TEXT, PRIMARY KEY(role,page));
        CREATE TABLE IF NOT EXISTS slots(role TEXT,page INTEGER,slot INTEGER,kind INTEGER,PRIMARY KEY(role,page,slot));''')

    def templates(self):
        groups = {}
        for i, blob in self.db.execute('SELECT id,icon FROM kinds UNION SELECT kind,icon FROM kind_samples WHERE kind IN (SELECT id FROM kinds)'):
            groups.setdefault(i, []).append(shape_feature(Image.open(io.BytesIO(blob))))
        return groups

    def save(self, role, page, images):
        if not role or not 1 <= page <= 20 or len(images)!=20:
            raise ValueError('无效仓库')
        templates=self.templates()
        with self.db:
            self.db.execute('DELETE FROM slots WHERE role=? AND page=?',(role,page))
            for slot,img in enumerate(images):
                if empty(img): continue
                f=shape_feature(img)
                matches=sorted((max(shape_distance(f,t) for t in ts),i) for i,ts in templates.items())
                if matches and matches[0][0] <= SHAPE_THRESHOLD:
                    kind=matches[0][1]
                else:
                    buf=io.BytesIO(); img.save(buf,format='PNG')
                    kind=self.db.execute('INSERT INTO kinds(name,icon) VALUES (?,?)',('未知物品',buf.getvalue())).lastrowid
                    templates[kind]=[]
                if len(templates[kind]) < 12 and not any(shape_distance(f,t)<0.025 for t in templates[kind]):
                    buf=io.BytesIO(); img.save(buf,format='PNG')
                    self.db.execute('INSERT OR IGNORE INTO kind_samples VALUES (?,?)',(kind,buf.getvalue()))
                    templates[kind].append(f)
                self.db.execute('INSERT INTO slots VALUES (?,?,?,?)',(role,page,slot,kind))
            self.db.execute("INSERT OR REPLACE INTO pages VALUES (?,?,datetime('now','localtime'))",(role,page))
