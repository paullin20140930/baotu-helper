import io
import sqlite3
from pathlib import Path
from PIL import Image
from .recognition import feature, distance, empty

class Store:
    def __init__(self, path):
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(str(path))
        self.db.executescript('''CREATE TABLE IF NOT EXISTS kinds(id INTEGER PRIMARY KEY, name TEXT NOT NULL, icon BLOB NOT NULL);
        CREATE TABLE IF NOT EXISTS pages(role TEXT, page INTEGER, updated TEXT, PRIMARY KEY(role,page));
        CREATE TABLE IF NOT EXISTS slots(role TEXT,page INTEGER,slot INTEGER,kind INTEGER,PRIMARY KEY(role,page,slot));''')

    def templates(self):
        return [(i,feature(Image.open(io.BytesIO(blob)))) for i,blob in self.db.execute('SELECT id,icon FROM kinds')]

    def save(self, role, page, images):
        if not role or not 1 <= page <= 20 or len(images)!=20:
            raise ValueError('无效仓库')
        templates=self.templates()
        with self.db:
            self.db.execute('DELETE FROM slots WHERE role=? AND page=?',(role,page))
            for slot,img in enumerate(images):
                if empty(img): continue
                f=feature(img)
                matches=sorted((distance(f,t),i) for i,t in templates)
                if matches and matches[0][0] < 8 and (len(matches)==1 or matches[1][0]-matches[0][0]>2):
                    kind=matches[0][1]
                else:
                    buf=io.BytesIO(); img.save(buf,format='PNG')
                    kind=self.db.execute('INSERT INTO kinds(name,icon) VALUES (?,?)',('未知物品',buf.getvalue())).lastrowid
                    templates.append((kind,f))
                self.db.execute('INSERT INTO slots VALUES (?,?,?,?)',(role,page,slot,kind))
            self.db.execute("INSERT OR REPLACE INTO pages VALUES (?,?,datetime('now','localtime'))",(role,page))
