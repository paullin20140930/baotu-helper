from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch
from PIL import Image

from mhxy import game


@patch("mhxy.game.ttk.Combobox", Mock())
class GameTests(unittest.TestCase):
    def test_layout(self):
        self.assertEqual(list(game.layout((0,0,1800,1000), 5)), [
            (0,0,600,500), (600,0,600,500), (1200,0,600,500),
            (300,500,600,500), (900,500,600,500)])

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
        with patch.object(game, "windows", return_value=dict.fromkeys(range(1,5), "game")), \
                patch.object(game, "tile", return_value=3) as tile:
            controls.start_one(0)
            tile.assert_called_once_with({1:"game", 2:"game", 3:"game"})
        self.assertEqual(shell.call_count, 3)
        self.assertFalse(controls.busy)
        shell.return_value = 5
        controls.start_one(0)
        self.assertEqual(shell.call_count, 4)
