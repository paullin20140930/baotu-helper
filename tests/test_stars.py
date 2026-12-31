from datetime import datetime
from pathlib import Path
import unittest
import numpy as np
from PIL import Image
from mhxy.spawns import Reader, STAR, KING
from mhxy.stars import identify, NAMES
from mhxy.tiandi import Tiandi

ROOT = Path(__file__).parent / "fixtures" / "stars"


class StarTests(unittest.TestCase):
    def test_names(self):
        self.assertEqual(len(set(NAMES)), 28)
        self.assertEqual(identify("指火猴"), "觜火猴")
        self.assertIsNone(identify("天兵"))

    def test_real_images(self):
        detector = Tiandi(False, False, True)
        game = np.array(Image.open(ROOT / "monkey.jpg"))
        self.assertEqual(len(detector.detect(game)), 1)
        self.assertEqual(detector.names, ["觜火猴"])
        notice = np.array(Image.open(ROOT / "notice.jpg"))
        self.assertFalse(detector.detect(notice))
        reader = Reader(detector.stars.engine)
        when = datetime(2026, 1, 1, 12)
        chat = notice[:, :679]
        reader.update(chat[:410], {STAR, KING}, when, 0)
        self.assertEqual(reader.update(chat, {STAR, KING}, when, 1),
                         [(STAR, ("麒麟山", "月宫", "朱紫国", "宝象国", "方寸山", "长寿郊外", "长寿村"))])

    def test_king_among_ordinary_demon_notices(self):
        from mhxy.ocr import create_engine
        chat = np.array(Image.open(ROOT / "king.jpg"))[:, :681]
        reader = Reader(create_engine())
        when = datetime(2026, 1, 1, 12, 37)
        kinds = {STAR, KING}
        reader.update(chat[:140], kinds, when, 0)
        self.assertEqual(reader.update(chat, kinds, when, 1), [(KING, ("女娲神迹",))])
        self.assertEqual(reader.update(chat, kinds, when, 2), [])

    def test_blue_backgrounds(self):
        detector = Tiandi(False, False, True)
        for file, name in [("crow.jpg", "毕月乌"), ("rooster.jpg", "昴日鸡")]:
            frame = np.array(Image.open(ROOT / file))
            for offset in (0, 1):
                with self.subTest(file=file, offset=offset):
                    self.assertEqual(len(detector.detect(frame[offset:, offset:])), 1)
                    self.assertEqual(detector.names, [name])

    def test_disha_notice(self):
        from mhxy.ocr import create_engine
        from mhxy.spawns import DISHA
        chat = np.array(Image.open(ROOT / "disha.jpg"))
        reader = Reader(create_engine())
        when = datetime(2026, 1, 1, 13, 30)
        kinds = {STAR, KING, DISHA}
        reader.update(chat[:100], kinds, when, 0)
        self.assertEqual(reader.update(chat, kinds, when, 1), [
            (DISHA, ("方寸山", "狮驼岭", "花果山", "龙宫", "蓬莱仙岛",
                     "长寿郊外", "小西天", "柳林坡", "碗子山", "波月洞"))])
