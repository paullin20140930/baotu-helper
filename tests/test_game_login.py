import unittest
from unittest.mock import Mock, patch

import numpy as np
from PIL import Image

from mhxy import game, game_login


class LoginTests(unittest.TestCase):
    def test_angled_button_and_download_veto(self):
        image = Image.new("RGB", (400, 256))
        mask = game_login._LOGIN > .28
        button = np.full((32, 32, 3), (70, 145, 20), dtype=np.uint8)
        button[mask] = 255
        image.paste(Image.fromarray(button), (343, 205))
        engine = Mock(return_value=([], None))
        self.assertEqual(game_login.login_step(image, True, engine), ("登录", (359, 221)))
        engine.return_value = ([(None, "下载中", .99)], None)
        self.assertEqual(game_login.login_step(image, True, engine), ("等待启动器", None))

    @patch.object(game_login.cv2, "QRCodeDetector")
    def test_only_login_qr_counts(self, detector):
        image = Image.new("RGB", (800, 600))
        box = [[290, 60], [390, 60], [390, 100], [290, 100]]
        engine = Mock(return_value=([(box, "普通登录", .99), (box, "扫码登录", .99)], None))
        detect = detector.return_value.detect
        detect.return_value = False, None
        self.assertEqual(game_login.login_step(image, False, engine), ("扫码登录", (500, 230)))
        detect.return_value = True, np.array([[[250, 260], [360, 260], [360, 370], [250, 370]]], np.float32)
        self.assertEqual(game_login.login_step(image, False, engine), ("扫码就绪", None))
        engine.return_value = ([(box, "联系客服", .99)], None)
        self.assertEqual(game_login.login_step(image, False, engine), ("等待登录页", None))

    @patch.object(game, "create_engine")
    @patch.object(game, "tile", return_value=2)
    @patch.object(game, "advance_login", side_effect=[None, "登录", "登录", "扫码就绪", "扫码就绪"])
    @patch.object(game, "windows", side_effect=[
        {9:"old", 1:"launcher", 2:"launcher"},
        {9:"old", 1:"launcher", 2:"launcher", 3:"game"},
        {9:"old", 3:"game", 4:"game"}])
    def test_wait_for_both_new_clients(self, windows, advance, tile, engine):
        stop = Mock()
        stop.is_set.return_value = False
        game.wait_login({9}, 2, stop, game.Queue())
        self.assertEqual([c.args[0] for c in advance.call_args_list], [1, 2, 1, 3, 4])
        tile.assert_called_once_with({3:"game", 4:"game"})

    @patch.object(game, "create_engine")
    @patch.object(game, "windows")
    def test_cancel(self, windows, engine):
        stop = game.Event()
        stop.set()
        game.wait_login(set(), 2, stop, game.Queue())
        windows.assert_not_called()


    def test_next_button_is_relative_to_lower_right(self):
        image = Image.new("RGB", (800, 600))
        box = [[44, 50], [116, 50], [116, 80], [44, 80]]
        engine = Mock(return_value=([(box, "下 一 步", .95)], None))
        self.assertEqual(game_login.login_step(image, False, engine), ("下一步", (688, 545)))
        engine.return_value = ([(box, "下一步", .65)], None)
        self.assertEqual(game_login.login_step(image, False, engine), ("等待登录页", None))

    def test_text_launcher_requires_green_button(self):
        image = Image.new("RGB", (400, 300))
        box = [[195, 120], [285, 120], [285, 180], [195, 180]]
        engine = Mock(return_value=([(box, "登录游戏", .94)], None))
        self.assertIsNone(game_login.launcher_button(image, engine))
        image.paste((70, 145, 20), (305, 238, 350, 282))
        self.assertEqual(game_login.launcher_button(image, engine), (328, 260))

    @patch.object(game, "create_engine")
    @patch.object(game, "tile", return_value=5)
    @patch.object(game, "advance_login", side_effect=["登录"]*5 + ["下一步"]*5 + ["扫码就绪"]*5)
    def test_five_new_logins_ignore_existing_game(self, advance, tile, engine):
        old = {99: "game"}
        launchers = dict.fromkeys(range(1, 6), "launcher")
        clients = dict.fromkeys(range(6, 11), "game")
        stop = Mock()
        stop.is_set.return_value = False
        with patch.object(game, "windows", side_effect=[{**old, **new} for new in
                                                       (launchers, clients, clients)]):
            game.wait_login(set(old), 5, stop, game.Queue())
        self.assertEqual([call.args[0] for call in advance.call_args_list],
                         list(launchers) + list(clients)*2)
        tile.assert_called_once_with(clients)
