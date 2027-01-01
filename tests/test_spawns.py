from datetime import datetime
import unittest
from unittest.mock import Mock

import numpy as np

from mhxy.spawns import KING, STAR, Reader, enabled_at, parse_notice


class SpawnTests(unittest.TestCase):
    def test_star(self):
        self.assertEqual(parse_notice("传说中的二十八星宿来到凡间，前往龙窟2层、凤巢一层、北俱芦洲、\n女娲神迹、花果山、傲来国、长寿郊外迎接他们吧"),
                         (STAR, ("龙窟二层", "凤巢一层", "北俱芦洲", "女娲神迹", "花果山", "傲来国", "长寿郊外")))

    def test_king(self):
        self.assertEqual(parse_notice("某人在妖王脑袋上敲出了一个大包，妖王气得正在小西天寻衅闹事！傲来国"),
                         (KING, ("小西天",)))
        self.assertEqual(parse_notice("三界妖王的元神冲天而出，降临于女娲神迹"), (KING, ("女娲神迹",)))
        self.assertEqual(parse_notice("妖王正在XX寻衅闹事"), (KING, ("地点待确认",)))
        for text in ("无家可归的妖怪正在北俱芦洲寻衅闹事", "组队杀妖王", "挑战二十八星宿成功"):
            self.assertIsNone(parse_notice(text))

    def test_time(self):
        for minute in (0, 1, 2, 59):
            self.assertEqual(enabled_at({STAR, KING}, datetime(2026, 1, 1, 13, minute)),
                             {STAR, KING} if minute == 0 else {KING})

    def test_scroll(self):
        engine = Mock(side_effect=[([("妖王气得正在", .99)], None), ([("小西天寻衅闹事", .98)], None)])
        reader = Reader(engine)
        frame = np.zeros((100, 200, 3), dtype=np.uint8)
        frame[5:19, :30, 0] = 255
        frame[5:19, 50:130] = 255
        frame[26:39, 10:100] = 255
        def scan(t):
            return reader.update(frame, {KING}, datetime.now(), t)
        self.assertEqual(scan(0), [])
        frame[5:19, 130:150] = 255
        self.assertEqual(scan(1), [(KING, ("小西天",))])
        frame[:] = np.roll(frame, 7, axis=0)
        self.assertEqual(scan(2), [])
        self.assertEqual(engine.call_count, 2)

    def test_floating_lifetimes(self):
        from queue import Queue
        from threading import Event
        from unittest.mock import patch
        from mhxy.spawn_ui import SpawnAlerts, DISHA
        alerts = SpawnAlerts.__new__(SpawnAlerts)
        alerts.root, alerts.history, alerts.latest = Mock(), [], {}
        alerts.alert_sound = Mock()
        out = Queue()
        for kind in (STAR, DISHA, KING):
            out.put(("12:00", (kind, ("方寸山",))))
        with patch("mhxy.spawn_ui.monotonic") as clock:
            clock.return_value = 0
            alerts.poll(Event(), out)
            self.assertEqual(alerts.alert_sound.play.call_count, 3)
            self.assertIn(KING, alerts.display())
            clock.return_value = 60
            self.assertNotIn(KING, alerts.display())
            clock.return_value = 299
            self.assertIn(STAR, alerts.display())
            self.assertIn(DISHA, alerts.display())
            clock.return_value = 300
            self.assertEqual(alerts.display(), "")


class SharedOptionsTests(unittest.TestCase):
    def test_home_and_scene_share_selections(self):
        from unittest.mock import patch
        from mhxy import spawn_ui as ui
        from mhxy.yacha_desktop import Yacha

        class Flag:
            def __init__(self, root):
                self.value = False

            def get(self):
                return self.value

            def set(self, value):
                self.value = value

        with patch.object(ui, "tk") as tk, patch.object(ui, "ttk"), patch.object(ui, "Thread") as thread:
            tk.BooleanVar.side_effect = Flag
            audio = Mock()
            alerts = ui.SpawnAlerts(Mock(), Mock(), audio)
            audio.widgets.assert_called_once()
            home = [call.kwargs for call in tk.Checkbutton.call_args_list]
            tk.Checkbutton.reset_mock()
            scene = alerts.controls(Mock())
            audio.widgets.assert_called_once()
            tab = [call.kwargs for call in tk.Checkbutton.call_args_list]
            self.assertEqual(len(scene), 2)
            self.assertEqual(len(home), 4)
            self.assertEqual(len(tab), 2)
            for a, b in zip(home, tab):
                self.assertIs(a["variable"], b["variable"])
                self.assertEqual(a["text"], b["text"])
                self.assertFalse(a["variable"].get())

            def toggle(option):
                flag = option["variable"]
                flag.set(not flag.get())
                if option["command"]:
                    option["command"]()

            toggle(home[3])
            toggle(home[2])
            self.assertEqual(alerts.scene_filters(), (False, False, True))
            self.assertEqual(thread.call_args.kwargs["args"][2], {ui.STAR, ui.KING})
            toggle(home[2])
            self.assertFalse(home[2]["variable"].get())
            self.assertEqual(thread.call_args.kwargs["args"][2], {ui.KING})
            page = Yacha.__new__(Yacha)
            page.mode, page.spawns, page.status = "天地", alerts, Mock()
            page.begin(None)
            self.assertIn("妖王", page.status.configure.call_args.kwargs["text"])
            toggle(home[3])
            thread.reset_mock()
            toggle(tab[0])
            self.assertTrue(home[0]["variable"].get())
            self.assertEqual(alerts.scene_filters(), (True, False, False))
            thread.assert_not_called()
            toggle(home[1])
            self.assertEqual(thread.call_args.kwargs["args"][2], {ui.DISHA})
            self.assertEqual(alerts.scene_filters(), (True, True, False))


class DishaBudgetTests(unittest.TestCase):
    def test_fast_scroll_skips_unrelated_text(self):
        from mhxy.spawns import DISHA
        from tests.fixture_paths import NOTICES, load_rgb
        when = datetime(2026, 1, 1, 13, 30)
        engine = Mock(return_value=([("地煞星带着天界宝物降临在了花果山", .99)], None))
        reader = Reader(engine)
        other = load_rgb(NOTICES / "demon_king.jpg")[:, :680]
        for i in range(10):
            reader.update(np.roll(other, -i*4, axis=0), {DISHA}, when, i)
        engine.assert_not_called()
        chat = load_rgb(NOTICES / "disha_huaguoshan.jpg")[:, :570]
        self.assertEqual(reader.update(chat, {DISHA}, when, 11), [(DISHA, ("花果山",))])
        self.assertLessEqual(engine.call_count, 3)
