from datetime import date, datetime, timedelta
from hashlib import sha256
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from PIL import Image

from tests.fixture_paths import MARKET
from mhxy.market.batch import combine
from mhxy.market.history import History, PERIODS
from mhxy.market.scan import Review
from mhxy.market.session import additions, correct
from mhxy.market.watch import FolderWatch


class HistoryTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name).resolve()
        self.file = self.folder / "data/market.db"
        self.db = History(self.file)
        self.today = date.today()

    def add(self, name, age=0):
        path = self.folder / name
        path.write_bytes(name.encode())
        stamp = datetime.combine(self.today - timedelta(days=age), datetime.min.time()).timestamp()
        os.utime(path, (stamp, stamp))
        digest = sha256(path.read_bytes()).digest()
        review = Review("第3格 报价", "buy", "吸血", "800000", Image.new("RGB", (10, 5), "blue"))
        scan = ([("sell", "吸血", 855555)], [review, "未识别"])
        self.db.add(self.folder, {path: digest}, {path: scan})
        return path

    def test_reopen_and_correct(self):
        path = self.add("截图.png", 6)
        known, scans = History(self.file).load(self.folder, 7)
        issue = scans[path][1][0]
        self.assertEqual(issue.fields, ("求购", "吸血", "800000"))
        self.assertEqual(issue.preview.getpixel((0, 0)), (0, 0, 255))
        correct(scans, path, 0, True, "buy", "吸血", "810000")
        correct(scans, path, 0, False, "sell", "吸血", "850000")
        self.db.edit(self.folder, known[path], scans[path])
        path.unlink()
        reopened = History(self.file)
        self.assertEqual(reopened.load(self.folder, 7)[1][path],
                         ([("sell", "吸血", 850000), ("buy", "吸血", 810000)], ["未识别"]))
        self.assertFalse(reopened.load(self.folder, 3)[1])

    def test_periods_and_scoped_clear(self):
        for age in (0, 2, 6, 29, 30):
            self.add(str(age)+".jpg", age)
        for days, count in zip(PERIODS.values(), range(1, 6)):
            known, scans = self.db.load(self.folder, days)
            self.assertEqual(len(known), 5)
            self.assertEqual(len(scans), count)
        self.assertEqual(self.db.load(self.folder / "其他服务器", None), ({}, {}))
        known, scans = self.db.load(self.folder, 7)
        self.db.remove(self.folder, [known[p] for p in scans])
        self.assertEqual(len(self.db.load(self.folder, None)[1]), 2)

    def test_renamed_old_image_skips_ocr(self):
        path = self.add("old.png", 10)
        known, scans = History(self.file).load(self.folder, 7)
        self.assertFalse(scans)
        path.rename(self.folder/"renamed.png")
        with patch("mhxy.market.session.scan_files") as ocr:
            self.assertEqual(additions([self.folder], "auto", known, print), ({}, {}, 1))
            ocr.assert_not_called()

    def test_watch_catches_offline_additions_only(self):
        (self.folder/"existing.jpg").write_bytes(b"old")
        self.db.restore_watch(self.folder, FolderWatch(self.folder))
        path = self.add("new.jpg")
        watch = FolderWatch(self.folder)
        self.db.restore_watch(self.folder, watch)
        self.assertFalse(watch.ready())
        self.assertEqual(watch.ready(), [path])
        watch.mark([path])
        self.db.add(self.folder, {}, {}, watch.done)
        self.db.remove(self.folder, self.db.load(self.folder, None)[0].values())
        watch = FolderWatch(self.folder)
        History(self.file).restore_watch(self.folder, watch)
        self.assertFalse(watch.ready())
        self.assertFalse(watch.ready())

    @unittest.skipUnless(os.getenv("MARKET_OCR_TEST") == "1", "需启用真实 OCR")
    def test_real_market_restore(self):
        folder = MARKET
        fresh, scans, _ = additions([folder], "auto", {}, lambda _: None)
        self.db.add(folder, fresh, scans)
        known, restored = History(self.file).load(folder, None)
        self.assertEqual(combine(restored), combine(scans))
        with patch("mhxy.market.session.scan_files") as ocr:
            self.assertEqual(additions([folder], "auto", known, print)[2], 5)
            ocr.assert_not_called()
