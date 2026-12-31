"""Check real phone-photo crops without storing a login code or account data."""
import os
import unittest

import cv2
import numpy as np
from PIL import Image

from mhxy.game_exit import exit_point
from mhxy.game_login import login_step
from mhxy.ocr import create_engine
from tests.fixture_paths import GAME_LOGIN, load_rgb


@unittest.skipUnless(os.getenv("MARKET_OCR_TEST") == "1", "需启用真实 OCR")
class LoginPhotos(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.engine = create_engine()

    def test_launch(self):
        for name, step, center in [("launcher", "登录", (269, 352)),
                                   ("downloading", "等待启动器", None),
                                   ("next", "下一步", (703, 601))]:
            with self.subTest(name=name):
                with Image.open(GAME_LOGIN / (name + ".png")) as image:
                    actual, point = login_step(image.convert("RGB"), name != "next", self.engine)
                self.assertEqual(actual, step)
                if center:
                    self.assertLess(np.linalg.norm(np.subtract(point, center)), 8)
                else:
                    self.assertIsNone(point)

    def test_scan_tab(self):
        frame = np.zeros((647, 746, 3), np.uint8)
        frame[238:295, 220:551] = load_rgb(GAME_LOGIN / "qr_login.png")
        self.assertEqual(login_step(Image.fromarray(frame), False, self.engine)[0], "扫码登录")
        code = cv2.QRCodeEncoder_create().encode("fixture-only")
        frame[302:418, 246:362] = cv2.resize(code, (116, 116), interpolation=cv2.INTER_NEAREST)[:, :, None]
        self.assertEqual(login_step(Image.fromarray(frame), False, self.engine), ("扫码就绪", None))

    def test_exit_confirmation(self):
        frame = np.zeros((786, 960, 3), np.uint8)
        frame[198:252, 320:630] = load_rgb(GAME_LOGIN / "exit_title.png")
        frame[337:640, 287:677] = load_rgb(GAME_LOGIN / "exit.png")
        rows, _ = self.engine(frame[:, :, ::-1].copy())
        point = exit_point(rows, Image.fromarray(frame))
        self.assertIsNotNone(point)
        self.assertLess(np.linalg.norm(np.subtract(point, (327, 619))), 7)
