import os
from queue import Queue
from threading import Event
import unittest
from unittest.mock import MagicMock, Mock, patch

import numpy as np
from PIL import Image

from tests.fixture_paths import NOTICES
from mhxy.notice import Notices, map_name, font_templates
from mhxy.yacha_desktop import Yacha, observe

SAMPLE = NOTICES / "yacha.jpg"


class NoticeTests(unittest.TestCase):
    def setUp(self):
        with Image.open(SAMPLE) as image:
            self.chat = np.array(image)[:, :324]
        self.reader = Notices(Mock(return_value=([["花果山，三", .97]], None)))

    def test_baseline_scroll_and_new_spawn(self):
        first = self.chat.copy()
        first[390:480] = 0
        self.assertEqual(self.reader.update(first, 0), [])
        self.assertEqual(self.reader.update(self.chat, .1), ["花果山"])
        self.assertEqual(self.reader.update(self.chat[90:], .2), [])
        self.assertEqual(self.reader.update(first, .3), [])
        self.assertEqual(self.reader.update(self.chat, .4), [])
        self.reader.engine.assert_not_called()

    def test_wrapped_notice_at_far_right(self):
        from mhxy.notice import phrase_filter
        frame = np.zeros((90, 427, 3), dtype=np.uint8)
        frame[30:44, 361:419] = self.reader.phrase[:, :58, None]
        self.assertEqual(phrase_filter()(frame), 1)
        self.assertEqual(self.reader.update(frame, 0), [])
        frame[46:58, 15:74, 0] = 220
        self.reader.engine.return_value = ([["北俱芦洲", .99]], None)
        self.assertEqual(self.reader.update(frame, .1), ["北俱芦洲"])
        self.assertEqual(self.reader.update(frame[8:], .2), [])

    def test_real_red_templates_without_ocr(self):
        self.assertEqual(self.reader.update(self.chat, 0, screenshot=True), ["大唐境外", "花果山"])
        self.reader.engine.assert_not_called()

    def test_only_yacha_maps(self):
        for text, expected in [("北俱芦州", "北俱芦洲"), ("北俱庐洲", "北俱芦洲"),
                               ("大唐境处，三", "大唐境外"), ("长寿郊处", "长寿郊外"),
                               ("花 果 山", "花果山"), ("大唐国境", None), ("长寿村", None)]:
            self.assertEqual(map_name(text), expected)
        self.assertEqual(font_templates("unavailable-font-123.ttc"), {})

    def test_fallback(self):
        self.reader.templates.clear()
        self.reader.engine.side_effect = [([["北俱芦州", .91]], None), ([["长寿郊处", .93]], None)]
        self.assertEqual(self.reader.update(self.chat, 0, screenshot=True), ["北俱芦洲", "长寿郊外"])

    def test_no_red_no_notice(self):
        image = self.chat.copy()
        image[:, 130:185] = 0
        self.assertFalse(self.reader.update(image, 0, screenshot=True))

    def test_unknown_location_still_alerts(self):
        self.reader.templates.clear()
        self.reader.engine.return_value = ([], None)
        self.reader.update(self.chat[:200], 0)
        self.assertEqual(self.reader.update(self.chat, .2), ["地点待确认"]*2)

    def test_separate_messages_same_location(self):
        frame = self.chat.copy()
        frame[325:342] = frame[414:431]
        self.reader.update(frame[:200], 0)
        self.assertEqual(self.reader.update(frame, .1), ["花果山"]*2)
        self.assertFalse(self.reader.update(frame[120:], .2))

    def test_history_and_sound(self):
        page = Yacha.__new__(Yacha)
        page.history = []
        page.recent, page.play_sound, page.sound = Mock(), Mock(), Mock()
        with patch("mhxy.yacha_desktop.monotonic", return_value=100):
            page.record_notice(["大唐境外", "花果山"], True)
        self.assertEqual(page.notice_until, 130)
        self.assertTrue(page.notice_text.endswith("大唐境外、花果山"))
        page.play_sound.assert_called_once()
        page.sound.get.return_value = False
        page.record_notice(["长寿郊外", "北俱芦洲"], True)
        self.assertEqual(len(page.history), 3)
        self.assertIn("北俱芦洲", page.history[0])
        page.play_sound.assert_called_once()

    @unittest.skipUnless(os.getenv("MARKET_OCR_TEST") == "1", "需启用真实 OCR")
    def test_real_screenshot(self):
        events = Queue()
        observe(Event(), events, None, SAMPLE, "梦魇夜叉", chat=True)
        event = events.get_nowait()
        self.assertEqual(event[0], "image")
        self.assertEqual(event[4], ["大唐境外", "花果山"])


