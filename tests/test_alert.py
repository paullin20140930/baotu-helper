from array import array
import io
import sys
import tempfile
import unittest
import wave
from pathlib import Path
from queue import Queue
from types import SimpleNamespace
from unittest.mock import Mock, patch

from mhxy.yacha import Alerts
from mhxy.yacha_desktop import Yacha
from mhxy.alert_sound import AlertSound, FAILED, MUTED, SOURCE, attenuate_wave, valid_volume
from mhxy.ui_state import UIState


class AlertTests(unittest.TestCase):
    def setUp(self):
        self.page = Yacha.__new__(Yacha)
        self.page.alerts = Alerts()
        self.page.sound = Mock()
        self.page.sound.get.return_value = True
        self.page.frame = Mock()
        self.page.audio_status = Mock()
        self.page.alert_sound = Mock()
        self.page.alert_sound.play.return_value = ""

    def test_play_sound_uses_shared_audio_status(self):
        self.page.play_sound()
        self.page.alert_sound.play.assert_called_once_with(self.page.frame.bell)
        self.assertEqual(self.page.audio_status.configure.call_args.kwargs["text"], "")
        self.page.alert_sound.play.return_value = MUTED
        self.page.play_sound()
        self.assertEqual(self.page.audio_status.configure.call_args.kwargs["text"], MUTED)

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
            page.timer = page.stop_event = page.scene = page.keys = page.manual = None
            page.overlay = page.target = None
            page.start = page.file = Mock()
            page.options = ()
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


class AlertSoundTests(unittest.TestCase):
    @staticmethod
    def player(volume):
        player = AlertSound.__new__(AlertSound)
        player.source = SOURCE
        player.volume = SimpleNamespace(get=lambda: float(volume))
        return player

    @staticmethod
    def samples(data):
        with wave.open(io.BytesIO(data), "rb") as wav:
            result = array("h")
            result.frombytes(wav.readframes(wav.getnframes()))
        if sys.byteorder != "little":
            result.byteswap()
        return result

    def test_software_attenuation_only_changes_own_pcm(self):
        source = SOURCE.read_bytes()
        original = self.samples(source)
        self.assertGreater(max(map(abs, original)), 1000)
        self.assertEqual(self.samples(attenuate_wave(source, 100)), original)
        half = self.samples(attenuate_wave(source, 50))
        self.assertEqual(list(half), [int(round(sample * .5)) for sample in original])
        self.assertFalse(any(self.samples(attenuate_wave(source, 0))))
        with wave.open(io.BytesIO(attenuate_wave(source, 35)), "rb") as wav:
            self.assertEqual((wav.getnchannels(), wav.getsampwidth(), wav.getframerate(), wav.getcomptype()),
                             (1, 2, 22050, "NONE"))

    def test_volume_validation_and_persistence(self):
        for value in (0, 37, 100):
            self.assertTrue(valid_volume(value))
        for value in (-1, 101, True, 50.0, "50", None):
            self.assertFalse(valid_volume(value))
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "state.json"
            current = {"value": 100}
            state = UIState(path)
            state.register("alert.volume", lambda: current["value"],
                           lambda value: current.update(value=value), valid_volume)
            current["value"] = 37
            state.save()
            again = UIState(path)
            restored = {}
            again.register("alert.volume", lambda: restored.get("value", 100),
                           lambda value: restored.update(value=value), valid_volume)
            self.assertEqual(restored["value"], 37)

    def test_slider_level_rounding_and_label(self):
        player = AlertSound.__new__(AlertSound)
        player.volume = Mock()
        player.volume.get.return_value = 37.6
        player.volume_text = Mock()
        self.assertEqual(player.level(), 38)
        player.changed()
        player.volume_text.set.assert_called_once_with("38%")
        player.set_volume(42)
        player.volume.set.assert_called_once_with(42.0)
        with self.assertRaises(ValueError):
            player.set_volume(101)
        player.volume.get.return_value = 0.2
        player.changed()
        self.assertEqual(player.volume_text.set.call_args.args, ("静音",))

    def test_play_scaled_copy_and_fallback(self):
        source = SOURCE.read_bytes()
        flags = 65536 | 1 | 2
        sound = SimpleNamespace(PlaySound=Mock(), SND_FILENAME=65536, SND_ASYNC=1, SND_NODEFAULT=2)
        with tempfile.TemporaryDirectory() as folder:
            with patch("mhxy.alert_sound.CACHE", Path(folder)), \
                    patch.dict(sys.modules, winsound=sound), \
                    patch.object(sys, "platform", "win32"):
                fallback = Mock()
                player = self.player(50)
                self.assertEqual(player.play(fallback), "")
                path, actual_flags = sound.PlaySound.call_args.args
                self.assertNotEqual(Path(path), SOURCE)
                self.assertTrue(Path(path).is_file())
                self.assertEqual(actual_flags, flags)
                self.assertEqual(Path(path).read_bytes(), attenuate_wave(source, 50))
                fallback.assert_not_called()

                sound.PlaySound.reset_mock()
                self.assertEqual(self.player(100).play(fallback), "")
                self.assertEqual(sound.PlaySound.call_args.args, (str(SOURCE), flags))

                sound.PlaySound.reset_mock()
                self.assertEqual(self.player(0).play(fallback), MUTED)
                sound.PlaySound.assert_not_called()
                fallback.assert_not_called()

                sound.PlaySound.side_effect = RuntimeError()
                self.assertEqual(self.player(50).play(fallback), FAILED)
                fallback.assert_called_once()

            with patch.object(sys, "platform", "darwin"):
                fallback = Mock()
                self.assertEqual(self.player(30).play(fallback), "")
                fallback.assert_called_once()
