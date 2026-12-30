"""Local, folder-scoped OCR results. Never deserialize executable objects."""
from base64 import b64decode, b64encode
from contextlib import closing, contextmanager
from datetime import date, timedelta
from io import BytesIO
import json
import os
from pathlib import Path
import sqlite3

from PIL import Image

from .scan import Review

PERIODS = {"今天": 1, "近 3 天": 3, "近 7 天": 7, "近 30 天": 30, "全部历史": None}


def encode(scan):
    rows, issues = scan
    pending = []
    for issue in issues:
        preview = None
        if getattr(issue, "preview", None) is not None:
            data = BytesIO()
            issue.preview.save(data, format="PNG")
            preview = b64encode(data.getvalue()).decode("ascii")
        pending.append((str(issue), getattr(issue, "fields", None), preview))
    return json.dumps([rows, pending], ensure_ascii=False)


def decode(payload):
    rows, pending = json.loads(payload)
    issues = []
    for message, fields, preview in pending:
        if fields is None:
            issues.append(message)
            continue
        if preview:
            with Image.open(BytesIO(b64decode(preview))) as im:
                preview = im.copy()
        side, name, price = fields
        issues.append(Review(message, "buy" if side == "求购" else "sell", name, price, preview))
    return [tuple(row) for row in rows], issues


class History:
    def __init__(self, file):
        self.file = file
        file.parent.mkdir(parents=True, exist_ok=True)
        with self.connection() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS shots (
                    folder TEXT NOT NULL, path TEXT NOT NULL, digest BLOB NOT NULL,
                    day TEXT NOT NULL, payload TEXT NOT NULL,
                    PRIMARY KEY(folder, digest), UNIQUE(folder, path)
                );
                CREATE TABLE IF NOT EXISTS folders (
                    folder TEXT PRIMARY KEY, baseline TEXT NOT NULL
                );
            """)

    @contextmanager
    def connection(self):
        with closing(sqlite3.connect(str(self.file))) as db, db:
            yield db

    def restore_watch(self, folder, watcher):
        # First selection ignores existing files. Later starts catch up on files
        # added while closed, without treating a removed quote as a new file.
        key = os.path.normcase(str(folder))
        with self.connection() as db:
            row = db.execute("SELECT baseline FROM folders WHERE folder=?", (key,)).fetchone()
            if row is None:
                self.snapshot(db, key, watcher.done)
            else:
                watcher.done = {folder / name: tuple(stamp) for name, stamp in json.loads(row[0]).items()}

    @staticmethod
    def snapshot(db, key, done):
        data = json.dumps({p.name: stamp for p, stamp in done.items()})
        db.execute("INSERT OR REPLACE INTO folders VALUES (?,?)", (key, data))

    def add(self, folder, fresh, scans, done=None):
        key = os.path.normcase(str(folder))
        dates = {}
        with self.connection() as db:
            for path, digest in fresh.items():
                dates[path] = date.fromtimestamp(path.stat().st_mtime)
                day = dates[path].isoformat()
                db.execute("INSERT INTO shots VALUES (?,?,?,?,?)",
                           (key, str(path), digest, day, encode(scans[path])))
            if done is not None:
                self.snapshot(db, key, done)
        return dates

    def load(self, folder, days, today=None):
        key = os.path.normcase(str(folder))
        today = today or date.today()
        since = (today - timedelta(days=days-1)).isoformat() if days else ""
        with self.connection() as db:
            # Even out-of-range screenshots must participate in deduplication.
            known = {Path(p): digest for p, digest in db.execute(
                "SELECT path,digest FROM shots WHERE folder=?", (key,))}
            scans = {Path(p): decode(payload) for p, payload in db.execute(
                "SELECT path,payload FROM shots WHERE folder=? AND day>=? ORDER BY rowid",
                (key, since))}
        return known, scans

    def edit(self, folder, digest, scan):
        with self.connection() as db:
            changed = db.execute("UPDATE shots SET payload=? WHERE folder=? AND digest=?",
                                 (encode(scan), os.path.normcase(str(folder)), digest))
            if not changed.rowcount:
                raise ValueError("记录已移除，请重新加载行情")

    def remove(self, folder, digests):
        with self.connection() as db:
            db.executemany("DELETE FROM shots WHERE folder=? AND digest=?",
                           [(os.path.normcase(str(folder)), digest) for digest in digests])