class SceneTests(unittest.TestCase):
    @patch("mhxy.yacha_desktop.monotonic")
    def test_manual_refresh_and_expiry(self, clock):
        from mhxy.yacha_desktop import SceneWindow
        page = Yacha.__new__(Yacha)
        page.scene, page.status = SceneWindow(), Mock()
        clock.return_value = 10
        self.assertEqual(page.scene.remaining(), 0)
        page.start_scene()
        self.assertEqual(page.scene.remaining(), 300)
        clock.return_value = 309
        self.assertEqual(page.scene.remaining(), 1)
        page.scene.trigger()
        clock.return_value = 609
        self.assertEqual(page.scene.remaining(), 0)

    def test_only_new_notice_wakes_detector(self):
        from mhxy.yacha_desktop import SceneWindow, watch_chat
        from threading import Thread
        stop, events, scene = Event(), Queue(), SceneWindow()
        chat = np.array(Image.open(SAMPLE))[:, :324]
        first = chat.copy()
        first[390:480] = 0
        frames = iter([first, chat, first])
        with patch.dict("sys.modules", mss=MagicMock()), patch("mhxy.yacha_desktop.create_engine"), \
                patch("mhxy.yacha_desktop.chat_region", return_value=(1, 1, 800, 600)), \
                patch("mhxy.yacha_desktop.chat_area"), patch("mhxy.yacha_desktop.chat_frames") as source:
            source.grab.side_effect = lambda *args: next(frames, first)
            worker = Thread(target=watch_chat, args=(stop, events, (1, 2), scene), daemon=True)
            worker.start()
            try:
                self.assertEqual(events.get(timeout=2), ("notice", ["花果山"]))
                self.assertTrue(scene.wake.is_set())
            finally:
                stop.set()
                worker.join(2)
            self.assertFalse(worker.is_alive())
            self.assertTrue(events.empty())

    def test_standby_does_not_capture_until_trigger(self):
        from threading import Thread
        from mhxy.yacha_desktop import SceneWindow
        stop, events, scene = Event(), Queue(), SceneWindow()
        mss = MagicMock()
        screen = mss.mss.return_value.__enter__.return_value
        screen.grab.return_value = np.zeros((20, 20, 4), np.uint8)
        with patch.dict("sys.modules", mss=mss), patch("mhxy.yacha_desktop.create_engine"), \
                patch("mhxy.yacha_desktop.Detector") as detector, patch("mhxy.yacha_desktop.region", return_value=(0, 0, 20, 20)):
            worker = Thread(target=observe, args=(stop, events, (1, 2), None, "梦魇夜叉"),
                            kwargs=dict(scene=scene), daemon=True)
            worker.start()
            try:
                self.assertEqual(events.get(timeout=2), ("standby",))
                screen.grab.assert_not_called()
                scene.trigger()
                self.assertEqual(events.get(timeout=2)[0], "frame")
                self.assertEqual(detector.return_value.detect.call_args.kwargs["limit"], 2)
            finally:
                stop.set()
                scene.wake.set()
                worker.join(2)
            self.assertFalse(worker.is_alive())


