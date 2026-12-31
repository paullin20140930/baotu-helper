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
                                   ("launcher_ready", "登录", (365, 410)),
                                   ("launcher_native", "登录", (409, 581)),
                                   ("downloading", "下载或更新中，等待登录按钮", None),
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

    def test_same_launcher_finishes_downloading(self):
        from unittest.mock import Mock, patch
        from mhxy import game

        path = "mylauncher_x64r.exe"
        stop, messages = game.Event(), game.Queue()
        frames = [Image.fromarray(load_rgb(GAME_LOGIN / (name + ".png")))
                  for name in ("downloading", "waiting_update", "launcher_native")]
        with patch.object(game.ctypes, "windll", create=True) as dll, \
                patch.object(game, "create_engine", return_value=self.engine), \
                patch.object(game, "windows", return_value={1: path}), \
                patch.object(game, "identity", return_value=path), \
                patch.object(game, "caption", return_value="启动器"), \
                patch.object(game, "bounds", return_value=(0, 0, 550, 645)), \
                patch("PIL.ImageGrab.grab", side_effect=frames), \
                patch.object(game, "click_button", return_value=True) as click, \
                patch.object(stop, "wait", side_effect=[False, False, False]), \
                patch.object(game.time, "monotonic", side_effect=[0, 0, 5, 12, 12, 181]):
            dll.user32.GetForegroundWindow.return_value = 1
            game.wait_login(set(), 1, stop, messages)
        for _ in range(2):
            self.assertIn("下载或更新中", messages.get_nowait())
        self.assertIn("已点击「登录」", messages.get_nowait())
        click.assert_called_once()
        self.assertLess(np.linalg.norm(np.subtract(click.call_args.args[-1], (409, 581))), 8)

    def test_my_exe_opens_my_new_with_game_title(self):
        from unittest.mock import patch
        from mhxy import game

        stop, messages = game.Event(), game.Queue()
        path = r"c:\game\my_new.exe"
        frames = [Image.fromarray(load_rgb(GAME_LOGIN / (name + ".png")))
                  for name in ("waiting_update", "launcher_native", "next")]
        with patch.object(game.ctypes, "windll", create=True) as dll, \
                patch.object(game, "create_engine", return_value=self.engine), \
                patch.object(game, "windows", return_value={3: "old", 1: path}), \
                patch.object(game, "identity", return_value=path), \
                patch.object(game, "caption", return_value="梦幻西游 ONLINE"), \
                patch.object(game, "bounds", return_value=(0, 0, 806, 645)), \
                patch("PIL.ImageGrab.grab", side_effect=frames), \
                patch.object(game, "click_button", return_value=True) as click, \
                patch.object(stop, "wait", return_value=False), \
                patch.object(game.time, "monotonic", side_effect=[0, 0, 2, 2, 3, 3, 181]):
            dll.user32.GetForegroundWindow.return_value = 1
            game.wait_login({3}, 1, stop, messages, r"c:\game\my.exe")
        self.assertIn("下载或更新中", messages.get_nowait())
        self.assertIn("已点击「登录」", messages.get_nowait())
        self.assertIn("已点击「下一步」", messages.get_nowait())
        self.assertEqual([c.args[1] for c in click.call_args_list], [1, 1])
