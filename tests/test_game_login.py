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
        self.assertEqual(game_login.login_step(image, True, engine), ("下载或更新中，等待登录按钮", None))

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

    @patch.object(game.ctypes, "windll", create=True)
    def test_configured_owned_launcher_is_not_a_close_target(self, dll):
        user = dll.user32
        user.GetWindow.return_value = 18
        def size(hwnd, rect):
            rect._obj.right, rect._obj.bottom = 1000, 690
            return 1
        user.GetWindowRect.side_effect = size
        path = game.launcher_target(r"C:\Game\Launch.EXE")
        with patch.object(game, "caption", return_value="登录器"), patch.object(
                game, "executable", return_value=path):
            self.assertEqual(game.identity(42, True, path), path)
            self.assertIsNone(game.identity(42, True, "other.exe"))
            self.assertIsNone(game.identity(42))

    @patch.object(game, "create_engine")
    @patch.object(game, "advance_login")
    def test_retry_stuck_launcher_once(self, advance, engine):
        stop = Mock()
        stop.is_set.return_value = False
        advance.side_effect = ["登录", "登录", "扫码就绪"]
        snapshots = [{1:"launch"}]*4 + [{1:"launch", 2:"game"}]
        with patch.object(game, "windows", side_effect=snapshots), patch.object(
                game.time, "monotonic", side_effect=[0, 0, 0, 1, 1, 9, 9, 9, 19, 20]):
            game.wait_login(set(), 1, stop, game.Queue())
        self.assertEqual([call.args[0] for call in advance.call_args_list], [1, 1, 2])

    @patch.object(game, "create_engine")
    @patch.object(game, "advance_login", side_effect=["登录", "扫码就绪"])
    def test_no_retry_after_client_appears(self, advance, engine):
        stop = Mock()
        stop.is_set.return_value = False
        with patch.object(game, "windows", side_effect=[{1:"launch"}, {1:"launch", 2:"game"}]), \
                patch.object(game.time, "monotonic", side_effect=[0, 0, 0, 15]):
            game.wait_login(set(), 1, stop, game.Queue())
        self.assertEqual([call.args[0] for call in advance.call_args_list], [1, 2])

    @patch.object(game.ctypes, "windll", create=True)
    def test_old_game_recreated_or_owned_windows_never_get_focus(self, dll):
        user = dll.user32
        user.EnumWindows.side_effect = lambda visit, _: all(visit(h, 0) for h in (1, 2))
        user.GetAncestor.side_effect = lambda h, flag: {4: 1}.get(h.value, h.value)
        pids = {1: 100, 3: 100, 4: 101, 5: 102}
        with patch.object(game.ctypes, "WINFUNCTYPE", create=True, return_value=lambda f: f), \
                patch.object(game, "caption", side_effect=lambda h: "" if h == 2 else "梦幻西游 ONLINE"), \
                patch.object(game, "window_pid", side_effect=pids.get):
            before = game.ExistingWindows(2)
            for h in (1, 2, 3, 4):
                self.assertIn(h, before)
                game.advance_login(h, "game", None, game.Event(), set(), before=before)
            self.assertNotIn(5, before)
        user.ShowWindowAsync.assert_not_called()
        user.SetForegroundWindow.assert_not_called()

    def test_return_window_does_not_activate_or_move_old_game(self):
        user = Mock()
        user.GetForegroundWindow.return_value = 42
        user.IsIconic.return_value = False
        user.GetWindowLongW.return_value = 0
        game.prepare_return_window(user, 42, 7)
        assistant, launcher, *rest = user.SetWindowPos.call_args.args
        self.assertEqual((assistant.value, launcher.value), (7, 42))
        self.assertEqual(rest[-1] & 0x13, 0x13)
        user.SetForegroundWindow.assert_not_called()
        user.GetForegroundWindow.return_value = 99
        game.prepare_return_window(user, 42, 7)
        user.SetWindowPos.assert_called_once()

    @patch.object(game.ctypes, "windll", create=True)
    def test_my_new_role_window_is_not_a_launcher(self, dll):
        with patch.object(game, "caption", return_value="梦幻西游 ONLINE - 已登录角色"):
            result = game.advance_login(1, "my_new.exe", None, game.Event(), set(), "my.exe")
        self.assertEqual(result, "跳过非登录窗口")
        dll.user32.SetForegroundWindow.assert_not_called()

    @patch.object(game.ctypes, "windll", create=True)
    def test_launcher_surfaces_count_once_but_independent_launchers_remain(self, dll):
        user = dll.user32
        user.GetForegroundWindow.return_value = 12
        owners = {11: 10}
        user.GetAncestor.side_effect = lambda h, flag: owners.get(h.value, h.value)
        before = game.ExistingWindows.__new__(game.ExistingWindows)
        before.handles, before.game_pids = {1}, {100}
        pids = {10: 200, 11: 201, 12: 200, 13: 300, 14: 300}
        detected = {1: "mhtab.exe", 10: "my_new.exe", 11: "my_new.exe", 12: "my_new.exe"}
        sizes = {10: (1000, 700), 11: (500, 300), 12: (400, 400)}
        def bounds(user, handle):
            return (0, 0, *sizes.get(handle.value, (800, 600)))
        with patch.object(game, "windows", return_value=detected), \
                patch.object(game, "window_pid", side_effect=pids.get), \
                patch.object(game, "bounds", side_effect=bounds):
            log = Mock()
            self.assertEqual(game.launch_windows(before, "my.exe", log), {10: "my_new.exe"})
            self.assertIn("选用窗口 10", log.record.call_args.args[1])
            detected[13] = "my_new.exe"
            self.assertEqual(set(game.launch_windows(before, "my.exe")), {10, 13})
            detected[13] = detected[14] = "mhtab.exe"
            self.assertEqual(set(game.launch_windows(before, "my.exe")), {10, 13, 14})
