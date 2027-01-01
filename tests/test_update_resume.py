from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, patch

from mhxy import update
from mhxy.desktop import Assistant, Hotkeys


class UpdateResumeTests(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        parent = Path(tmp.name).resolve()
        self.base = parent / "梦幻 助手"
        self.base.mkdir()
        self.work = parent / ".mhxy-update-test"
        self.work.mkdir()
        (self.work / "backup").mkdir()
        (self.work / "waiting").touch()

    @patch("mhxy.update.ctypes.windll", create=True)
    def test_already_admin(self, dll):
        dll.shell32.IsUserAnAdmin.return_value = 1
        self.assertTrue(update.ensure_admin(self.base, self.work))
        dll.shell32.ShellExecuteW.assert_not_called()

    @patch("mhxy.update.ctypes.windll", create=True)
    def test_old_nonadmin_process_waits_for_installer(self, dll):
        shell = dll.shell32
        shell.IsUserAnAdmin.return_value = 0
        shell.ShellExecuteW.return_value = 42
        with patch("mhxy.update.time.sleep", side_effect=lambda _: (self.work / "done").touch()):
            self.assertFalse(update.ensure_admin(self.base, self.work))
        args = shell.ShellExecuteW.call_args.args
        self.assertEqual(args[1], "runas")
        self.assertEqual(args[2], str(self.base / "python/pythonw.exe"))
        self.assertIn('--resume-update', args[3])
        self.assertIn('"' + str(self.base / "app.pyw") + '"', args[3])

    @patch("mhxy.update.ctypes.windll", create=True)
    def test_denied_or_invalid_never_signals_ready(self, dll):
        shell = dll.shell32
        shell.IsUserAnAdmin.return_value = 0
        shell.ShellExecuteW.return_value = 5
        for retry in (False, True):
            with self.assertRaises(RuntimeError):
                update.ensure_admin(self.base, self.work, retry)
        (self.work / "waiting").unlink()
        with self.assertRaises(RuntimeError):
            update.ensure_admin(self.base, self.work)
        shell.ShellExecuteW.assert_called_once()
        self.assertFalse((self.work / "ready").exists())

    @patch("mhxy.update.Thread")
    def test_mode_survives_one_update(self, thread):
        for mode in (None, "on", "off", "unknown"):
            with self.subTest(mode=mode):
                if mode:
                    (self.work / "hotkeys").write_text(mode)
                self.assertEqual(update.confirm_start(self.base, self.work),
                                 mode if mode in ("on", "off") else None)
                self.assertTrue((self.work / "ready").exists())
        (self.work / "done").touch()
        self.assertIsNone(update.confirm_start(self.base, self.work))

    @patch("mhxy.desktop.ctypes.windll", create=True)
    def test_query_live_state(self, dll):
        hot = Hotkeys.__new__(Hotkeys)
        hot.proc = Mock()
        hot.proc.poll.return_value = None
        hot.hwnd = 123
        for pair in (None, {"A": (10, 1, "game"), "B": (20, 2, "game")}):
            hot.pair = pair
            for code, expected in [(1, "on"), (2, "off"), (0, "off")]:
                def respond(hwnd, msg, w, l, flags, ms, result):
                    self.assertEqual(msg, 0x8003)
                    result._obj.value = code
                    return bool(code)
                dll.user32.SendMessageTimeoutW.side_effect = respond
                self.assertEqual(hot.update_mode(), expected)
        hot.proc = None
        self.assertIsNone(hot.update_mode())

    @patch("mhxy.update.detach")
    def test_update_saves_mode_and_recovers_from_detach_failure(self, detach):
        app = Assistant.__new__(Assistant)
        app.updates = SimpleNamespace(installing=False)
        app.ui_state = Mock()
        hot = Mock(proc=None)
        hot.update_mode.return_value = "on"
        app.pages = {"快捷键": (Mock(), hot)}
        app.root = Mock()
        app.leave = Mock(return_value=True)
        app.show = Mock()
        detach.side_effect = OSError("failed")
        with self.assertRaises(OSError):
            app.close(self.work)
        self.assertEqual((self.work / "hotkeys").read_text(), "on")
        app.show.assert_called_once_with("首页")
        hot.stop.assert_called_once()
        hot.start.assert_called_once_with(paused=False)
        app.root.destroy.assert_not_called()

    @patch("mhxy.desktop.subprocess.Popen")
    def test_restore_without_navigation_or_extra_toggle(self, popen):
        app = Assistant.__new__(Assistant)
        app.active = "首页"
        hot = Hotkeys.__new__(Hotkeys)
        hot.proc = None
        hot.poll = Mock()
        app.pages = {"快捷键": (Mock(), hot)}
        app.restore_hotkeys(None)
        popen.assert_not_called()
        app.restore_hotkeys("off")
        self.assertEqual(popen.call_args.args[0][-2:], ["--managed", "--paused"])
        app.restore_hotkeys("on")
        popen.assert_called_once()
        self.assertEqual(app.active, "首页")

    @patch("mhxy.game.window_pid", side_effect=lambda hwnd: {10: 1, 20: 2}[hwnd])
    @patch("mhxy.desktop.subprocess.Popen")
    def test_restore_fixed_pair_state_after_update(self, popen, pid):
        app = Assistant.__new__(Assistant)
        app.active = "首页"
        hot = Hotkeys.__new__(Hotkeys)
        hot.proc = None
        hot.poll = Mock()
        hot.pair = {"A": (10, 1, "game"), "B": (20, 2, "game")}
        app.pages = {"快捷键": (Mock(), hot)}
        popen.return_value.poll.return_value = None
        app.restore_hotkeys("on")
        self.assertEqual(popen.call_args.args[0][-5:], ["--pair", "10", "1", "20", "2"])
        self.assertNotIn("--paused", popen.call_args.args[0])
        hot.start(paused=True)
        popen.assert_called_once()
