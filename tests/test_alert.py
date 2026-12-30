import sys
import unittest
import wave
from pathlib import Path
from queue import Queue
from types import SimpleNamespace
from unittest.mock import Mock, patch

from mhxy.yacha import Alerts
from mhxy.yacha_desktop import Yacha


class AlertTests(unittest.TestCase):
    def setUp(self):
        self.page = Yacha.__new__(Yacha)
        self.page.alerts = Alerts()
        self.page.sound = Mock()
        self.page.sound.get.return_value = True
        self.page.frame = Mock()
        self.page.audio_status = Mock()

    def test_packaged_sound(self):
        sound = SimpleNamespace(PlaySound=Mock(), SND_FILENAME=65536, SND_ASYNC=1, SND_NODEFAULT=2)
        with patch.dict(sys.modules, winsound=sound), patch.object(sys, "platform", "win32"):
            self.page.play_sound()
            path, flags = sound.PlaySound.call_args.args
            self.assertEqual(Path(path).name, "alert.wav")
            self.assertEqual(flags, 65539)
            with wave.open(path, "rb") as wav:
                self.assertGreater(wav.getnframes(), 0)
                self.assertGreater(len(set(wav.readframes(wav.getnframes()))), 10)
            sound.PlaySound.side_effect = RuntimeError()
            self.page.play_sound()
            self.page.frame.bell.assert_called_once()
            self.assertIn("失败", self.page.audio_status.configure.call_args.kwargs["text"])

    def test_mute_then_enable_and_debounce(self):
        self.page.play_sound = Mock()
        self.page.sound.get.return_value = False
        self.page.notify([1])
        self.page.sound.get.return_value = True
        self.page.notify([])
        self.page.play_sound.assert_not_called()
        self.page.notify([1])
        self.page.notify([1])
        self.page.play_sound.assert_called_once()

    def test_image_and_live_alerts(self):
        for source in ("image", "frame"):
            page = self.page
            page.events = Queue()
            page.overlay = page.target = None
            page.clear_marks()
            page.mark = page.leave = page.show_image = Mock()
            page.status = page.preview = Mock()
            page.notify = Mock()
            hits = [(100, 80, 40, 12)]
            event = ("image", Mock(), hits, []) if source == "image" else ("frame", None, hits, .01, [])
            page.events.put(event)
            with patch("mhxy.yacha_desktop.region", return_value=None):
                page.poll()
            page.notify.assert_called_once_with(hits)
