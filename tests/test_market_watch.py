from pathlib import Path
from queue import Queue
import tempfile
import unittest
from unittest.mock import Mock, patch

from PIL import Image

from mhxy.market import watch
from mhxy.market.desktop import Market
from mhxy.market.session import additions


class MarketWatchTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name).resolve()
        self.box = (-200, 10, 0, 130)

    def test_remember(self):
        file = self.folder / "settings.json"
        watch.save_settings(self.folder, self.box, "game.exe", file)
        self.assertEqual(watch.load_settings(file), (self.folder, self.box, "game.exe"))
        file.write_text("bad")
        self.assertEqual(watch.load_settings(file), (None, None, None))

    def test_wait_for_file_and_ignore_existing(self):
        (self.folder / "old.jpg").write_bytes(b"old")
        watcher = watch.FolderWatch(self.folder)
        path = self.folder / "new.JPG"
        path.write_bytes(b"part")
        self.assertEqual(watcher.ready(), [])
        path.write_bytes(b"finished")
        self.assertEqual(watcher.ready(), [])
        self.assertEqual(watcher.ready(), [path])
        watcher.mark([path])
        self.assertEqual(watcher.ready(), [])

    @patch("mhxy.market.session.scan_files")
    @patch("mhxy.market.watch.ImageGrab.grab")
    def test_saves_png_and_counts_identical_shots_once(self, grab, scan):
        grab.return_value = Image.new("RGB", (200, 120), "blue")
        watcher = watch.FolderWatch(self.folder)
        files = [watch.save_capture(self.folder, self.box) for _ in range(2)]
        grab.assert_called_with(bbox=self.box, all_screens=True)
        self.assertNotEqual(*files)
        self.assertFalse(list(self.folder.glob("*.part")))
        self.assertFalse(watcher.ready())
        fresh, _, skipped = additions(watcher.ready(), "auto", {}, print)
        self.assertEqual((len(fresh), skipped), (1, 1))
        self.assertEqual(len(scan.call_args.args[0]), 1)

    @patch("mhxy.market.desktop.Thread")
    @patch("mhxy.market.watch.can_capture", return_value=True)
    @patch("mhxy.market.watch.s_down", side_effect=[True, True, False, True])
    def test_key_repeat_and_return_home(self, down, allowed, thread):
        page = Market.__new__(Market)
        page.active, page.busy, page.last_key = True, True, False
        page.root, page.watcher, page.describe = Mock(), Mock(), Mock()
        page.directory_path, page.box, page.program = self.folder, self.box, "game"
        page.capture_events, page.watch_timer = Queue(), "folder"
        for _ in range(4):
            page.check_key()
        self.assertEqual(thread.call_count, 2)
        page.leave()
        page.check_key()
        page.check_folder()
        self.assertEqual(down.call_count, 4)
        self.assertEqual(page.root.after_cancel.call_count, 2)
        self.assertFalse(page.active)

    @patch("mhxy.market.watch.window_program", side_effect=["browser", "game", "other", "game", "game"])
    def test_only_selected_app(self, program):
        with patch.object(watch.sys, "platform", "win32"), patch.object(watch.ctypes, "windll", create=True) as dll:
            dll.user32.GetAsyncKeyState.return_value = 0
            self.assertFalse(watch.can_capture("game", self.box))
            self.assertFalse(watch.can_capture("game", self.box))
            self.assertTrue(watch.can_capture("game", self.box))
            dll.user32.GetAsyncKeyState.return_value = 0x8000
            self.assertFalse(watch.can_capture("game", self.box))
