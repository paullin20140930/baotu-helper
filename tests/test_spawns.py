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
        out = Queue()
        for kind in (STAR, DISHA, KING):
            out.put(("12:00", (kind, ("方寸山",))))
        with patch.dict("sys.modules", winsound=Mock(SND_FILENAME=1, SND_ASYNC=2, SND_NODEFAULT=4)), patch("mhxy.spawn_ui.monotonic") as clock:
            clock.return_value = 0
            alerts.poll(Event(), out)
            self.assertIn(KING, alerts.display())
            clock.return_value = 60
            self.assertNotIn(KING, alerts.display())
            clock.return_value = 299
            self.assertIn(STAR, alerts.display())
            self.assertIn(DISHA, alerts.display())
            clock.return_value = 300
            self.assertEqual(alerts.display(), "")
