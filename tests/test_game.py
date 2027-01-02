from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch
from PIL import Image

from mhxy import game
from mhxy.game_exit import exit_point, click_button
from tests.fixture_paths import GAME_LOGIN, NOTICES, STARS, TIANDI


@patch("mhxy.game.ttk.Combobox", Mock())
class GameTests(unittest.TestCase):
    def test_layout(self):
        self.assertEqual(list(game.layout((0,0,1800,1000), 5)), [
            (0,0,600,500), (600,0,600,500), (1200,0,600,500),
            (300,500,600,500), (900,500,600,500)])

    def test_exit_confirmation_reminds_to_expand_menu_tabs(self):
        message = game.exit_confirmation(3)
        self.assertIn("3 个窗口", message)
        for text in ("展开", "Menu", "标签栏", "关闭 X", "自动", "无法拆分退出"):
            self.assertIn(text, message)

    def test_detects_collapsed_menu_button_only(self):
        with Image.open(GAME_LOGIN / "collapsed_tabs.png") as image:
            self.assertEqual(game.collapsed_menu_button(image), (761, 14))
        for path in (STARS / "monkey.jpg", NOTICES / "stars.jpg",
                     NOTICES / "disha_huaguoshan.jpg", TIANDI / "dizhou_bottom.jpg"):
            with self.subTest(path=path.name), Image.open(path) as image:
                self.assertIsNone(game.collapsed_menu_button(image))

    @patch.object(game, "identity", return_value="game")
    @patch.object(game, "window_pid", return_value=11)
    @patch.object(game, "click_button", return_value=True)
    def test_expands_collapsed_menu_with_verified_click(self, click, pid, identity):
        with Image.open(GAME_LOGIN / "collapsed_tabs.png") as source:
            image = source.convert("RGB")
        user, log = Mock(), Mock()
        box = (28, 47, 839, 732)
        self.assertTrue(game._expand_exit_menu(user, 7, ("game", 11, "A"), box, image, log))
        self.assertEqual(click.call_args.args[:3], (user, 7, "game"))
        self.assertEqual(click.call_args.args[4:6], (box, (761, 14)))
        log.assert_called_once()

    def test_dropdown(self):
        controls = game.GameControls(Mock(), Mock(), Mock())
        controls.count.current.return_value = 2
        with TemporaryDirectory() as folder, patch.object(game, "SETTINGS", Path(folder)/"game.json"):
            controls.change_count(None)
            self.assertEqual(game.settings()["count"], 3)

    def test_settings(self):
        controls = game.GameControls(Mock(), Mock(), Mock())
        with TemporaryDirectory() as folder, patch.object(game, "SETTINGS", Path(folder)/"game.json"):
            for data in [dict(client="game.exe", count=5), dict(launcher="梦幻.exe", count=5)]:
                self.assertTrue(controls.save(data))
                self.assertEqual(game.settings(), data)
            controls.save(dict(launcher="bad.exe", count=99))
            self.assertEqual(game.settings(), {})

    @patch.object(game.ctypes, "windll", create=True)
    def test_launch(self, dll):
        controls = game.GameControls(Mock(), Mock(), Mock())
        controls.data = dict(launcher="梦幻.exe", count=3)
        controls.before = {4}
        controls.header.after.side_effect = lambda ms, fn, *args: fn(*args)
        shell = dll.shell32.ShellExecuteW
        shell.return_value = 42
        snapshots = [dict.fromkeys(ids, "game") for ids in
                     [[4], [4,1], [4,1], [4,1,2], [4,1,2], [4,1,2,3]]]
        with patch.object(game, "windows", side_effect=snapshots), \
                patch.object(controls, "arrange") as arrange:
            controls.start_one(0)
            arrange.assert_called_once_with()
        self.assertEqual(shell.call_count, 3)
        self.assertTrue(controls.busy)
        shell.return_value = 5
        controls.start_one(0)
        self.assertEqual(shell.call_count, 4)

    @patch.object(game.ctypes, "windll", create=True)
    def test_scope(self, dll):
        self.assertTrue(game.TITLE.match("梦幻西游 ONLINE - 角色"))
        self.assertFalse(game.TITLE.match("梦幻西游 聊天窗口"))
        with patch.object(game, "identity", side_effect=["game", "changed"]):
            self.assertEqual(game.request_close({1:"game", 2:"other", 3:"game"}, "game"), {1})
        dll.user32.PostMessageW.assert_called_once()
        self.assertEqual(dll.user32.PostMessageW.call_args[0][1], 0x10)

    def test_exit_button_in_tilted_phone_photo(self):
        # Measured OCR polygons only, excluding account and desktop content.
        rows = [
            ([[408,218],[562,223],[561,244],[407,239]], "你真的确定要退出游戏吗？", .99),
            ([[297,609],[357,611],[357,629],[297,627]], "退出游戏", 1.0),
            ([[371,611],[435,613],[435,631],[371,629]], "到主界面", 1.0),
        ]
        image = Image.new("RGB", (960, 786))
        image.paste((184, 18, 65), (293, 610, 361, 629))
        self.assertEqual(exit_point(rows, image), (327, 618))
        self.assertIsNone(exit_point(rows[1:], image))

    def test_exit_prompt(self):
        def row(x,y,w,text):
            return ([[x,y],[x+w,y],[x+w,y+20],[x,y+20]],text,.95)
        title = row(610,175,125,"你真的确定要退出游戏妈？")
        merged = row(515,483,244,"退出游戏到主界面继续游戏离线保护")
        image = Image.new("RGB",(900,600))
        self.assertIsNone(exit_point([title, merged], image))
        image.paste("#b41544",(515,483,575,503))
        self.assertEqual(exit_point([title, merged], image),(545,493))
        self.assertIsNone(exit_point([merged], image))
        self.assertIsNone(exit_point([title, merged, merged], image))
        self.assertEqual(exit_point([title, row(515,483,60,"退出游戏"),
                                     row(580,483,60,"到主界面")], image),(545,493))

    @patch.object(game.ctypes, "windll", create=True)
    def test_launch_waits_and_stops_when_all_clients_appear(self, dll):
        controls = game.GameControls(Mock(), Mock(), Mock())
        controls.data = dict(launcher="game.exe", count=2)
        controls.before = {4}
        dll.shell32.ShellExecuteW.return_value = 42
        with patch.object(game, "windows", return_value={4:"game"}):
            controls.wait_for_window(1, 2)
            controls.header.after.assert_called_with(200, controls.wait_for_window, 1, 1)
            controls.wait_for_window(1, 1)
            controls.header.after.assert_called_with(150, controls.start_one, 1)
        with patch.object(game, "windows", return_value={4:"game", 5:"game", 6:"game"}):
            controls.wait_for_window(1, 50)
            controls.header.after.assert_called_with(0, controls.arrange)

    @patch.object(game.ctypes, "windll", create=True)
    def test_launcher_is_not_a_close_target(self, dll):
        user = dll.user32
        user.GetWindow.return_value = 0
        def size(hwnd, rect):
            rect._obj.right, rect._obj.bottom = 900, 600
            return 1
        user.GetWindowRect.side_effect = size
        with patch.object(game, "caption", return_value="登录器"), patch.object(
                game, "executable", return_value=r"C:\game\MyLauncher_x64r.exe"):
            self.assertIsNone(game.identity(123))
            self.assertTrue(game.identity(123, launching=True))

    @patch("mhxy.game_exit.time.sleep")
    @patch("mhxy.game_exit.bounds", return_value=(-1100, 40, -200, 640))
    def test_physical_click_rechecks_foreground_and_cursor(self, bounds, sleep):
        user = Mock()
        user.WindowFromPoint.return_value = 44
        user.GetAncestor.return_value = user.GetForegroundWindow.return_value = 22
        user.GetAsyncKeyState.return_value = 0
        def cursor(ptr):
            ptr._obj.x, ptr._obj.y = -555, 533
            return 1
        user.GetCursorPos.side_effect = cursor
        args = user, 22, "game", lambda _: "game", bounds.return_value, (545,493)
        self.assertTrue(click_button(*args))
        user.SetCursorPos.assert_called_once_with(-555, 533)
        self.assertEqual([c.args[0] for c in user.mouse_event.call_args_list], [2,4])
        user.mouse_event.reset_mock()
        user.GetForegroundWindow.side_effect = [22, 55]
        self.assertFalse(click_button(*args))
        user.GetForegroundWindow.side_effect = None
        user.GetCursorPos.side_effect = lambda p: 1
        self.assertFalse(click_button(*args))
        user.mouse_event.assert_not_called()

    def test_launch_log_replaces_previous_session_and_omits_path(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "launch.log"
            path.write_text("previous run")
            log = game.LaunchLog(path, r"C:\private\game.exe", 2)
            for _ in range(2):
                log.record("窗口", "新增 0")
            log.record("窗口", "新增 2")
            data = path.read_text(encoding="utf-8-sig")
            self.assertNotIn("private", data)
            self.assertNotIn("previous run", data)
            self.assertIn("game.exe", data)
            self.assertEqual(data.count("新增 0"), 1)
            self.assertIn("新增 2", data)

    @patch.object(game, "create_engine")
    @patch.object(game, "windows", return_value={1: "existing"})
    def test_no_new_launcher_reports_reason_before_qr_count(self, windows, engine):
        stop, messages, log = Mock(), game.Queue(), Mock()
        stop.is_set.side_effect = [False, True]
        game.wait_login({1}, 2, stop, messages, log=log)
        log.record.assert_called_once_with("窗口", "检测到 1，排除 1，新增 0")
        self.assertTrue(messages.get_nowait().startswith("未发现可操作的新窗口"))
