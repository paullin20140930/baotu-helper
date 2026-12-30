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