class ChatFrameTests(unittest.TestCase):
    def test_chat_capture_scoped_by_target_and_age(self):
        from mhxy.notice import ChatFrames
        frames, screen = ChatFrames(), Mock()
        screen.grab.return_value = np.zeros((20, 20, 4), np.uint8)
        box = (0, 0, 20, 20)
        with patch("time.monotonic", return_value=10) as clock:
            frames.grab(screen, 1, box)
            frames.grab(screen, 1, box)
            self.assertEqual(screen.grab.call_count, 1)
            frames.grab(screen, 2, box)
            clock.return_value = 10.05
            frames.grab(screen, 2, box)
            self.assertEqual(screen.grab.call_count, 3)


class BackgroundChatTests(unittest.TestCase):
    @patch("mhxy.yacha_desktop.foreground", return_value=(8, 12))
    @patch("mhxy.yacha_desktop.ctypes.windll", create=True)
    def test_chat_only_in_background(self, dll, foreground):
        from mhxy.yacha_desktop import chat_region, region
        user = dll.user32
        user.GetWindowThreadProcessId.side_effect = lambda h, p: setattr(p._obj, "value", 12)
        user.IsIconic.return_value = False

        def rect(h, p):
            p._obj.right, p._obj.bottom = 800, 600
            return True

        user.GetClientRect.side_effect = rect
        target = (7, 12)
        self.assertIsNone(region(target))
        self.assertEqual(chat_region(target), (0, 0, 800, 600))
        self.assertIsNone(chat_region((7, 13)))
        user.IsIconic.return_value = True
        self.assertIsNone(chat_region(target))
        user.IsIconic.return_value = False
        user.IsWindowVisible.return_value = False
        self.assertIsNone(chat_region(target))


class ChatWorkerTests(unittest.TestCase):
    def test_one_frame_notice_survives_busy_reader(self):
        from mhxy.notice import ChatWorker
        started, release, done = Event(), Event(), Event()
        samples = []

        def process(image, stamp):
            if not samples:
                started.set()
                release.wait(2)
            samples.append(stamp)
            if stamp == 3:
                done.set()

        worker = ChatWorker(Event(), process, .01, lambda image: int(image[0, 0, 0]))
        first = np.zeros((20, 80, 3), np.uint8)
        try:
            worker.submit(first, 0)
            self.assertTrue(started.wait(2))
            worker.submit(first.copy(), 1)
            worker.submit(first + 1, 2)
            worker.submit(first, 3)
            release.set()
            self.assertTrue(done.wait(2))
            self.assertEqual(samples, [0, 2, 3])
        finally:
            release.set()
            worker.close()

    def test_priority_phrases_on_real_chat(self):
        from mhxy.notice import phrase_filter
        from tests.fixture_paths import load_rgb
        disha = phrase_filter(disha=True)
        yacha = phrase_filter()
        for name in ("disha_fangcun", "disha_huaguoshan"):
            image = load_rgb(NOTICES / (name + ".jpg"))
            self.assertEqual(disha(image), 1)
            self.assertEqual(yacha(image), 0)
        self.assertEqual(yacha(self.chat_sample()), 2)
        self.assertEqual(disha(self.chat_sample()), 0)

    @staticmethod
    def chat_sample():
        from tests.fixture_paths import load_rgb
        return load_rgb(SAMPLE)[:, :324]

    def test_ordinary_chat_coalesces_while_ocr_busy(self):
        from mhxy.notice import ChatWorker
        release, finished = Event(), Event()
        seen = []

        def process(rgb, number):
            seen.append(number)
            release.wait(2)
            if number == 19:
                finished.set()

        worker = ChatWorker(Event(), process, .01, lambda rgb: 0)
        try:
            for index in range(20):
                worker.submit(np.full((10, 10, 3), index, np.uint8), index)
            release.set()
            self.assertTrue(finished.wait(2))
            self.assertEqual(seen, [0, 19])
        finally:
            release.set()
            worker.close()
