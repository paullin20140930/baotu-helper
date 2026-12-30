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

    def test_selection(self):
        self.assertEqual(watch.selection(220, 130, 10, 5, (200, 120)), (10, 5, 200, 120))
        self.assertIsNone(watch.selection(10, 10, 14, 15, (200, 120)))

    @patch("mhxy.market.watch.window_program", return_value="game")
    @patch("mhxy.market.watch.can_capture", return_value=True)
    @patch("mhxy.market.watch.s_down", side_effect=[True, True, False, True])
    def test_key_repeat_and_return_home(self, down, allowed, foreground):
        page = Market.__new__(Market)
        page.typing_guard = Mock()
        page.typing_guard.market_blocked.return_value = False
        page.active, page.busy, page.last_key = True, True, False
        page.root, page.watcher, page.describe = Mock(), Mock(), Mock()
        page.directory_path, page.box, page.program = self.folder, self.box, "game"
        page.capture_events, page.watch_timer = Queue(), "folder"
        page.root.grab_current.return_value = None
        page.select_region = Mock()
        page.box = None
        for _ in range(4):
            page.check_key()
        self.assertEqual(page.select_region.call_count, 2)
        page.leave()
        page.check_key()
        page.check_folder()
        self.assertEqual(down.call_count, 4)
        self.assertEqual(page.root.after_cancel.call_count, 2)
        self.assertFalse(page.active)

    @patch("mhxy.market.watch.window_program", side_effect=["browser", "game", "other", "game", "game"])
    def test_only_selected_app(self, program):
        with patch.object(watch.sys, "platform", "win32"), patch.object(watch.ctypes, "windll", create=True) as dll:
            dll.user32.GetKeyState.return_value = 1
            dll.user32.GetAsyncKeyState.return_value = 0
            self.assertFalse(watch.can_capture("game", self.box))
            self.assertFalse(watch.can_capture("game", self.box))
            self.assertTrue(watch.can_capture("game", self.box))
            dll.user32.GetAsyncKeyState.return_value = 0x8000
            self.assertFalse(watch.can_capture("game", self.box))

    @patch("mhxy.market.desktop.ImageTk.PhotoImage")
    @patch("mhxy.market.desktop.ImageGrab.grab")
    @patch("mhxy.market.desktop.tk.Canvas")
    @patch("mhxy.market.desktop.tk.Toplevel")
    @patch("mhxy.market.desktop.ctypes.windll", create=True)
    def test_drag_save_and_enqueue(self, dll, top, canvas, grab, photo):
        from types import SimpleNamespace
        page = Market.__new__(Market)
        page.active, page.busy, page.program = True, False, None
        page.root, page.remember, page.describe = Mock(), Mock(), Mock()
        page.root.grab_current.return_value = None
        page.watcher = watch.FolderWatch(self.folder)
        page.directory_path, page.capture_events = self.folder, Queue()
        from datetime import date
        page.today = date.today()
        page.start = Mock()
        dll.user32.GetSystemMetrics.return_value = 0
        frame = Image.new("RGB", (400, 300), "white")
        frame.paste("blue", (10, 20, 210, 120))
        grab.return_value = frame
        bindings = {}
        canvas.return_value.bind.side_effect = bindings.__setitem__
        top.return_value.bind.side_effect = bindings.__setitem__

        def drag():
            bindings["<ButtonPress-1>"](SimpleNamespace(x=210, y=120))
            bindings["<ButtonRelease-1>"](SimpleNamespace(x=10, y=20))

        top.return_value.wait_window.side_effect = drag
        page.select_region("game")
        ok, path = page.capture_events.get(timeout=3)
        self.assertTrue(ok, path)
        with Image.open(path) as saved:
            self.assertEqual(saved.size, (200, 100))
            self.assertEqual(saved.getcolors(), [(20000, (0, 0, 255))])
        self.assertEqual(page.program, "game")
        page.check_folder()
        page.check_folder()
        page.start.assert_called_once_with([path], automatic=True)
        for cancel in ("<Escape>", "<Button-3>"):
            top.return_value.wait_window.side_effect = lambda: bindings[cancel](None)
            page.select_region("game")
        page.panel, page.scan_grid = Mock(), Mock()
        top.return_value.wait_window.side_effect = drag
        page.select_region("game")
        page.scan_grid.assert_called_once()
        self.assertEqual(page.scan_grid.call_args.args[0].size, (200, 100))
        self.assertTrue(page.capture_events.empty())
        self.assertEqual(list(self.folder.glob("*.png")), [path])
