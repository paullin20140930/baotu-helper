"""Offline replay of real warehouse panels with manually checked expectations."""
from io import BytesIO
import unittest
from unittest.mock import Mock, patch

from PIL import Image

from mhxy.warehouse.automatic import AutoScan
from mhxy.warehouse.quantity import quantity
from mhxy.warehouse.recognition import cells, empty, locate, selected_tab
from tests.fixture_paths import WAREHOUSE


# One-based slots, left to right then top to bottom. Unmarked items count as one.
PANELS = {
    "05": (5, set(), {}),
    "06": (6, set(), {15: 13}),
    "07": (7, {19, 20}, {}),
    "07-alt": (7, {15, 17, 19}, {}),
    "08": (8, {4, 5, 6, 7, 10, 13}, {14: 42, 20: 4}),
}


def panel(key):
    with Image.open(WAREHOUSE / f"page-{key}.png") as image:
        return image.convert("RGB")


class WarehouseGolden(unittest.TestCase):
    def test_panel_contents(self):
        for key, (page, blanks, stacks) in PANELS.items():
            with self.subTest(key=key):
                image = panel(key)
                origin = locate(image)
                self.assertEqual(origin, (3, 63))
                self.assertEqual(selected_tab(image, origin), page)
                slots = cells(image, origin)
                self.assertEqual(len(slots), 20)
                for index, slot in enumerate(slots, 1):
                    self.assertEqual(empty(slot), index in blanks, index)
                    if index not in blanks:
                        data = BytesIO()
                        slot.save(data, "PNG")
                        self.assertEqual(quantity(data.getvalue()), stacks.get(index, 1), index)

    @patch.object(AutoScan, "log")
    def test_replay(self, _log):
        scan = AutoScan()
        scan.guard, scan.roll = Mock(), Mock()
        saved = []

        def save(page, slots):
            saved.append((page, sum(not empty(slot) for slot in slots)))

        for key in ("05", "06", "07", "08"):
            image = panel(key)
            x, y = locate(image)
            scan.tab = selected_tab(image, (x, y))
            scan.capture = Mock(return_value=image.crop((x, y-30, x+253, y+202)))
            self.assertIsNone(scan.tick(save))
            self.assertIsNone(scan.tick(save))
        self.assertEqual(saved, [(5, 20), (6, 20), (7, 18), (8, 14)])
        self.assertEqual(scan.roll.call_count, 4)
