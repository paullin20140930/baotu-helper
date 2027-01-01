from datetime import datetime
import unittest
from unittest.mock import Mock

import numpy as np
from tests.fixture_paths import NOTICES, STARS, load_rgb
from mhxy.spawns import DISHA, Reader, STAR, KING
from mhxy.stars import identify, NAMES
from mhxy.tiandi import Tiandi


class StarTests(unittest.TestCase):
    def test_names(self):
        self.assertEqual(len(set(NAMES)), 28)
        self.assertEqual(identify("指火猴"), "觜火猴")
        self.assertIsNone(identify("天兵"))

    def test_real_images(self):
        detector = Tiandi(False, False, True)
        game = load_rgb(STARS / "monkey.jpg")
        self.assertEqual(len(detector.detect(game)), 1)
        self.assertEqual(detector.names, ["觜火猴"])
        notice = load_rgb(NOTICES / "stars.jpg")
        self.assertFalse(detector.detect(notice))
        reader = Reader(detector.stars.engine)
        when = datetime(2026, 1, 1, 12)
        chat = notice[:, :679]
        reader.update(chat[:410], {STAR, KING}, when, 0)
        self.assertEqual(reader.update(chat, {STAR, KING}, when, 1),
                         [(STAR, ("麒麟山", "月宫", "朱紫国", "宝象国", "方寸山", "长寿郊外", "长寿村"))])

    def test_narrow_wrapped_star_skips_unrelated_ocr(self):
        from mhxy.notice import star_filter
        chat = load_rgb(NOTICES / "star_wrap.png")
        self.assertEqual(star_filter()(chat), 1)
        reader = Reader(Mock())
        reader.read = Mock(return_value=(STAR, ("花果山",)))
        when = datetime(2026, 1, 1, 16, 0, 30)
        reader.update(np.zeros((10, chat.shape[1], 3), dtype=np.uint8), {STAR}, when, 0)
        self.assertEqual(reader.update(chat, {STAR}, when, 1), [(STAR, ("花果山",))])
        reader.read.assert_called_once()

    def test_narrow_wrapped_star_recovers_all_locations(self):
        from mhxy.ocr import create_engine
        chat = load_rgb(NOTICES / "star_wrap.png")
        reader = Reader(create_engine(threads=1))
        when = datetime(2026, 1, 1, 16, 0, 30)
        reader.update(np.zeros((10, chat.shape[1], 3), dtype=np.uint8), {STAR}, when, 0)
        self.assertEqual(reader.update(chat, {STAR}, when, 1), [
            (STAR, ("普陀山", "女儿村", "东海湾", "朱紫国", "龙宫", "花果山", "蓬莱仙岛"))])

    def test_star_only_does_not_ocr_unrelated_system_messages(self):
        from mhxy.notice import star_filter
        chat = load_rgb(NOTICES / "demon_king.jpg")[:, :681]
        self.assertEqual(star_filter()(chat), 0)
        reader = Reader(Mock())
        reader.read = Mock(return_value=None)
        when = datetime(2026, 1, 1, 16, 0, 30)
        reader.update(np.zeros((10, chat.shape[1], 3), dtype=np.uint8), {STAR}, when, 0)
        self.assertEqual(reader.update(chat, {STAR}, when, 1), [])
        reader.read.assert_not_called()

    def test_king_among_ordinary_demon_notices(self):
        from mhxy.ocr import create_engine
        chat = load_rgb(NOTICES / "demon_king.jpg")[:, :681]
        reader = Reader(create_engine())
        when = datetime(2026, 1, 1, 12, 37)
        kinds = {STAR, KING}
        reader.update(chat[:140], kinds, when, 0)
        self.assertEqual(reader.update(chat, kinds, when, 1), [(KING, ("女娲神迹",))])
        self.assertEqual(reader.update(chat, kinds, when, 2), [])

    def test_blue_backgrounds(self):
        detector = Tiandi(False, False, True)
        for file, name in [("crow.jpg", "毕月乌"), ("rooster.jpg", "昴日鸡")]:
            frame = load_rgb(STARS / file)
            for offset in (0, 1):
                with self.subTest(file=file, offset=offset):
                    self.assertEqual(len(detector.detect(frame[offset:, offset:])), 1)
                    self.assertEqual(detector.names, [name])

    def test_disha_notice(self):
        from mhxy.ocr import create_engine
        chat = load_rgb(NOTICES / "disha_fangcun.jpg")
        reader = Reader(create_engine())
        when = datetime(2026, 1, 1, 13, 30)
        kinds = {STAR, KING, DISHA}
        reader.update(chat[:100], kinds, when, 0)
        self.assertEqual(reader.update(chat, kinds, when, 1), [
            (DISHA, ("方寸山", "狮驼岭", "花果山", "龙宫", "蓬莱仙岛",
                     "长寿郊外", "小西天", "柳林坡", "碗子山", "波月洞"))])

    def test_disha_full_desktop(self):
        from mhxy.ocr import create_engine
        chat = load_rgb(NOTICES / "disha_huaguoshan.jpg")[:, :570]
        reader = Reader(create_engine())
        events = reader.update(chat, {STAR, KING, DISHA}, datetime(2026, 1, 1, 12, 30), 0, preview=True)
        self.assertEqual(events, [(DISHA, ("花果山", "比丘国", "长寿郊外", "小西天", "女儿村",
                                          "魔王寨", "碗子山", "波月洞", "女娲神迹"))])
